from __future__ import annotations

from app.cases.policy import digest
from app.cases.readiness import readiness_fingerprint


FORM_VERSION = "preparation-sheet-2026-11-06.1"
COMMON_FIELDS = [
    {"id": "applicant_name", "label": "Applicant name", "required": True, "max_length": 120},
    {"id": "correspondence_address", "label": "Correspondence address", "required": True, "max_length": 500},
    {"id": "purpose", "label": "Purpose", "required": True, "max_length": 400},
]
SCHOLARSHIP_FIELDS = [
    {"id": "course_name", "label": "Course name", "required": True, "max_length": 180},
    {"id": "institution_name", "label": "Institution name", "required": True, "max_length": 200},
]


def form_fields(service_id):
    return COMMON_FIELDS + (SCHOLARSHIP_FIELDS if service_id == "mh-mahadbt-scholarship" else [])


def preparation_fingerprint():
    return digest({"version": FORM_VERSION, "common": COMMON_FIELDS, "scholarship": SCHOLARSHIP_FIELDS})


def preparation_input(case, policy, current):
    # Includes every dependency that can invalidate a citizen's review.
    source_versions = sorted((hit.id, hit.text_sha256, hit.content_sha256) for hit in current.values() if case["service_id"] in hit.service_ids)
    return digest({"facts": case["facts"], "documents": case["documents"],
                   "reported_or_provider_observations": [item for item in case["tracking"] if item["origin"] != "simulated"],
                   "fields": (case["draft"] or {}).get("fields", {}), "policy": policy.fingerprint,
                   "readiness": readiness_fingerprint(), "form": preparation_fingerprint(), "evidence": source_versions})


def preparation_view(case, policy, current):
    draft = case["draft"] or {}
    values = draft.get("fields", {})
    missing = [field["id"] for field in form_fields(case["service_id"]) if field["required"] and not values.get(field["id"], "").strip()]
    input_hash = preparation_input(case, policy, current)
    return {"version": FORM_VERSION, "fields": form_fields(case["service_id"]), "values": values,
            "missing_fields": missing, "input_sha256": input_hash,
            "review_valid": bool(draft.get("status") == "reviewed" and draft.get("reviewed_revision")
                                 and draft.get("review_sha256") == input_hash and not missing),
            "status": draft.get("status", "not_started"),
            "scope": "LokSetu preparation sheet, not an official government form. Required fields here are prototype preparation checks; official fields and acceptance remain unverified."}


def validate_changes(service_id, changes):
    specs = {field["id"]: field for field in form_fields(service_id)}
    for key, value in changes.items():
        if key not in specs:
            raise ValueError("Unsupported preparation field: " + key)
        if len(value) > specs[key]["max_length"] or any(ord(char) < 32 and char not in "\n\t" for char in value):
            raise ValueError("Invalid or excessively long preparation field: " + key)
