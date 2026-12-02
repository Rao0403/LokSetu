from __future__ import annotations

import base64
import io
import json
from uuid import uuid4
from typing import Literal
from datetime import date

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.cases.api import CaseRoute
from app.cases.models import ReviewDraft, StrictModel
from app.db.sqlite import utc_now
from app.integrations.department_contract import DEPARTMENTS
from app.integrations.document_intelligence import analyse, normalize_field, REQUIRED
from app.core.locales import search_text


REUSE_TYPES = {"case_income_proof": "income", "case_enrolment": "enrolment", "case_certificate": "certificate"}


FIXTURES = {
    "enrolment": ("College enrolment letter", "ENROLMENT-DEMO-01"),
    "original": ("Original household income proof", "INCOME-OLD-DEMO-01"),
    "replacement": ("Replacement household income proof", "INCOME-NEW-DEMO-01"),
}


def synthetic_pdf(title, reference, document_date=None):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    name = NameObject
    page[name("/Resources")] = DictionaryObject({name("/Font"): DictionaryObject({
        name("/F1"): DictionaryObject({name("/Type"): name("/Font"), name("/Subtype"): name("/Type1"), name("/BaseFont"): name("/Helvetica")})
    })})
    stream = DecodedStreamObject()
    issued = f" 0 -30 Td (Issue date: {document_date}) Tj 0 -30 Td (Issued by: Simulated Revenue Department) Tj" if document_date else ""
    stream.set_data(f"BT /F1 23 Tf 45 720 Td (SYNTHETIC - DEMO ONLY) Tj /F1 16 Tf 0 -42 Td ({title}) Tj 0 -30 Td (Reference: {reference}) Tj{issued} ET".encode("ascii"))
    page[name("/Contents")] = stream
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class Upload(StrictModel):
    content: str = Field(max_length=2_800_000)
    media: Literal["application/pdf", "image/png", "image/jpeg"]


class Confirmation(ReviewDraft):
    title: str = Field(min_length=1, max_length=100)
    reference: str = Field(default="", max_length=80)
    document_type: Literal["unknown", "income", "enrolment", "certificate"] | None = None
    fields: dict[str, str] | None = Field(None, max_length=12)


