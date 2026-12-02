from __future__ import annotations

import base64
import io
import json
from uuid import uuid4
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import Field, field_validator
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.cases.api import CaseRoute
from app.cases.models import ReviewDraft, StrictModel
from app.db.sqlite import utc_now
from app.integrations.department_contract import DEPARTMENTS


FIXTURES = {
    "enrolment": ("College enrolment letter", "ENROLMENT-DEMO-01"),
    "original": ("Original household income proof", "INCOME-OLD-DEMO-01"),
    "replacement": ("Replacement household income proof", "INCOME-NEW-DEMO-01"),
}


def synthetic_pdf(title, reference):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    name = NameObject
    page[name("/Resources")] = DictionaryObject({name("/Font"): DictionaryObject({
        name("/F1"): DictionaryObject({name("/Type"): name("/Font"), name("/Subtype"): name("/Type1"), name("/BaseFont"): name("/Helvetica")})
    })})
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 23 Tf 45 720 Td (SYNTHETIC - DEMO ONLY) Tj /F1 16 Tf 0 -42 Td ({title}) Tj 0 -30 Td (Reference: {reference}) Tj ET".encode("ascii"))
    page[name("/Contents")] = stream
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class Upload(StrictModel):
    content: str = Field(max_length=2_800_000)
    media: Literal["application/pdf", "image/png", "image/jpeg"]


DocumentType = Literal[
    "income_certificate",
    "caste_certificate",
    "domicile_certificate",
    "enrolment_letter",
    "ration_card",
    "identity_proof",
    "other",
]


class DocumentAttributes(StrictModel):
    document_type: DocumentType | None = None
    holder_name: str | None = Field(default=None, min_length=1, max_length=120)
    state: str | None = Field(default=None, min_length=1, max_length=80)
    district: str | None = Field(default=None, min_length=1, max_length=80)
    annual_income_inr: int | None = Field(default=None, ge=0, le=1_000_000_000)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    academic_year: str | None = Field(default=None, pattern=r"^20\d{2}-\d{2}$")
    issue_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    issuing_authority: str | None = Field(default=None, min_length=1, max_length=160)

    @field_validator("holder_name", "state", "district", "category", "issuing_authority", mode="before")
    @classmethod
    def strip_optional_text(cls, value):
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value


class Confirmation(ReviewDraft):
    title: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=80)
    attributes: DocumentAttributes | None = None


class UseDocument(ReviewDraft):
    case_id: str = Field(pattern=r"^case-[a-f0-9]{32}$")
    purpose: Literal["income_proof", "enrolment", "revenue_certificate", "case_autofill"]


