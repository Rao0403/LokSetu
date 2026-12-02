from __future__ import annotations

import hashlib
import json
import secrets
from time import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator

from app.cases.api import CaseRoute
from app.cases.impact import capture_policy
from app.cases.models import DocumentUpdate, DraftUpdate, FactUpdate, StrictModel
from app.cases.preparation import validate_changes
from app.cases.readiness import DOCUMENTS, assess_readiness
from app.cases.store import CaseConflict, CaseNotFound, CaseStore
from app.core.accounts import Account, Accounts
from app.db.sqlite import utc_now
from app.query.workflow import redact


def _code_digest(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def _new_code() -> str:
    raw = secrets.token_hex(4).upper()
    return f"CSC-{raw[:4]}-{raw[4:]}"


class CreateDelegationRequest(StrictModel):
    case_id: str = Field(pattern=r"^case-[a-f0-9]{32}$")
    expires_minutes: int = Field(default=60, ge=5, le=240)
    confirmed: bool

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit consent confirmation is required.")
        return value


class RedeemCodeRequest(StrictModel):
    code: str = Field(min_length=6, max_length=32)


class WalkinCaseRequest(StrictModel):
    service_id: str = Field(max_length=100)
    goal: str = Field(min_length=1, max_length=400)
    citizen_label: str = Field(default="Walk-in citizen", min_length=1, max_length=120)


class OperatorDelegations:
    def __init__(self, case_service, clock=time):
        self.cases = case_service
        self.store: CaseStore = case_service.store
        self.clock = clock
        with self.store.database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS operator_delegations (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    citizen_id TEXT,
                    operator_id TEXT,
                    operator_username TEXT,
                    code_hash TEXT NOT NULL UNIQUE,
                    walk_in_label TEXT,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_operator_delegation_case ON operator_delegations(case_id);
                CREATE INDEX IF NOT EXISTS idx_operator_delegation_op ON operator_delegations(operator_id);
            """)

    def create_delegation(self, citizen: Account, request: CreateDelegationRequest) -> dict:
        now = int(self.clock())
        code = _new_code()
        delegation_id = "opdel-" + uuid4().hex
        expires_at = now + request.expires_minutes * 60
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            case = self.store._read(conn, request.case_id, citizen)
            conn.execute(
                """INSERT INTO operator_delegations(
                       id, case_id, citizen_id, operator_id, operator_username, code_hash, walk_in_label, created_at, expires_at, revoked_at
                   ) VALUES (?, ?, ?, NULL, NULL, ?, NULL, ?, ?, NULL)""",
                (delegation_id, case["id"], citizen.id, _code_digest(code), now, expires_at),
            )
            self.store._event(conn, case, "operator_delegation_created", {"delegation_id": delegation_id, "expires_at": expires_at})
        return {"id": delegation_id, "case_id": request.case_id, "code": code, "expires_at": expires_at}

    def list_for_case(self, citizen: Account, case_id: str) -> list[dict]:
        now = int(self.clock())
        with self.store.database.session() as conn:
            self.store._read(conn, case_id, citizen)
            rows = conn.execute(
                """SELECT id, operator_username, walk_in_label, created_at, expires_at, revoked_at
                   FROM operator_delegations WHERE case_id = ? ORDER BY created_at DESC""",
                (case_id,),
            ).fetchall()
        return [
            {
                **dict(row),
                "active": row["revoked_at"] is None and row["expires_at"] > now,
            }
            for row in rows
        ]

    def revoke(self, citizen: Account, delegation_id: str) -> dict:
        now = int(self.clock())
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, case_id, citizen_id FROM operator_delegations WHERE id = ?",
                (delegation_id,),
            ).fetchone()
            if row is None or row["citizen_id"] != citizen.id:
                raise CaseNotFound("Operator delegation not found.")
            case = self.store._read(conn, row["case_id"], citizen)
            conn.execute("UPDATE operator_delegations SET revoked_at = ? WHERE id = ?", (now, delegation_id))
            self.store._event(conn, case, "operator_delegation_revoked", {"delegation_id": delegation_id})
        return {"revoked": True}

    def redeem(self, operator: Account, code: str) -> dict:
        now = int(self.clock())
        digest = _code_digest(code)
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT * FROM operator_delegations
                   WHERE code_hash = ? AND citizen_id IS NOT NULL AND revoked_at IS NULL AND expires_at > ?""",
                (digest, now),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Delegation code is invalid or expired.")
            if row["operator_id"] and row["operator_id"] != operator.id:
                raise HTTPException(409, "This delegation code was already claimed by another operator.")
            conn.execute(
                "UPDATE operator_delegations SET operator_id = ?, operator_username = ? WHERE id = ?",
                (operator.id, operator.username, row["id"]),
            )
            case = self.store._read(conn, row["case_id"], operator)
            self.store._event(conn, case, "operator_delegation_redeemed", {"operator": operator.username, "delegation_id": row["id"]})
        return self.cases.view(case, operator)

    def create_walkin_case(self, operator: Account, request: WalkinCaseRequest) -> dict:
        if request.service_id not in self.cases.corpus.services:
            raise ValueError("Choose a supported service.")
        goal = redact(request.goal.strip())
        if not goal:
            raise ValueError("Describe the purpose of this walk-in case.")
        now = int(self.clock())
        claim_code = _new_code()
        delegation_id = "opdel-" + uuid4().hex
        baseline = capture_policy({"service_id": request.service_id}, self.cases.policy_loader(), self.cases.corpus.snapshot())
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            case, _ = self.store.create_in(conn, request.service_id, goal, baseline, owner=None)
            # Clear token_hash so legacy token access cannot bypass citizen claim / operator delegation.
            conn.execute("UPDATE citizen_cases SET token_hash = '' WHERE id = ?", (case["id"],))
            conn.execute(
                """INSERT INTO operator_delegations(
                       id, case_id, citizen_id, operator_id, operator_username, code_hash, walk_in_label, created_at, expires_at, revoked_at
                   ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, NULL)""",
                (delegation_id, case["id"], operator.id, operator.username, _code_digest(claim_code),
                 redact(request.citizen_label.strip()), now, now + 24 * 60 * 60),
            )
            self.store._event(conn, case, "operator_walkin_created", {"operator": operator.username})
        return {"case": self.cases.view(case, operator), "claim_code": claim_code, "delegation_id": delegation_id}

    def claim_walkin_case(self, citizen: Account, code: str) -> dict:
        now = int(self.clock())
        digest = _code_digest(code)
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT * FROM operator_delegations
                   WHERE code_hash = ? AND citizen_id IS NULL AND revoked_at IS NULL AND expires_at > ?""",
                (digest, now),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Claim code is invalid or expired.")
            case_row = conn.execute("SELECT payload, owner_id FROM citizen_cases WHERE id = ?", (row["case_id"],)).fetchone()
            if case_row is None:
                raise CaseNotFound("Case not found.")
            if case_row["owner_id"] and case_row["owner_id"] != citizen.id:
                raise HTTPException(409, "This walk-in case has already been claimed.")
            case = json.loads(case_row["payload"])
            case["revision"] += 1
            case["updated_at"] = utc_now()
            conn.execute(
                "UPDATE citizen_cases SET owner_id = ?, token_hash = '', revision = ?, payload = ? WHERE id = ?",
                (citizen.id, case["revision"], json.dumps(case, ensure_ascii=False), case["id"]),
            )
            conn.execute(
                "UPDATE operator_delegations SET citizen_id = ?, revoked_at = ? WHERE id = ?",
                (citizen.id, now, row["id"]),
            )
            self.store._event(conn, case, "operator_walkin_claimed", {"citizen_id": citizen.id})
        return self.cases.view(case, citizen)

    def list_assigned(self, operator: Account) -> list[dict]:
        now = int(self.clock())
        with self.store.database.session() as conn:
            rows = conn.execute(
                """SELECT d.id AS delegation_id, d.walk_in_label, d.expires_at, c.id AS case_id,
                          json_extract(c.payload, '$.service_id') AS service_id,
                          json_extract(c.payload, '$.goal') AS goal
                   FROM operator_delegations d
                   JOIN citizen_cases c ON c.id = d.case_id
                   WHERE d.operator_id = ? AND d.revoked_at IS NULL AND d.expires_at > ?
                   ORDER BY d.created_at DESC""",
                (operator.id, now),
            ).fetchall()
        scope = self.cases.corpus.services
        return [
            {**dict(row), "service_title": scope[row["service_id"]].title if row["service_id"] in scope else row["service_id"]}
            for row in rows
        ]

    def update_fact(self, operator: Account, case_id: str, request: FactUpdate) -> dict:
        def change(case):
            if request.value is None:
                case["facts"].pop(request.field, None)
            else:
                case["facts"][request.field] = {
                    "value": request.value,
                    "confirmed": request.confirmed,
                    "updated_at": utc_now(),
                    "origin": "operator_assisted",
                    "assisted_by": operator.username,
                }
            if case["draft"]:
                case["draft"]["reviewed_revision"] = None

        case = self.store.mutate(
            case_id, operator, request.expected_revision, "operator_fact_updated", change,
            {"field": request.field, "assisted_by": operator.username},
        )
        return self.cases.view(case, operator)

    def update_document(self, operator: Account, case_id: str, request: DocumentUpdate) -> dict:
        if request.document_type not in DOCUMENTS:
            raise ValueError("Unsupported preparation document")

        def change(case):
            allowed = {option for group in assess_readiness(case, self.cases.policy_loader(), self.cases.corpus.snapshot())["requirements"] for option in group["alternatives"]}
            if request.document_type not in allowed:
                raise ValueError("This document does not belong to the current case checklist")
            case["documents"][request.document_type] = {
                "available": request.available,
                "note": redact(request.note),
                "origin": "operator_assisted",
                "assisted_by": operator.username,
                "updated_at": utc_now(),
            }
            if case["draft"]:
                case["draft"]["reviewed_revision"] = None

        case = self.store.mutate(
            case_id, operator, request.expected_revision, "operator_document_reported", change,
            {"document_type": request.document_type, "assisted_by": operator.username},
        )
        return self.cases.view(case, operator)

    def save_draft(self, operator: Account, case_id: str, request: DraftUpdate) -> dict:
        def change(case):
            validate_changes(case["service_id"], request.fields)
            previous = case["draft"] or {"fields": {}, "version": 0, "history": []}
            if previous.get("status") == "paused":
                raise ValueError("Resume preparation before editing the sheet")
            history = previous.get("history", [])
            if previous["version"]:
                history = (history + [{"version": previous["version"], "fields": previous["fields"], "updated_at": previous["updated_at"]}])[-20:]
            fields = {**previous["fields"], **{key: value.strip() for key, value in request.fields.items()}}
            sources = dict(case.get("draft_sources") or {})
            for key in request.fields:
                sources[key] = {"origin": "operator_assisted", "assisted_by": operator.username, "updated_at": utc_now()}
            case["draft_sources"] = sources
            case["draft"] = {
                "fields": fields,
                "version": previous["version"] + 1,
                "history": history,
                "updated_at": utc_now(),
                "status": "editing",
                "reviewed_revision": None,
                "review_sha256": None,
            }

        case = self.store.mutate(
            case_id, operator, request.expected_revision, "operator_draft_saved", change,
            {"fields": sorted(request.fields), "assisted_by": operator.username},
        )
        return self.cases.view(case, operator)


def create_operator_router(case_service, accounts: Accounts, delegations: OperatorDelegations | None = None) -> APIRouter:
    service = delegations or OperatorDelegations(case_service)
    router = APIRouter(prefix="/operator", route_class=CaseRoute)

    @router.post("/delegations")
    def create_delegation(payload: CreateDelegationRequest, request: Request):
        return service.create_delegation(accounts.require(request, "citizen"), payload)

    @router.get("/cases/{case_id}/delegations")
    def list_delegations(case_id: str, request: Request):
        return {"delegations": service.list_for_case(accounts.require(request, "citizen"), case_id)}

    @router.delete("/delegations/{delegation_id}")
    def revoke_delegation(delegation_id: str, request: Request):
        return service.revoke(accounts.require(request, "citizen"), delegation_id)

    @router.post("/delegations/redeem")
    def redeem_delegation(payload: RedeemCodeRequest, request: Request):
        return {"case": service.redeem(accounts.require(request, "operator"), payload.code)}

    @router.get("/cases")
    def list_operator_cases(request: Request):
        return {"cases": service.list_assigned(accounts.require(request, "operator"))}

    @router.post("/cases")
    def create_walkin(payload: WalkinCaseRequest, request: Request):
        return service.create_walkin_case(accounts.require(request, "operator"), payload)

    @router.post("/cases/claim")
    def claim_walkin(payload: RedeemCodeRequest, request: Request):
        return {"case": service.claim_walkin_case(accounts.require(request, "citizen"), payload.code)}

    @router.get("/cases/{case_id}")
    def get_operator_case(case_id: str, request: Request):
        return case_service.get(case_id, accounts.require(request, "operator"))

    @router.put("/cases/{case_id}/facts")
    def update_operator_fact(case_id: str, payload: FactUpdate, request: Request):
        return service.update_fact(accounts.require(request, "operator"), case_id, payload)

    @router.put("/cases/{case_id}/documents")
    def update_operator_document(case_id: str, payload: DocumentUpdate, request: Request):
        return service.update_document(accounts.require(request, "operator"), case_id, payload)

    @router.put("/cases/{case_id}/draft")
    def save_operator_draft(case_id: str, payload: DraftUpdate, request: Request):
        return service.save_draft(accounts.require(request, "operator"), case_id, payload)

    return router
