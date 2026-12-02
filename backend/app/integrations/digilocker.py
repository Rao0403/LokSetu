from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass
from time import time
from typing import Literal, Protocol
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.cases.api import CaseRoute
from app.cases.models import StrictModel


CONSENT_TTL_SECONDS = 10 * 60


class DocumentProviderUnavailable(Exception):
    pass


@dataclass(frozen=True)
class PulledDocument:
    uri: str
    doctype: str
    media: Literal["application/pdf"]
    content: bytes
    provenance: str
    suggested: dict


class DocumentProviderAdapter(Protocol):
    """Contract for consented document-issuer adapters (local demo or approved DigiLocker partner)."""

    available: bool
    provider_id: str
    provider_name: str
    mode: Literal["unavailable", "demo_sandbox", "oauth_partner"]

    def catalog(self) -> list[dict]: ...

    def start_consent(self, owner_id: str, doctypes: list[str], purpose: str) -> dict: ...

    def pull_documents(self, owner_id: str, consent_id: str, uris: list[str] | None = None) -> list[PulledDocument]: ...


def _sandbox_certificate_pdf(title: str, reference: str, attributes: dict) -> bytes:
    """Render a clearly watermarked synthetic certificate PDF for local DigiLocker testing."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    name = NameObject
    page[name("/Resources")] = DictionaryObject({
        name("/Font"): DictionaryObject({
            name("/F1"): DictionaryObject({
                name("/Type"): name("/Font"),
                name("/Subtype"): name("/Type1"),
                name("/BaseFont"): name("/Helvetica"),
            })
        })
    })
    lines = [
        "SYNTHETIC - DEMO ONLY (DigiLocker Sandbox)",
        title,
        f"Reference: {reference}",
        f"Holder: {attributes.get('holder_name', 'Demo Citizen')}",
        f"Jurisdiction: {attributes.get('district', '')} {attributes.get('state', '')}".strip(),
        f"Issued: {attributes.get('issue_date', '2026-10-01')} by {attributes.get('issuing_authority', 'Demo Issuer')}",
    ]
    if attributes.get("annual_income_inr") is not None:
        lines.append(f"Annual Income (INR): {attributes['annual_income_inr']}")
    if attributes.get("category"):
        lines.append(f"Category: {attributes['category']}")
    if attributes.get("academic_year"):
        lines.append(f"Academic Year: {attributes['academic_year']}")

    ops = ["BT /F1 18 Tf 45 730 Td"]
    for idx, line in enumerate(lines):
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            ops.append(f"({safe}) Tj /F1 13 Tf")
        else:
            ops.append(f"0 -26 Td ({safe}) Tj")
    ops.append("ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("ascii", errors="replace"))
    page[name("/Contents")] = stream
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


DEMO_ISSUED_CATALOG: dict[str, dict] = {
    "in.maharashtra.revenue-INCER-2026-0042": {
        "doctype": "income_certificate",
        "title": "Maharashtra Income Certificate (Demo)",
        "reference": "DL-MH-INC-2026-0042",
        "issuer": "Revenue Department, Maharashtra (Sandbox)",
        "attributes": {
            "document_type": "income_certificate",
            "holder_name": "Asha Demo",
            "state": "Maharashtra",
            "district": "Satara",
            "annual_income_inr": 180000,
            "issue_date": "2026-10-15",
            "issuing_authority": "Tahsildar, Satara (Demo Sandbox)",
        },
    },
    "in.maharashtra.revenue-CASTE-2025-0199": {
        "doctype": "caste_certificate",
        "title": "Maharashtra Caste Certificate (Demo)",
        "reference": "DL-MH-CAST-2025-0199",
        "issuer": "Revenue Department, Maharashtra (Sandbox)",
        "attributes": {
            "document_type": "caste_certificate",
            "holder_name": "Asha Demo",
            "state": "Maharashtra",
            "district": "Satara",
            "category": "SC",
            "issue_date": "2025-07-10",
            "issuing_authority": "Sub-Divisional Officer, Satara (Demo Sandbox)",
        },
    },
    "in.maharashtra.edu-ENROL-2026-0811": {
        "doctype": "enrolment_letter",
        "title": "College Enrolment Certificate (Demo)",
        "reference": "DL-MH-ENROL-2026-0811",
        "issuer": "Demo Institute of Technology (Sandbox)",
        "attributes": {
            "document_type": "enrolment_letter",
            "holder_name": "Asha Demo",
            "state": "Maharashtra",
            "academic_year": "2026-27",
            "issue_date": "2026-08-01",
            "issuing_authority": "Principal, Demo Institute of Technology",
        },
    },
    "in.karnataka.nadakacheri-INCER-2026-0301": {
        "doctype": "income_certificate",
        "title": "Karnataka Income Certificate (Demo)",
        "reference": "DL-KA-INC-2026-0301",
        "issuer": "Revenue Department, Karnataka (Sandbox)",
        "attributes": {
            "document_type": "income_certificate",
            "holder_name": "Kiran Demo",
            "state": "Karnataka",
            "district": "Tumakuru",
            "annual_income_inr": 145000,
            "issue_date": "2026-09-20",
            "issuing_authority": "Tahsildar, Tumakuru AJSK (Demo Sandbox)",
        },
    },
    "in.karnataka.ahara-RATION-2024-0774": {
        "doctype": "ration_card",
        "title": "Karnataka Priority Household Ration Card (Demo)",
        "reference": "DL-KA-RAT-2024-0774",
        "issuer": "Food & Civil Supplies, Karnataka (Sandbox)",
        "attributes": {
            "document_type": "ration_card",
            "holder_name": "Lakshmi Demo",
            "state": "Karnataka",
            "district": "Tumakuru",
            "issue_date": "2024-05-12",
            "issuing_authority": "Food & Civil Supplies, Karnataka (Demo Sandbox)",
        },
    },
}


class UnavailableDocumentProvider:
    available = False
    provider_id = "unavailable"
    provider_name = "No approved DigiLocker requester configured"
    mode: Literal["unavailable", "demo_sandbox", "oauth_partner"] = "unavailable"

    def catalog(self) -> list[dict]:
        return []

    def start_consent(self, owner_id: str, doctypes: list[str], purpose: str) -> dict:
        raise DocumentProviderUnavailable(self.provider_name)

    def pull_documents(self, owner_id: str, consent_id: str, uris: list[str] | None = None) -> list[PulledDocument]:
        raise DocumentProviderUnavailable(self.provider_name)


class DemoDigiLockerProvider:
    """Local synthetic DigiLocker sandbox implementing the consented pull contract."""

    available = True
    provider_id = "digilocker-demo-sandbox"
    provider_name = "DigiLocker Demo Sandbox (Synthetic)"
    mode: Literal["unavailable", "demo_sandbox", "oauth_partner"] = "demo_sandbox"

    def __init__(self, database, clock=time):
        self.database = database
        self.clock = clock
        with database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS digilocker_consents (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    doctypes TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    consumed_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_digilocker_consent_owner ON digilocker_consents(owner_id);
            """)

    def catalog(self) -> list[dict]:
        return [
            {
                "uri": uri,
                "doctype": item["doctype"],
                "title": item["title"],
                "reference": item["reference"],
                "issuer": item["issuer"],
                "attributes": item["attributes"],
            }
            for uri, item in DEMO_ISSUED_CATALOG.items()
        ]

    def start_consent(self, owner_id: str, doctypes: list[str], purpose: str) -> dict:
        allowed_types = {item["doctype"] for item in DEMO_ISSUED_CATALOG.values()}
        cleaned = sorted(set(doctypes))
        if not cleaned or not set(cleaned) <= allowed_types:
            raise HTTPException(422, "Select one or more supported DigiLocker document types.")
        now = int(self.clock())
        consent_id = "dlconsent-" + uuid4().hex
        expires_at = now + CONSENT_TTL_SECONDS
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO digilocker_consents VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (consent_id, owner_id, self.provider_id, json.dumps(cleaned), purpose, now, expires_at),
            )
        return {
            "consent_id": consent_id,
            "provider_id": self.provider_id,
            "destination": self.provider_name,
            "mode": self.mode,
            "scope": cleaned,
            "purpose": purpose,
            "expires_at": expires_at,
        }

    def pull_documents(self, owner_id: str, consent_id: str, uris: list[str] | None = None) -> list[PulledDocument]:
        now = int(self.clock())
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM digilocker_consents WHERE id = ? AND owner_id = ?",
                (consent_id, owner_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "DigiLocker consent request not found.")
            if row["consumed_at"] is not None:
                raise HTTPException(409, "This DigiLocker consent was already used. Start a fresh consent request.")
            if row["expires_at"] <= now:
                raise HTTPException(409, "This DigiLocker consent expired. Start a fresh consent request.")
            allowed_types = set(json.loads(row["doctypes"]))
            selected_uris = list(uris) if uris else [
                uri for uri, item in DEMO_ISSUED_CATALOG.items() if item["doctype"] in allowed_types
            ]
            pulled: list[PulledDocument] = []
            for uri in selected_uris:
                spec = DEMO_ISSUED_CATALOG.get(uri)
                if spec is None or spec["doctype"] not in allowed_types:
                    raise HTTPException(422, "Requested document URI is outside the approved consent scope.")
                pdf_bytes = _sandbox_certificate_pdf(spec["title"], spec["reference"], spec["attributes"])
                pulled.append(
                    PulledDocument(
                        uri=uri,
                        doctype=spec["doctype"],
                        media="application/pdf",
                        content=pdf_bytes,
                        provenance="digilocker_sandbox_verified",
                        suggested={
                            "title": spec["title"],
                            "reference": spec["reference"],
                            "attributes": dict(spec["attributes"]),
                        },
                    )
                )
            conn.execute("UPDATE digilocker_consents SET consumed_at = ? WHERE id = ?", (now, consent_id))
        return pulled