class DocumentVault:
    def __init__(self, cases):
        self.cases, self.database = cases, cases.database
        with self.database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS vault_documents (
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, revision INTEGER NOT NULL, media TEXT NOT NULL,
                    content BLOB NOT NULL, kind TEXT, provenance TEXT NOT NULL, suggested TEXT NOT NULL, confirmed TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_vault_owner ON vault_documents(owner_id);
                CREATE TABLE IF NOT EXISTS vault_consents (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, case_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, purpose TEXT NOT NULL, created_at TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_vault_consent_case ON vault_consents(case_id);
            """)

    @staticmethod
    def _document(conn, owner, document_id):
        row = conn.execute("SELECT * FROM vault_documents WHERE id = ? AND owner_id = ?", (document_id, owner.id)).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found.")
        return row

    @staticmethod
    def _public(row):
        return {key: row[key] for key in ("id", "revision", "media", "kind", "provenance")} | {
            "suggested": json.loads(row["suggested"]), "confirmed": json.loads(row["confirmed"] or "null")}

    def list(self, owner):
        with self.database.session() as conn:
            documents = conn.execute("SELECT * FROM vault_documents WHERE owner_id = ? ORDER BY rowid DESC", (owner.id,))
            return [self._public(row) | {"consents": [dict(grant) for grant in conn.execute(
                "SELECT id, case_id, purpose, revision, created_at, revoked FROM vault_consents WHERE document_id = ?", (row["id"],))]}
                for row in documents]

    def add(self, owner, media, content, *, kind=None, provenance="uploaded_synthetic_unverified", suggested=None):
        signatures = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
        if len(content) > 2_000_000 or not content.startswith(signatures[media]):
            raise HTTPException(422, "Choose a PDF, PNG or JPEG matching its file type, up to 2 MB.")
        if kind is None and media == "application/pdf":
            kind = next((key for key, fields in FIXTURES.items() if synthetic_pdf(*fields) == content), None)
            if kind:
                provenance = "synthetic_template"
        extracted = dict(suggested) if suggested else {}
        if media == "application/pdf" and not extracted:
            try:
                # Only the generated demo templates are parsed. Other uploads remain private and require manual entry.
                if provenance != "uploaded_synthetic_unverified":
                    lines = (PdfReader(io.BytesIO(content)).pages[0].extract_text() or "").splitlines()
                    if len(lines) == 3 and lines[0] == "SYNTHETIC - DEMO ONLY" and lines[2].startswith("Reference: "):
                        extracted = {"title": lines[1], "reference": lines[2][11:]}
            except (ValueError, IndexError):
                extracted = {}
        document_id = "doc-" + uuid4().hex
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if kind == "issued":
                existing = conn.execute("""SELECT * FROM vault_documents WHERE owner_id = ? AND kind = 'issued'
                    AND json_extract(suggested, '$.reference') = ?""", (owner.id, extracted.get("reference"))).fetchone()
                if existing:
                    return self._public(existing)
            if conn.execute("SELECT COUNT(*) FROM vault_documents WHERE owner_id = ?", (owner.id,)).fetchone()[0] >= 20:
                raise HTTPException(409, "Remove a document before adding another.")
            conn.execute("INSERT INTO vault_documents VALUES (?, ?, 1, ?, ?, ?, ?, ?, NULL)",
                         (document_id, owner.id, media, content, kind, provenance, json.dumps(extracted)))
            return self._public(self._document(conn, owner, document_id))

    def confirm(self, owner, document_id, request):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._document(conn, owner, document_id)
            if row["revision"] != request.expected_revision:
                raise HTTPException(409, "Document changed. Review its current fields.")
            fields = {"title": request.title.strip(), "reference": request.reference.strip()}
            if not all(fields.values()):
                raise HTTPException(422, "Enter both document fields.")
            if request.attributes:
                attrs = request.attributes.model_dump(exclude_none=True)
                if attrs:
                    fields["attributes"] = attrs
            conn.execute("UPDATE vault_documents SET confirmed = ?, revision = revision + 1 WHERE id = ?", (json.dumps(fields), document_id))
            return self._public(self._document(conn, owner, document_id))

    def grant(self, owner, document_id, request):
        from app.cases.autofill import apply_document_to_case

        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._document(conn, owner, document_id)
            case = self.cases._read(conn, request.case_id, owner)
            if row["revision"] != request.expected_revision or not row["confirmed"]:
                raise HTTPException(409, "Confirm the current document fields before sharing.")
            confirmed_data = json.loads(row["confirmed"])
            if request.purpose != "case_autofill":
                expected = {"income_proof": ("revenue", {"original", "replacement"}),
                            "enrolment": ("education", {"enrolment"}), "revenue_certificate": ("education", {"issued"})}
                department, kinds = expected[request.purpose]
                if DEPARTMENTS.get(case["service_id"]) != department or row["kind"] not in kinds:
                    raise HTTPException(422, "This synthetic template does not match the selected case purpose.")
                suggested_data = json.loads(row["suggested"])
                if (confirmed_data.get("title") != suggested_data.get("title")
                        or confirmed_data.get("reference") != suggested_data.get("reference")):
                    raise HTTPException(409, "Confirm the unchanged synthetic reference before sharing it.")
            existing = conn.execute("""SELECT id FROM vault_consents WHERE document_id = ? AND case_id = ? AND revision = ?
                AND purpose = ? AND revoked = 0""", (document_id, case["id"], row["revision"], request.purpose)).fetchone()
            if existing:
                return {"id": existing["id"]}
            grant_id = "grant-" + uuid4().hex
            conn.execute("INSERT INTO vault_consents VALUES (?, ?, ?, ?, ?, ?, 0)",
                         (grant_id, document_id, case["id"], row["revision"], request.purpose, utc_now()))
            applied = None
            if request.purpose == "case_autofill":
                applied = apply_document_to_case(conn, case, row, confirmed_data, grant_id)
            return {"id": grant_id, **({"applied": applied} if applied is not None else {})}

    @staticmethod
    def shared(conn, case_id, case_owner_id):
        return [dict(row) for row in conn.execute("""SELECT g.id, g.purpose, d.kind,
            json_extract(d.confirmed, '$.reference') AS reference FROM vault_consents g
            JOIN vault_documents d ON d.id = g.document_id AND d.revision = g.revision
            WHERE g.case_id = ? AND d.owner_id = ? AND g.revoked = 0 ORDER BY g.rowid DESC""", (case_id, case_owner_id))]


def create_vault_router(vault, accounts, sandbox):
    router = APIRouter(prefix="/documents", route_class=CaseRoute)

    @router.get("")
    def list_documents(request: Request):
        return {"documents": vault.list(accounts.require(request))}

    @router.post("/samples/{kind}")
    def sample(kind: str, request: Request):
        owner = accounts.require(request)
        if kind not in FIXTURES:
            raise HTTPException(404, "Synthetic sample not found.")
        return vault.add(owner, "application/pdf", synthetic_pdf(*FIXTURES[kind]), kind=kind, provenance="synthetic_template")

    @router.post("")
    def upload(payload: Upload, request: Request):
        owner = accounts.require(request)
        content = base64.b64decode(payload.content, validate=True)
        return vault.add(owner, payload.media, content)

    @router.post("/issued/{case_id}")
    def issue(case_id: str, request: Request):
        owner = accounts.require(request)
        if sandbox is None:
            raise HTTPException(503, "The sandbox is unavailable.")
        event = sandbox.view(owner, case_id)["latest"]
        if not event or event["department"] != "revenue" or event["status"] != "approved" or not event["certificate"]:
            raise HTTPException(409, "Wait for simulated Revenue issuance.")
        return vault.add(owner, "application/pdf", synthetic_pdf("Simulated Revenue certificate", event["certificate"]),
                         kind="issued", provenance="simulated_provider")

    @router.get("/{document_id}/download")
    def download(document_id: str, request: Request, inline: bool = Query(default=False)):
        owner = accounts.require(request)
        with vault.database.session() as conn:
            row = vault._document(conn, owner, document_id)
        extension = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[row["media"]]
        disposition = "inline" if inline else "attachment"
        return Response(row["content"], media_type=row["media"], headers={"X-Content-Type-Options": "nosniff",
                         "Content-Disposition": f'{disposition}; filename="demo-document.{extension}"'})

    @router.post("/{document_id}/confirm")
    def confirm(document_id: str, payload: Confirmation, request: Request):
        return vault.confirm(accounts.require(request), document_id, payload)

    @router.post("/{document_id}/consents")
    def grant(document_id: str, payload: UseDocument, request: Request):
        return vault.grant(accounts.require(request), document_id, payload)

    @router.delete("/{document_id}/consents/{grant_id}")
    def revoke(document_id: str, grant_id: str, request: Request):
        from app.cases.autofill import revoke_document_from_case

        owner = accounts.require(request)
        with vault.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            vault._document(conn, owner, document_id)
            consent = conn.execute(
                "SELECT case_id, purpose FROM vault_consents WHERE id = ? AND document_id = ? AND revoked = 0",
                (grant_id, document_id),
            ).fetchone()
            if consent is None:
                raise HTTPException(404, "Document consent not found.")
            conn.execute("UPDATE vault_consents SET revoked = 1 WHERE id = ? AND document_id = ?", (grant_id, document_id))
            if consent["purpose"] == "case_autofill":
                case = vault.cases._read(conn, consent["case_id"], owner)
                revoke_document_from_case(conn, case, grant_id)
        return {"revoked": True}

    @router.delete("/{document_id}")
    def remove(document_id: str, request: Request):
        from app.cases.autofill import revoke_document_from_case

        owner = accounts.require(request)
        with vault.database.session() as conn:
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("BEGIN IMMEDIATE")
            vault._document(conn, owner, document_id)
            active = conn.execute(
                "SELECT id, case_id FROM vault_consents WHERE document_id = ? AND purpose = 'case_autofill' AND revoked = 0",
                (document_id,),
            ).fetchall()
            for grant_row in active:
                case = vault.cases._read(conn, grant_row["case_id"], owner)
                revoke_document_from_case(conn, case, grant_row["id"])
            conn.execute("DELETE FROM vault_consents WHERE document_id = ?", (document_id,))
            conn.execute("DELETE FROM vault_documents WHERE id = ?", (document_id,))
        return {"deleted": True}

    return router
