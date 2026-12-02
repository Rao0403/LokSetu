from __future__ import annotations

from app.cases.policy import digest
from app.cases.readiness import CASTE_CERTIFICATE, GRUHA_LAKSHMI, NSP, PMAYG, PMJAY, PM_KISAN, readiness_fingerprint, service_policy_fingerprint
from app.core.districts import KARNATAKA_DOCUMENT_SOURCES


FORM_VERSION = "preparation-sheet-2026-12-01.1"
SCHOLARSHIP = "mh-mahadbt-scholarship"
INCOME_CERTIFICATE = "mh-income-certificate"
COMMON_FIELDS = [
    {"id": "applicant_name", "label": "Applicant name", "required": True, "max_length": 120},
    {"id": "correspondence_address", "label": "Correspondence address", "required": True, "max_length": 500},
    {"id": "purpose", "label": "Purpose", "required": True, "max_length": 400},
]
SCHOLARSHIP_FIELDS = [
    {"id": "course_name", "label": "Course name", "required": True, "max_length": 180},
    {"id": "institution_name", "label": "Institution name", "required": True, "max_length": 200},
]
CASE_FIELDS = {
    SCHOLARSHIP: (("academic_year", "Academic year"),),
    INCOME_CERTIFICATE: (("district", "Application district"),),
}


def form_fields(service_id):
    if service_id == PM_KISAN:
        return [{"id": "registration_or_verification_step", "label": "Registration or verification step to check", "required": True, "max_length": 80,
                 "options": ["Check registration", "Check land-record linking", "Check bank linking", "Complete e-KYC", "Check benefit status"]}]
    if service_id == CASTE_CERTIFICATE:
        return [{"id": "document_preparation_step", "label": "Next step for this certificate", "required": True, "max_length": 80,
                 "options": ["Compare proofs with the portal", "Ask the Revenue Department about my documents", "Review the official application"]}]
    if service_id in KARNATAKA_DOCUMENT_SOURCES:
        return [{"id": "document_preparation_step", "label": "Next step for this certificate", "required": True, "max_length": 80,
                 "options": ["Confirm my district checklist", "Ask the local AJSK office about my documents", "Review the official application"]}]
    if service_id == PMJAY:
        return [{"id": "beneficiary_check_step", "label": "PM-JAY verification step to prepare", "required": True, "max_length": 80,
                 "options": ["Check family eligibility on NHA portal", "Check senior-citizen (70+) Vaya Vandana card", "Locate an empanelled hospital"]}]
    if service_id == PMAYG:
        return [{"id": "housing_check_step", "label": "PMAY-G verification step to prepare", "required": True, "max_length": 80,
                 "options": ["Check Awaas+ / SECC beneficiary list", "Confirm rural household details with Gram Panchayat", "Verify Aadhaar-linked bank account"]}]
    if service_id == NSP:
        return [{"id": "nsp_preparation_step", "label": "NSP preparation step", "required": True, "max_length": 80,
                 "options": ["Generate OTR on National Scholarship Portal", "Check PM-USP / central scheme eligibility", "Verify institute registration and marksheet"]}]
    if service_id == GRUHA_LAKSHMI:
        return [{"id": "gruha_lakshmi_step", "label": "Gruha Lakshmi preparation step", "required": True, "max_length": 80,
                 "options": ["Confirm woman head on ration card", "Verify Aadhaar-seeded bank account", "Check status or apply via Seva Sindhu / Grama One"]}]
    return COMMON_FIELDS + (SCHOLARSHIP_FIELDS if service_id == SCHOLARSHIP else [])


def preparation_fingerprint(service_id=None):
    if service_id is None:
        return digest({"version": FORM_VERSION, "common": COMMON_FIELDS, "scholarship": SCHOLARSHIP_FIELDS, "case_fields": CASE_FIELDS})
    return digest({"fields": form_fields(service_id), "case_fields": case_fields_for(service_id)})


def case_fields_for(service_id):
    if service_id in KARNATAKA_DOCUMENT_SOURCES:
        return (("district", "Application district"),)
    return CASE_FIELDS.get(service_id, ())


def preparation_input(case, policy, current, *, legacy=False):
    # Includes every dependency that can invalidate a citizen's review.
    service_id = case["service_id"]
    source_versions = sorted((hit.id, hit.text_sha256, hit.content_sha256) for hit in current.values() if service_id in hit.service_ids)
    scope = None if legacy else service_id
    return digest({"facts": case["facts"], "documents": case["documents"],
                   "reported_or_provider_observations": [item for item in case["tracking"] if item["origin"] != "simulated"],
                   "fields": (case["draft"] or {}).get("fields", {}), "policy": policy.fingerprint if legacy else service_policy_fingerprint(service_id, policy),
                   "readiness": readiness_fingerprint(scope), "form": preparation_fingerprint(scope), "evidence": source_versions})


