from __future__ import annotations

import hmac
import json
import re
from time import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.cases.api import CaseRoute
from app.cases.models import ReviewDraft, RevisionRequest
from app.cases.policy import digest
from app.cases.store import CaseConflict, CaseNotFound
from app.integrations.department_client import SandboxUnavailable
from app.integrations.department_contract import DEPARTMENTS, MODE, PROVIDER, DepartmentCommand, FictionalPacket, OfficerDecision


class ReviewPacket(RevisionRequest):
    packet: FictionalPacket | None = None
    grants: list[str] = Field(default_factory=list, max_length=2)


class DispatchPacket(ReviewDraft):
    packet_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class DepartmentJourney:
    def __init__(self, cases, provider, token, clock=time, vault=None):
        self.cases, self.database, self.provider = cases, cases.database, provider
        self.token, self.clock = token.encode(), clock
        self.vault = vault
        with self.database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sandbox_intents (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, owner_id TEXT NOT NULL,
                    case_revision INTEGER NOT NULL, payload TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    expires_at INTEGER NOT NULL, state TEXT NOT NULL, receipt TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_sandbox_intent_case ON sandbox_intents(case_id);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_sandbox_open_intent ON sandbox_intents(case_id)
                    WHERE state IN ('reviewed', 'dispatching', 'uncertain');
                CREATE TABLE IF NOT EXISTS sandbox_observations (
                    seq INTEGER PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sandbox_observation_case ON sandbox_observations(case_id, seq);
                CREATE TABLE IF NOT EXISTS sandbox_document_bindings (intent_id TEXT PRIMARY KEY, grants TEXT NOT NULL);
            """)

    @staticmethod
    def latest(conn, case_id):
        row = conn.execute("SELECT payload FROM sandbox_observations WHERE case_id = ? ORDER BY seq DESC LIMIT 1",
                           (case_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def pending(conn, case_id):
        return conn.execute("""SELECT id FROM sandbox_intents WHERE case_id = ?
            AND state IN ('dispatching', 'uncertain')""", (case_id,)).fetchone()

    def _opaque(self, prefix, identifier):
        return hmac.digest(self.token, f"{prefix}:{identifier}".encode(), "sha256").hex()

    def _case(self, conn, owner, case_id, revision=None):
        case = self.cases._read(conn, case_id, owner)
        if case["service_id"] not in DEPARTMENTS:
            raise HTTPException(404, "This case has no department sandbox.")
        if revision is not None and case["revision"] != revision:
            raise CaseConflict("The case changed. Review the simulated packet again.")
        return case

    @staticmethod
    def _intent(conn, case_id, key):
        row = conn.execute("SELECT * FROM sandbox_intents WHERE id = ? AND case_id = ?", (key, case_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Simulated command not found.")
        return row

    @staticmethod
    def _preview(row):
        command = json.loads(row["payload"])
        return {"id": row["id"], "state": row["state"], "packet_sha256": row["fingerprint"],
                "expires_at": row["expires_at"], "case_revision": row["case_revision"], "destination": PROVIDER,
                "purpose": "Send this fictional packet for simulated department review", "mode": MODE,
                **{field: command[field] for field in ("department", "packet", "application_id", "application_revision", "ruleset")}}

    def view(self, owner, case_id):
        with self.database.session() as conn:
            case = self._case(conn, owner, case_id)
            latest = self.latest(conn, case_id)
            intent = conn.execute("""SELECT * FROM sandbox_intents WHERE case_id = ?
                AND state IN ('reviewed', 'dispatching', 'uncertain')""", (case_id,)).fetchone()
            events = conn.execute("SELECT payload FROM sandbox_observations WHERE case_id = ? ORDER BY seq DESC LIMIT 50",
                                  (case_id,)).fetchall()
            receipts = conn.execute("SELECT receipt FROM sandbox_intents WHERE case_id = ? AND state = 'accepted' ORDER BY rowid",
                                    (case_id,)).fetchall()
            shared = self.vault.shared(conn, case_id, owner.id) if self.vault else []
        return {"mode": MODE, "department": DEPARTMENTS[case["service_id"]], "latest": latest,
                "intent": self._preview(intent) if intent else None, "events": [json.loads(row["payload"]) for row in reversed(events)],
                "receipts": [json.loads(row["receipt"])["receipt_id"] for row in receipts],
                "document_vault": self.vault is not None, "shared_documents": shared}

    def _packet_from_grants(self, conn, owner, case_id, department, grants):
        shared = {row["id"]: row for row in self.vault.shared(conn, case_id, owner.id)}
        selected = {shared[key]["purpose"]: shared[key] for key in grants if key in shared}
        if department == "revenue" and len(grants) == 1 and "income_proof" in selected:
            return FictionalPacket(income_proof=selected["income_proof"]["kind"] + "_fixture")
        if department == "education" and len(grants) == 2 and set(selected) == {"enrolment", "revenue_certificate"}:
            return FictionalPacket(certificate=selected["revenue_certificate"]["reference"], enrolment="college_enrolment_fixture")
        raise CaseConflict("Share the required confirmed synthetic references with this case first.")

    def _consent_current(self, conn, owner, intent):
        if not self.vault:
            return True
        row = conn.execute("SELECT grants FROM sandbox_document_bindings WHERE intent_id = ?", (intent["id"],)).fetchone()
        payload = json.loads(intent["payload"])
        try:
            return bool(row and self._packet_from_grants(conn, owner, intent["case_id"], payload["department"],
                                                         json.loads(row["grants"])).model_dump() == payload["packet"])
        except CaseConflict:
            return False

    def _check_goal_route(self, conn, owner, case, packet):
        rows = conn.execute("""SELECT g.payload FROM citizen_goals g
            WHERE g.owner_id = ? AND json_type(g.payload, '$.sandbox_dependencies') = 'object'
            AND EXISTS (SELECT 1 FROM json_each(g.payload, '$.tasks') WHERE json_extract(value, '$.kind') = 'open_case'
                AND json_extract(value, '$.case_id') = ?)""", (owner.id, case["id"]))
        for row in rows:
            goal = json.loads(row["payload"])
            rules = goal["sandbox_dependencies"]
            service = case["service_id"]
            if service not in rules and service not in rules.values():
                continue
            if goal["state"] != "active":
                raise CaseConflict("Resume the linked simulated goal before continuing this case.")
            if service in rules:
                related_id = next((task["case_id"] for task in goal["tasks"]
                                   if task["candidate"] == rules[service] and task["kind"] == "open_case"), None)
                issued = self.latest(conn, related_id) if related_id else None
                if not issued or issued["status"] != "approved" or issued["certificate"] != packet.certificate:
                    raise CaseConflict("Share the synthetic certificate issued by the linked Revenue case.")

    def review(self, owner, case_id, request):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            case = self._case(conn, owner, case_id, request.expected_revision)
            department = DEPARTMENTS[case["service_id"]]
            latest = self.latest(conn, case_id)
            if latest and latest["status"] != "correction_requested":
                raise CaseConflict("The sandbox application is already submitted or decided.")
            if self.pending(conn, case_id):
                raise CaseConflict("Check for an existing receipt before reviewing another submission.")
            packet = request.packet
            if self.vault:
                if packet is not None:
                    raise HTTPException(422, "Review the approved synthetic references from your vault.")
                packet = self._packet_from_grants(conn, owner, case_id, department, request.grants)
                self._check_goal_route(conn, owner, case, packet)
                binding = conn.execute("""SELECT i.* FROM sandbox_intents i JOIN sandbox_document_bindings b ON b.intent_id = i.id
                    WHERE i.case_id = ? AND i.case_revision = ? AND i.state = 'reviewed' AND i.expires_at > ? AND b.grants = ?""",
                    (case_id, case["revision"], int(self.clock()), json.dumps(request.grants))).fetchone()
                if binding:
                    saved = json.loads(binding["payload"])
                    if saved["application_revision"] == (latest["revision"] if latest else 0):
                        return self._preview(binding)
            if packet is None:
                raise HTTPException(422, "Select a fictional packet.")
            if department == "revenue":
                expected_proof = "replacement_fixture" if latest else "original_fixture"
                if packet.income_proof != expected_proof or packet.certificate is not None or packet.enrolment is not None:
                    raise HTTPException(422, "Select the requested fictional Revenue proof.")
            elif packet.income_proof is not None or not packet.certificate:
                raise HTTPException(422, "Provide a synthetic Revenue certificate for the fictional Education review.")
            command = DepartmentCommand(department=department, subject=self._opaque("citizen", owner.id),
                                        case_reference=self._opaque("case", case_id), packet=packet,
                                        application_id=latest["application_id"] if latest else None,
                                        application_revision=latest["revision"] if latest else 0)
            body = command.model_dump()
            key = uuid4().hex
            conn.execute("UPDATE sandbox_intents SET state = 'superseded' WHERE case_id = ? AND state = 'reviewed'", (case_id,))
            conn.execute("INSERT INTO sandbox_intents VALUES (?, ?, ?, ?, ?, ?, ?, 'reviewed', NULL)",
                         (key, case_id, owner.id, case["revision"], json.dumps(body), digest(body), int(self.clock()) + 300))
            if self.vault:
                conn.execute("INSERT INTO sandbox_document_bindings VALUES (?, ?)", (key, json.dumps(request.grants)))
            return self._preview(self._intent(conn, case_id, key))

    def prepare_ready(self, owner, case_id, *, certificate=None):
        """Stage a review from existing grants. Dispatch still needs payload-bound citizen approval."""
        try:
            with self.database.session() as conn:
                case = self._case(conn, owner, case_id)
                latest = self.latest(conn, case_id)
                if self.pending(conn, case_id) or latest and latest["status"] != "correction_requested":
                    return
                desired = ("replacement" if latest else "original",) if DEPARTMENTS[case["service_id"]] == "revenue" else ("enrolment", "issued")
                grants = self.vault.shared(conn, case_id, owner.id)
                selected = [next((grant["id"] for grant in grants if grant["kind"] == kind
                                  and (kind != "issued" or grant["reference"] == certificate)), None) for kind in desired]
            if all(selected):
                self.review(owner, case_id, ReviewPacket(expected_revision=case["revision"], grants=selected))
        except (CaseConflict, CaseNotFound, HTTPException):
            # The case, consent or parent goal may have changed since work became ready.
            return

    def _record(self, conn, case_id, event):
        conn.execute("INSERT OR IGNORE INTO sandbox_observations VALUES (?, ?, ?)",
                     (event["seq"], case_id, json.dumps(event)))

    def _receipt(self, case_id, key, receipt):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # The citizen can delete the case while the sandbox is responding.
            row = conn.execute("SELECT state FROM sandbox_intents WHERE id = ? AND case_id = ?", (key, case_id)).fetchone()
            if row is None or row["state"] not in {"dispatching", "uncertain", "accepted"}:
                return
            self._record(conn, case_id, receipt["event"])
            conn.execute("UPDATE sandbox_intents SET state = 'accepted', receipt = ? WHERE id = ?", (json.dumps(receipt), key))

    def _state(self, key, state):
        with self.database.session() as conn:
            conn.execute("UPDATE sandbox_intents SET state = ? WHERE id = ? AND state IN ('dispatching', 'uncertain')", (state, key))

    def _lookup(self, case_id, key):
        receipt = self.provider.request("GET", f"/commands/{key}", missing=True)
        if receipt:
            self._receipt(case_id, key, receipt)
        return receipt

    def dispatch(self, owner, case_id, key, request, *, retry=False):
        with self.database.session() as conn:
            case = self._case(conn, owner, case_id)
            intent = self._intent(conn, case_id, key)
            consent_current = self._consent_current(conn, owner, intent)
        if intent["fingerprint"] != request.packet_sha256:
            raise CaseConflict("The approval does not match the reviewed fictional packet.")
        if intent["state"] == "accepted":
            return self.view(owner, case_id)
        if retry:
            if intent["state"] not in {"dispatching", "uncertain"}:
                raise CaseConflict("This command has no uncertain result to reconcile.")
            if self._lookup(case_id, key):
                return self.view(owner, case_id)
            if intent["case_revision"] != case["revision"] or intent["expires_at"] <= self.clock() or not consent_current:
                closed = self.provider.request("DELETE", f"/commands/{key}")["receipt"]
                if closed:
                    self._receipt(case_id, key, closed)
                else:
                    self._state(key, "expired")
                return self.view(owner, case_id)
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current_case = self._case(conn, owner, case_id, request.expected_revision)
            intent = self._intent(conn, case_id, key)
            states = {"dispatching", "uncertain"} if retry else {"reviewed"}
            if intent["state"] not in states:
                raise CaseConflict("Check the saved receipt or review a new fictional packet.")
            if intent["case_revision"] != request.expected_revision or intent["expires_at"] <= self.clock():
                raise CaseConflict("The simulated authorization expired or the case changed.")
            if not self._consent_current(conn, owner, intent):
                raise CaseConflict("Document consent changed. Share the required fields and review a fresh packet.")
            if self.vault:
                self._check_goal_route(conn, owner, current_case, FictionalPacket.model_validate(json.loads(intent["payload"])["packet"]))
            conn.execute("UPDATE sandbox_intents SET state = 'dispatching' WHERE id = ?", (key,))
        try:
            receipt = self.provider.request("PUT", f"/commands/{key}", json=json.loads(intent["payload"]))
        except SandboxUnavailable:
            self._state(key, "uncertain")
        except HTTPException:
            self._state(key, "declined")
            raise
        else:
            self._receipt(case_id, key, receipt)
        return self.view(owner, case_id)

    def sync(self, case_id):
        with self.database.session() as conn:
            pending = self.pending(conn, case_id)
        if pending:
            self._lookup(case_id, pending["id"])
        with self.database.session() as conn:
            latest = self.latest(conn, case_id)
        if not latest or latest["status"] in {"rejected", "approved"}:
            return
        events = self.provider.request("GET", f"/applications/{latest['application_id']}/events", params={"after": latest["seq"]})
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self.latest(conn, case_id):
                for event in events["events"]:
                    self._record(conn, case_id, event)

    def sync_batch(self, after):
        with self.database.session() as conn:
            rows = conn.execute("""SELECT case_id, MAX(rowid) AS cursor FROM sandbox_intents
                WHERE state IN ('accepted', 'dispatching', 'uncertain') GROUP BY case_id
                HAVING cursor > ? ORDER BY cursor LIMIT 25""", (after,)).fetchall()
        for row in rows:
            try:
                self.sync(row["case_id"])
            except SandboxUnavailable:
                # Keep pending commands and the last confirmed status for the next pass.
                continue
        return rows[-1]["cursor"] if len(rows) == 25 else 0


def create_sandbox_router(service, accounts):
    router = APIRouter(prefix="/sandbox", route_class=CaseRoute)

    @router.get("/status")
    def configured(request: Request):
        accounts.require(request)
        return {"services": list(DEPARTMENTS) if service else []}

    def enabled():
        if service is None:
            raise HTTPException(503, "The local department sandbox is disabled.")
        return service

    def available(operation, *args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except SandboxUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.get("/cases/{case_id}")
    def view(case_id: str, request: Request):
        owner = accounts.require(request)
        return enabled().view(owner, case_id)

    @router.post("/cases/{case_id}/refresh")
    def refresh(case_id: str, request: Request):
        owner = accounts.require(request)
        sandbox = enabled()
        sandbox.view(owner, case_id)
        available(sandbox.sync, case_id)
        return sandbox.view(owner, case_id)

    @router.post("/cases/{case_id}/review")
    def review(case_id: str, request: Request, payload: ReviewPacket):
        owner = accounts.require(request)
        return enabled().review(owner, case_id, payload)

    @router.post("/cases/{case_id}/commands/{key}")
    def dispatch(case_id: str, key: str, request: Request, payload: DispatchPacket):
        owner = accounts.require(request)
        return available(enabled().dispatch, owner, case_id, key, payload)

    @router.post("/cases/{case_id}/commands/{key}/reconcile")
    def reconcile(case_id: str, key: str, request: Request, payload: DispatchPacket):
        owner = accounts.require(request)
        return available(enabled().dispatch, owner, case_id, key, payload, retry=True)

    @router.get("/officer")
    def queue(request: Request):
        accounts.require(request, "admin")
        return available(enabled().provider.request, "GET", "/officer")

    @router.post("/officer/{application_id}")
    def decide(application_id: str, request: Request, payload: OfficerDecision):
        accounts.require(request, "admin")
        if re.fullmatch(r"SIM-[0-9a-f]{32}", application_id) is None:
            raise HTTPException(404, "Simulated application not found.")
        return available(enabled().provider.request, "POST", f"/officer/{application_id}", json=payload.model_dump())

    return router