class UseDocument(ReviewDraft):
    case_id: str = Field(pattern=r"^case-[a-f0-9]{32}$")
    purpose: Literal["income_proof", "enrolment", "revenue_certificate", "case_income_proof", "case_enrolment", "case_certificate"]
    fields: list[str] = Field(default_factory=list, max_length=12)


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
                CREATE TABLE IF NOT EXISTS vault_certificate_imports (owner_id TEXT NOT NULL, reference TEXT NOT NULL,
                    PRIMARY KEY(owner_id, reference));
            """)
            for table, column in (("vault_documents", "analysis"), ("vault_documents", "confirmed_fields"), ("vault_consents", "fields")):
                if column not in {item["name"] for item in conn.execute(f"PRAGMA table_info({table})")}:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    @staticmethod
    def _document(conn, owner, document_id):
        row = conn.execute("SELECT * FROM vault_documents WHERE id = ? AND owner_id = ?", (document_id, owner.id)).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found.")
        return row

    @staticmethod
    def _public(row):
        return {key: row[key] for key in ("id", "revision", "media", "kind", "provenance")} | {
            "suggested": json.loads(row["suggested"]), "confirmed": json.loads(row["confirmed"] or "null"),
            "analysis": json.loads(row["analysis"] or "null"), "confirmed_fields": json.loads(row["confirmed_fields"] or "{}")}

    def list(self, owner):
        with self.database.session() as conn:
            documents = conn.execute("SELECT * FROM vault_documents WHERE owner_id = ? ORDER BY rowid DESC", (owner.id,))
            return [self._public(row) | {"consents": [dict(grant) for grant in conn.execute(
                "SELECT id, case_id, purpose, revision, created_at, revoked, fields FROM vault_consents WHERE document_id = ?", (row["id"],))]}
                for row in documents]

    def add(self, owner, media, content, *, kind=None, provenance="uploaded_synthetic_unverified", once=False):
        signatures = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
        if len(content) > 2_000_000 or not content.startswith(signatures[media]):
            raise HTTPException(422, "Choose a PDF, PNG or JPEG matching its file type, up to 2 MB.")
        if kind is None and media == "application/pdf":
            kind = next((key for key, fields in FIXTURES.items() if synthetic_pdf(*fields) == content), None)
            if kind:
                provenance = "synthetic_template"
        analysis = analyse(media, content)
        suggested = {key: value for key, value in (("title", analysis["title"]),
                     ("reference", analysis["fields"].get("reference", {}).get("value"))) if value}
        if kind in FIXTURES:
            suggested = dict(zip(("title", "reference"), FIXTURES[kind]))
        document_id = "doc-" + uuid4().hex
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if kind == "issued":
                existing = conn.execute("""SELECT * FROM vault_documents WHERE owner_id = ? AND kind = 'issued'
                    AND json_extract(suggested, '$.reference') = ?""", (owner.id, suggested.get("reference"))).fetchone()
                if existing:
                    return self._public(existing)
                reference = suggested.get("reference")
                if once and conn.execute("SELECT 1 FROM vault_certificate_imports WHERE owner_id=? AND reference=?",
                                         (owner.id, reference)).fetchone():
                    return None
            if conn.execute("SELECT COUNT(*) FROM vault_documents WHERE owner_id = ?", (owner.id,)).fetchone()[0] >= 20:
                if once:
                    return None
                raise HTTPException(409, "Remove a document before adding another.")
            conn.execute("""INSERT INTO vault_documents (id, owner_id, revision, media, content, kind, provenance, suggested, analysis)
                            VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)""",
                         (document_id, owner.id, media, content, kind, provenance, json.dumps(suggested), json.dumps(analysis)))
            if kind == "issued" and suggested.get("reference"):
                conn.execute("INSERT OR IGNORE INTO vault_certificate_imports VALUES (?, ?)", (owner.id, suggested["reference"]))
            return self._public(self._document(conn, owner, document_id))

    def confirm(self, owner, document_id, request):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._document(conn, owner, document_id)
            if row["revision"] != request.expected_revision:
                raise HTTPException(409, "Document changed. Review its current fields.")
            fields = {"title": request.title.strip(), "reference": request.reference.strip()}
            if not fields["title"] or (row["kind"] and not fields["reference"]):
                raise HTTPException(422, "Enter the title and any required reference.")
            structured = {}
            analysis = json.loads(row["analysis"] or "{}")
            document_type = request.document_type if not row["kind"] else None
            kind = document_type or analysis.get("type")
            for name, raw in (request.fields or {}).items():
                if name not in set(REQUIRED.get(kind, ())) | set(analysis.get("fields", {})) | {"jurisdiction", "document_date", "issuing_authority"}:
                    raise HTTPException(422, "Unknown field for this document.")
                if not raw.strip():
                    continue
                value = normalize_field(name, raw.strip())
                if value is None:
                    raise HTTPException(422, f"Check the value for {name.replace('_', ' ')}.")
                structured[name] = value
            if fields["reference"] and kind in {"enrolment", "certificate"}:
                reference = normalize_field("reference", fields["reference"])
                if reference is None:
                    raise HTTPException(422, "Check the document reference.")
                structured["reference"] = reference
            if document_type:
                structured["document_type"] = document_type
            conn.execute("UPDATE vault_documents SET confirmed = ?, confirmed_fields = ?, revision = revision + 1 WHERE id = ?",
                         (json.dumps(fields), json.dumps(structured), document_id))
            return self._public(self._document(conn, owner, document_id))

    def grant(self, owner, document_id, request):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._document(conn, owner, document_id)
            case = self.cases._read(conn, request.case_id, owner)
            expected = {"income_proof": ("revenue", {"original", "replacement"}),
                        "enrolment": ("education", {"enrolment"}), "revenue_certificate": ("education", {"issued"})}
            if row["revision"] != request.expected_revision or not row["confirmed"]:
                raise HTTPException(409, "Review the current document before sharing it.")
            selected = sorted(set(request.fields))
            if request.purpose in REUSE_TYPES:
                review = self._review(row, case)
                if request.purpose not in review["purposes"] or not selected or not set(selected) <= review["confirmed"].keys():
                    raise HTTPException(422, "Select confirmed fields relevant to this case.")
                if set(selected) & {issue["field"] for issue in review["conflicts"]}:
                    raise HTTPException(409, "Resolve the conflicting information before sharing these fields.")
            else:
                department, kinds = expected[request.purpose]
                if DEPARTMENTS.get(case["service_id"]) != department or row["kind"] not in kinds or selected:
                    raise HTTPException(422, "This synthetic template does not match the selected case purpose.")
                if json.loads(row["confirmed"]) != json.loads(row["suggested"]):
                    raise HTTPException(409, "Confirm the unchanged synthetic reference before sharing it.")
            existing = conn.execute("""SELECT id FROM vault_consents WHERE document_id = ? AND case_id = ? AND revision = ?
                AND purpose = ? AND COALESCE(fields, '[]') = ? AND revoked = 0""",
                (document_id, case["id"], row["revision"], request.purpose, json.dumps(selected))).fetchone()
            if existing:
                return {"id": existing["id"]}
            grant = "grant-" + uuid4().hex
            conn.execute("""INSERT INTO vault_consents (id, document_id, case_id, revision, purpose, created_at, fields)
                            VALUES (?, ?, ?, ?, ?, ?, ?)""",
                         (grant, document_id, case["id"], row["revision"], request.purpose, utc_now(), json.dumps(selected)))
            return {"id": grant}

    @staticmethod
    def _review(row, case):
        analysis = json.loads(row["analysis"] or "{}")
        confirmed = json.loads(row["confirmed_fields"] or "{}")
        kind = confirmed.pop("document_type", analysis.get("type"))
        values = {key: field["value"] for key, field in analysis.get("fields", {}).items()} | confirmed
        comparisons = {"income_amount": "parent_guardian_annual_income", "academic_year": "academic_year",
                       "jurisdiction": "resident_state"}
        conflicts = []
        for key, fact in comparisons.items():
            saved = case["facts"].get(fact, {})
            value = values.get(key)
            if value is None or not saved.get("confirmed"):
                continue
            same = search_text(str(value)) == search_text(str(saved["value"])) if key == "jurisdiction" else value == saved["value"]
            if not same:
                conflicts.append({"field": key, "document_value": value, "case_value": saved["value"],
                                  "reason": "Confirm whether the document and saved fact cover the same person, period and scope."})
        if values.get("document_date", "") > date.today().isoformat():
            conflicts.append({"field": "document_date", "document_value": values["document_date"], "case_value": None,
                              "reason": "The document reports a future issue date. Check the date."})
        service = case["service_id"]
        purposes = {
            "mh-mahadbt-scholarship": set(REUSE_TYPES),
            "mh-income-certificate": {"case_income_proof"},
            "ka-income-certificate": {"case_income_proof"},
        }.get(service, set())
        saved_name = (case.get("draft") or {}).get("fields", {}).get("applicant_name")
        if saved_name and values.get("name") and search_text(saved_name) != search_text(values["name"]):
            conflicts.append({"field": "name", "document_value": values["name"], "case_value": saved_name,
                              "reason": "Check that the document belongs to the applicant."})
        return {"confirmed": confirmed, "conflicts": conflicts,
                "purposes": sorted(purpose for purpose in purposes if REUSE_TYPES[purpose] == kind),
                "status": "citizen_review_only"}

    def review_case(self, owner, document_id, case_id):
        with self.database.session() as conn:
            return self._review(self._document(conn, owner, document_id), self.cases._read(conn, case_id, owner))

    def case_material(self, owner, case_id, *, conn=None, case=None):
        if conn is None:
            with self.database.session() as connection:
                return self.case_material(owner, case_id, conn=connection)
        case = case if case is not None else self.cases._read(conn, case_id, owner)
        rows = conn.execute("""SELECT d.*, g.fields AS scope FROM vault_documents d
            JOIN vault_consents g ON d.id = g.document_id AND d.revision = g.revision
            WHERE d.owner_id = ? AND g.case_id = ? AND g.revoked = 0 AND g.purpose GLOB 'case_*'""",
            (owner.id, case_id)).fetchall()
        candidates, blockers = {}, []
        mapping = {"name": "applicant_name", "institution": "institution_name", "course": "course_name"}
        for row in rows:
            review = self._review(row, case)
            scope = json.loads(row["scope"] or "[]")
            for issue in review["conflicts"]:
                if issue["field"] in scope:
                    blockers.append(issue)
            for key in scope:
                if key in mapping and key in review["confirmed"]:
                    candidates.setdefault(mapping[key], set()).add(review["confirmed"][key])
        hints = {key: next(iter(values)) for key, values in candidates.items() if len(values) == 1}
        for key, values in candidates.items():
            if len(values) > 1:
                blockers.append({"field": key, "document_value": ", ".join(sorted(values)), "case_value": None,
                                 "reason": "The shared documents report different values. Check which one applies."})
        return {"draft_suggestions": {} if blockers else hints, "conflicts": blockers}

    def keep_certificate(self, owner, event, *, automatic=False):
        with self.database.session() as conn:
            existing = conn.execute("""SELECT * FROM vault_documents WHERE owner_id = ? AND kind = 'issued'
                AND json_extract(suggested, '$.reference') = ?""", (owner.id, event["certificate"])).fetchone()
        if existing:
            return self._public(existing)
        try:
            return self.add(owner, "application/pdf", synthetic_pdf("Simulated Revenue certificate", event["certificate"], event["observed_at"][:10]),
                            kind="issued", provenance="simulated_provider", once=automatic)
        except HTTPException as exc:
            if not automatic or exc.status_code != 409:
                raise
            return None

    @staticmethod
    def suggested_proofs(conn, owner_id, kinds, certificate=None):
        rows = conn.execute("""SELECT id, kind, suggested, confirmed FROM vault_documents
            WHERE owner_id = ? AND kind IS NOT NULL ORDER BY rowid DESC""", (owner_id,))
        return [{"id": row["id"], "kind": row["kind"], "title": json.loads(row["suggested"]).get("title"),
                 "confirmed": row["confirmed"] is not None} for row in rows if row["kind"] in kinds
                and (row["kind"] != "issued" or json.loads(row["suggested"]).get("reference") == certificate)][:6]

    @staticmethod
    def shared(conn, case_id, case_owner_id):
        return [dict(row) for row in conn.execute("""SELECT g.id, g.purpose, d.kind,
            json_extract(d.confirmed, '$.reference') AS reference FROM vault_consents g
            JOIN vault_documents d ON d.id = g.document_id AND d.revision = g.revision
            WHERE g.case_id = ? AND d.owner_id = ? AND g.revoked = 0 AND g.purpose IN ('income_proof', 'enrolment', 'revenue_certificate')
            ORDER BY g.rowid DESC""", (case_id, case_owner_id))]


def create_vault_router(vault, accounts, sandbox):
    router = APIRouter(prefix="/documents", route_class=CaseRoute)

    @router.get("")
    def list_documents(request: Request):
        return {"documents": vault.list(accounts.require(request))}

    @router.get("/for-case/{case_id}")
    def material(case_id: str, request: Request):
        return vault.case_material(accounts.require(request), case_id)

    @router.post("/samples/{kind}")
    def sample(kind: str, request: Request):
        owner = accounts.require(request)
        if kind not in FIXTURES:
            raise HTTPException(404, "Synthetic sample not found.")
        return vault.add(owner, "application/pdf", synthetic_pdf(*FIXTURES[kind]), kind=kind, provenance="synthetic_template")

    @router.post("")
    def upload(payload: Upload, request: Request):
        owner = accounts.require(request)
        try:
            content = base64.b64decode(payload.content, validate=True)
        except ValueError:
            raise HTTPException(422, "Choose a valid PDF or image file.") from None
        return vault.add(owner, payload.media, content)

    @router.post("/issued/{case_id}")
    def issue(case_id: str, request: Request):
        owner = accounts.require(request)
        if sandbox is None:
            raise HTTPException(503, "The sandbox is unavailable.")
        event = sandbox.view(owner, case_id)["latest"]
        if not event or event["department"] != "revenue" or event["status"] != "approved" or not event["certificate"]:
            raise HTTPException(409, "Wait for simulated Revenue issuance.")
        return vault.keep_certificate(owner, event)

    @router.get("/{document_id}/case-review/{case_id}")
    def compare(document_id: str, case_id: str, request: Request):
        return vault.review_case(accounts.require(request), document_id, case_id)

    @router.get("/{document_id}/download")
    def download(document_id: str, request: Request):
        owner = accounts.require(request)
        with vault.database.session() as conn:
            row = vault._document(conn, owner, document_id)
        extension = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[row["media"]]
        return Response(row["content"], media_type=row["media"], headers={"X-Content-Type-Options": "nosniff",
                         "Content-Disposition": f'attachment; filename="demo-document.{extension}"'})

    @router.post("/{document_id}/confirm")
    def confirm(document_id: str, payload: Confirmation, request: Request):
        return vault.confirm(accounts.require(request), document_id, payload)

    @router.post("/{document_id}/consents")
    def grant(document_id: str, payload: UseDocument, request: Request):
        return vault.grant(accounts.require(request), document_id, payload)

    @router.delete("/{document_id}/consents/{grant_id}")
    def revoke(document_id: str, grant_id: str, request: Request):
        owner = accounts.require(request)
        with vault.database.session() as conn:
            vault._document(conn, owner, document_id)
            if not conn.execute("UPDATE vault_consents SET revoked = 1 WHERE id = ? AND document_id = ?", (grant_id, document_id)).rowcount:
                raise HTTPException(404, "Document consent not found.")
        return {"revoked": True}

    @router.delete("/{document_id}")
    def remove(document_id: str, request: Request):
        owner = accounts.require(request)
        with vault.database.session() as conn:
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("BEGIN IMMEDIATE")
            vault._document(conn, owner, document_id)
            conn.execute("DELETE FROM vault_consents WHERE document_id = ?", (document_id,))
            conn.execute("DELETE FROM vault_documents WHERE id = ?", (document_id,))
        return {"deleted": True}

    return router