def preparation_view(case, policy, current):
    draft = case["draft"] or {}
    values = draft.get("fields", {})
    fields = form_fields(case["service_id"])
    missing = [field["id"] for field in fields if field["required"] and not values.get(field["id"], "").strip()]
    draft_sources = case.get("draft_sources") or {}
    provenance = {key: (draft_sources[key] if key in draft_sources else {"origin": "preparation_entry"})
                  for key in values if values[key]}
    case_fields = []
    for key, label in case_fields_for(case["service_id"]):
        fact = case["facts"].get(key) or {}
        confirmed = fact.get("confirmed")
        case_fields.append({"id": key, "label": label, "value": fact["value"] if confirmed else None})
        if confirmed:
            provenance[key] = {"origin": fact["origin"] if fact.get("grant_id") else "confirmed_case_fact",
                               "collection": fact.get("collection"),
                               "document_reference": fact.get("document_reference"),
                               "confirmed_at": fact["updated_at"]}
    input_hash = preparation_input(case, policy, current)
    review_hash = draft.get("review_sha256")
    review_valid = (draft.get("status") == "reviewed" and draft.get("reviewed_revision") and review_hash and not missing
                    and (review_hash == input_hash or (not draft.get("review_schema") and review_hash == preparation_input(case, policy, current, legacy=True))))
    return {"version": FORM_VERSION, "kind": "loksetu_preparation_sheet",
            "fields": fields, "values": values, "case_fields": case_fields, "field_provenance": provenance,
            "missing_fields": missing, "input_sha256": input_hash,
            "review_valid": bool(review_valid),
            "status": draft.get("status", "not_started"),
            "scope": "Use this LokSetu sheet to organize your application. Fields marked for review apply to this sheet. Verify the official form and document requirements at the government portal."}


def preparation_handoff(service_id, urls, applicability, readiness_scope):
    if service_id == INCOME_CERTIFICATE:
        instructions = "Open Aaple Sarkar to check the service form. Confirm document requirements with the office for your application district."
        links = [{"url": url, "label": "View income-certificate service on Aaple Sarkar"} for url in urls]
    elif service_id == PM_KISAN:
        instructions = "Use the PM-KISAN portal or a Common Service Centre to check registration and verification. Enter identity and bank information only in the official process."
        links = [{"url": url, "label": "Open the official PM-KISAN portal"} for url in urls]
    elif service_id == CASTE_CERTIFICATE:
        instructions = "Check the full list on Aaple Sarkar and ask the Revenue Department which proofs apply. If your institution asks for caste validity, confirm that separate process with the institution."
        links = [{"url": url, "label": "Open the caste certificate service on Aaple Sarkar"} for url in urls]
    elif service_id in KARNATAKA_DOCUMENT_SOURCES:
        instructions = "Use Nadakacheri or your local Atalji Janasnehi Kendra to confirm the documents and application process for your district."
        links = [{"url": url, "label": "Open the official Nadakacheri portal"} for url in urls]
    elif service_id == PMJAY:
        instructions = "Check family or 70+ senior-citizen beneficiary status directly on the National Health Authority PM-JAY portal."
        links = [{"url": url, "label": "Open official PM-JAY portal" if "pmjay.gov.in" in url else "Check beneficiary status on NHA"} for url in urls]
    elif service_id == PMAYG:
        instructions = "Verify Awaas+ / SECC inclusion and current rural housing guidelines through the official PMAY-G portal or Gram Panchayat."
        links = [{"url": url, "label": "Open the official PMAY-G portal"} for url in urls]
    elif service_id == NSP:
        instructions = "Complete One-Time Registration (OTR) and verify scheme deadlines directly on the National Scholarship Portal."
        links = [{"url": url, "label": "Open National Scholarship Portal"} for url in urls]
    elif service_id == GRUHA_LAKSHMI:
        instructions = "Use Karnataka Seva Sindhu or your nearest Grama One / Bangalore One / Karnataka One centre to confirm eligibility and submit."
        links = [{"url": url, "label": "Open Karnataka Seva Sindhu"} for url in urls]
    else:
        verified_url = (applicability or {}).get("handoff_url")
        if verified_url:
            instructions = "The reviewed 2026–27 notice points to MahaDBT 2.0. Confirm the scheme, checklist and deadline there before applying."
            links = [{"url": verified_url, "label": "Open MahaDBT 2.0 for 2026–27"}]
        else:
            instructions = "Confirm the application route, checklist and deadline for your academic year with MahaDBT or your institution."
            links = [{"url": url, "label": "Open " + ("MahaDBT 2.0" if "mahadbt2." in url else "MahaDBT notices")} for url in urls]
    return {"kind": "official_portal_handoff", "instructions": instructions, "requirements_scope": readiness_scope,
            "links": links}


def validate_changes(service_id, changes):
    specs = {field["id"]: field for field in form_fields(service_id)}
    for key, value in changes.items():
        if key not in specs:
            raise ValueError("Unsupported preparation field: " + key)
        if len(value) > specs[key]["max_length"] or any(ord(char) < 32 and char not in "\n\t" for char in value):
            raise ValueError("Invalid or excessively long preparation field: " + key)
        if specs[key].get("options") and value.strip() and value.strip() not in specs[key]["options"]:
            raise ValueError("Choose a supported preparation option: " + key)