class DigiLockerOAuthProvider:
    """Partner OAuth2/PKCE requester contract for real DigiLocker credentials when approved."""

    provider_id = "digilocker-partner-oauth"
    provider_name = "DigiLocker Partner API"
    mode: Literal["unavailable", "demo_sandbox", "oauth_partner"] = "oauth_partner"

    def __init__(self):
        self.client_id = os.getenv("DIGILOCKER_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("DIGILOCKER_CLIENT_SECRET", "").strip()
        self.redirect_uri = os.getenv("DIGILOCKER_REDIRECT_URI", "").strip()
        self.available = bool(self.client_id and self.client_secret and self.redirect_uri)

    def catalog(self) -> list[dict]:
        return []

    def start_consent(self, owner_id: str, doctypes: list[str], purpose: str) -> dict:
        raise DocumentProviderUnavailable("DigiLocker partner OAuth endpoints require NeGD partner onboarding.")

    def pull_documents(self, owner_id: str, consent_id: str, uris: list[str] | None = None) -> list[PulledDocument]:
        raise DocumentProviderUnavailable("DigiLocker partner OAuth endpoints require NeGD partner onboarding.")


def configured_digilocker_provider(database) -> DocumentProviderAdapter:
    mode = os.getenv("LOKSETU_DIGILOCKER_MODE", "demo").strip().lower()
    if mode == "unavailable":
        return UnavailableDocumentProvider()
    if mode == "oauth":
        return DigiLockerOAuthProvider()
    return DemoDigiLockerProvider(database)


class DigiLockerConsentRequest(StrictModel):
    doctypes: list[str] = Field(min_length=1, max_length=10)
    purpose: str = Field(default="Import verified certificates into my private LokSetu vault", min_length=5, max_length=200)
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation is required.")
        return value


class DigiLockerPullRequest(StrictModel):
    consent_id: str = Field(pattern=r"^dlconsent-[a-f0-9]{32}$")
    uris: list[str] | None = Field(default=None, max_length=10)
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation is required.")
        return value


def create_digilocker_router(provider: DocumentProviderAdapter, vault, accounts) -> APIRouter:
    router = APIRouter(prefix="/integrations/digilocker", route_class=CaseRoute)

    @router.get("/status")
    def status(request: Request):
        accounts.require(request)
        return {
            "available": provider.available,
            "provider_id": provider.provider_id,
            "provider_name": provider.provider_name,
            "mode": provider.mode,
            "catalog": provider.catalog(),
        }

    @router.post("/consents")
    def start_consent(payload: DigiLockerConsentRequest, request: Request):
        owner = accounts.require(request)
        try:
            return provider.start_consent(owner.id, payload.doctypes, payload.purpose)
        except DocumentProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/pull")
    def pull(payload: DigiLockerPullRequest, request: Request):
        owner = accounts.require(request)
        try:
            pulled = provider.pull_documents(owner.id, payload.consent_id, payload.uris)
        except DocumentProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

        imported = []
        existing = vault.list(owner)
        by_reference = {
            (doc["suggested"].get("reference") or doc["confirmed"].get("reference") if doc["confirmed"] else doc["suggested"].get("reference")): doc
            for doc in existing
            if doc["provenance"] == "digilocker_sandbox_verified"
        }
        for item in pulled:
            reference = item.suggested.get("reference")
            if reference and reference in by_reference:
                imported.append(by_reference[reference])
                continue
            saved = vault.add(
                owner,
                item.media,
                item.content,
                kind=item.doctype,
                provenance=item.provenance,
                suggested=item.suggested,
            )
            imported.append(saved)
        return {"imported": imported, "provider_id": provider.provider_id, "mode": provider.mode}

    return router
