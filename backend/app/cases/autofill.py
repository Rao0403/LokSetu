from __future__ import annotations

import json

from app.cases.models import FACT_FIELDS
from app.cases.preparation import form_fields
from app.cases.readiness import applicable_groups
from app.cases.store import CaseStore
from app.db.sqlite import utc_now


ATTRIBUTE_TO_FACT = {
    "state": "resident_state",
    "district": "district",
    "annual_income_inr": "parent_guardian_annual_income",
    "category": "category",
    "academic_year": "academic_year",
}

DOCUMENT_TYPE_TO_CASE_DOCS = {
    "income_certificate": (
        "tahsildar_income_certificate",
        "income_evidence",
        "income_tax_statement",
        "salary_slip",
        "income_bank_statement",
        "circle_officer_verification",
        "form_16",
        "salary_pension_bank_certificate",
        "agricultural_records_talathi",
    ),
    "caste_certificate": ("caste_certificate", "relative_caste_certificate"),
    "ration_card": ("ration_card", "address_proof", "residence_evidence"),
    "identity_proof": ("identity_proof", "government_identity_card", "voter_id", "passport"),
}


def apply_document_to_case(connection, case: dict, document_row, confirmed_payload: dict, grant_id: str) -> dict:
    """Populate matching case facts, readiness proofs, and draft fields from a consented vault document."""
    attrs = confirmed_payload.get("attributes") or {}
    reference = confirmed_payload.get("reference") or ""
    provenance = document_row["provenance"]
    document_id = document_row["id"]
    now = utc_now()
    applied = {"facts": [], "documents": [], "draft_fields": []}

    for attr_key, fact_key in ATTRIBUTE_TO_FACT.items():
        if attr_key not in attrs or fact_key not in FACT_FIELDS:
            continue
        existing = case["facts"].get(fact_key)
        # Preserve explicit manual citizen entries unless they came from an earlier vault grant or are absent.
        if existing is None or existing.get("grant_id") == grant_id or not existing.get("confirmed"):
            case["facts"][fact_key] = {
                "value": attrs[attr_key],
                "confirmed": True,
                "updated_at": now,
                "origin": provenance,
                "document_id": document_id,
                "grant_id": grant_id,
                "document_reference": reference,
            }
            applied["facts"].append(fact_key)

    doc_type = attrs.get("document_type") or document_row["kind"]
    groups, _ = applicable_groups(case)
    allowed_keys = {alt for group in groups for alt in group["alternatives"]}
    for candidate_key in DOCUMENT_TYPE_TO_CASE_DOCS.get(doc_type, ()):
        if candidate_key in allowed_keys:
            existing_doc = case["documents"].get(candidate_key)
            if existing_doc is None or existing_doc.get("grant_id") == grant_id or not existing_doc.get("available"):
                case["documents"][candidate_key] = {
                    "available": True,
                    "note": f"Linked from vault ({reference})" if reference else "Linked from vault",
                    "origin": provenance,
                    "document_id": document_id,
                    "grant_id": grant_id,
                    "reference": reference,
                    "updated_at": now,
                }
                applied["documents"].append(candidate_key)

    holder_name = attrs.get("holder_name")
    spec_ids = {field["id"] for field in form_fields(case["service_id"])}
    if holder_name and "applicant_name" in spec_ids:
        draft = case.get("draft") or {"fields": {}, "version": 0, "history": []}
        fields = dict(draft.get("fields") or {})
        sources = dict(case.get("draft_sources") or {})
        if not fields.get("applicant_name") or sources.get("applicant_name", {}).get("grant_id") == grant_id:
            fields["applicant_name"] = holder_name
            sources["applicant_name"] = {
                "origin": provenance,
                "document_id": document_id,
                "grant_id": grant_id,
                "reference": reference,
                "linked_at": now,
            }
            case["draft_sources"] = sources
            case["draft"] = {
                "fields": fields,
                "version": draft.get("version", 0) + (0 if draft.get("version") and draft["fields"] == fields else 1),
                "history": draft.get("history", []),
                "updated_at": now,
                "status": "editing",
                "reviewed_revision": None,
                "review_sha256": None,
            }
            applied["draft_fields"].append("applicant_name")

    if any(applied.values()) or case.get("draft"):
        if case.get("draft") and not applied["draft_fields"] and (applied["facts"] or applied["documents"]):
            case["draft"]["reviewed_revision"] = None
            case["draft"]["review_sha256"] = None
        case["revision"] += 1
        case["updated_at"] = now
        connection.execute(
            "UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?",
            (case["revision"], json.dumps(case, ensure_ascii=False), case["id"]),
        )
        CaseStore._event(
            connection,
            case,
            "vault_autofill_applied",
            {"grant_id": grant_id, "document_id": document_id, "origin": provenance, **applied},
        )
    return applied


def revoke_document_from_case(connection, case: dict, grant_id: str) -> bool:
    """Remove facts, checklist links, and draft pre-fills originating from a revoked vault consent."""
    now = utc_now()
    changed = False

    for key in [k for k, fact in case["facts"].items() if fact.get("grant_id") == grant_id]:
        del case["facts"][key]
        changed = True

    for key in [k for k, doc in case["documents"].items() if doc.get("grant_id") == grant_id]:
        del case["documents"][key]
        changed = True

    sources = dict(case.get("draft_sources") or {})
    draft = case.get("draft")
    if draft:
        fields = dict(draft.get("fields") or {})
        for key in [k for k, meta in sources.items() if meta.get("grant_id") == grant_id]:
            del sources[key]
            fields.pop(key, None)
            changed = True
        if changed:
            draft["fields"] = fields
            draft["reviewed_revision"] = None
            draft["review_sha256"] = None
            draft["status"] = "editing"
            case["draft_sources"] = sources

    if changed:
        case["revision"] += 1
        case["updated_at"] = now
        connection.execute(
            "UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?",
            (case["revision"], json.dumps(case, ensure_ascii=False), case["id"]),
        )
        CaseStore._event(connection, case, "vault_autofill_revoked", {"grant_id": grant_id})
    return changed
