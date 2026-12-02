from __future__ import annotations

from app.cases.policy import confirmed, digest
from app.core.districts import KARNATAKA_DOCUMENT_SOURCES, district_name


READINESS_VERSION = "preparation-2026-12-01.1"
LEGACY_DOCUMENTS = {
    "identity_proof": "One accepted identity proof", "address_proof": "One accepted address proof",
    "income_tax_statement": "Income-tax statement", "circle_officer_verification": "Circle Officer verification",
    "form_16": "Form 16 (salary recipients)", "salary_pension_bank_certificate": "Bank certificate (salary or pension recipients)",
    "agricultural_records_talathi": "Agricultural records with a Talathi report", "self_declaration": "Self-declaration",
    "age_proof": "One accepted age document", "medical_evidence": "Medical-officer evidence",
    "residence_evidence": "Residence evidence", "income_evidence": "Income evidence", "recent_photo": "Recent photograph",
    "tahsildar_income_certificate": "Tahsildar-issued income certificate", "caste_certificate": "Caste certificate",
    "latest_marksheet": "Latest examination marksheet", "ssc_hsc_marksheet": "SSC/HSC marksheet",
    "gap_evidence": "Gap or self-declaration evidence", "hostel_certificate": "Hostel certification",
    "husband_income_certificate": "Husband's income certificate",
}
PM_KISAN = "central-pm-kisan"
CASTE_CERTIFICATE = "mh-caste-certificate"
PMJAY = "central-pmjay"
PMAYG = "central-pmayg"
NSP = "central-national-scholarship-portal"
GRUHA_LAKSHMI = "ka-gruha-lakshmi"
PM_KISAN_CHECKS = {
    "pm_kisan_land_linked": "Land records linked on PM-KISAN",
    "pm_kisan_bank_linked": "Bank account linked to Aadhaar",
    "pm_kisan_ekyc_complete": "PM-KISAN e-KYC completed",
}
DOCUMENTS = {**LEGACY_DOCUMENTS, **PM_KISAN_CHECKS,
    "passport": "Passport", "government_identity_card": "Government or semi-government identity card",
    "voter_id": "Voter ID card", "electricity_bill": "Electricity bill",
    "school_leaving_certificate": "School leaving certificate", "relative_caste_certificate": "Relative's caste certificate",
    "caste_supporting_affidavit": "Affidavit",
    "salary_slip": "Salary slip", "income_bank_statement": "Bank statement for income evidence",
    "ration_card": "Ration card", "driving_licence": "Driving licence",
    "voter_list_entry": "Voter list entry", "ka_caste_self_declaration": "Self-declaration for the caste certificate",
    "bank_passbook_copy": "Aadhaar-linked bank passbook",
}


def group(key, label, alternatives, basis, condition=None):
    return {"id": key, "label": label, "alternatives": alternatives, "basis": basis, "condition": condition}


SATARA = [
    group("identity", "One identity proof", ["identity_proof"], "satara_documents"),
    group("address", "One address proof", ["address_proof"], "satara_documents"),
    group("income", "One suitable income-proof alternative", ["income_tax_statement", "circle_officer_verification", "form_16", "salary_pension_bank_certificate", "agricultural_records_talathi"], "satara_documents"),
    group("declaration", "Mandatory self-declaration", ["self_declaration"], "satara_documents"),
    group("minor", "One age document for a minor", ["age_proof"], "satara_conditional", "minor"),
    group("medical", "Medical-benefit supporting evidence", ["medical_evidence"], "satara_conditional", "medical_purpose"),
]
MUMBAI = [group(key, DOCUMENTS[key], [key], "mumbai_documents") for key in
          ("identity_proof", "address_proof", "residence_evidence", "income_evidence", "self_declaration", "recent_photo")]
SCHOLARSHIP = [group(key, DOCUMENTS[key], [key], "legacy_scholarship_documents") for key in
               ("tahsildar_income_certificate", "caste_certificate", "latest_marksheet", "ssc_hsc_marksheet")] + [
    group("gap", "Conditional gap evidence", ["gap_evidence"], "legacy_scholarship_documents", "gap_year"),
    group("hostel", "Conditional hostel evidence", ["hostel_certificate"], "legacy_scholarship_documents", "hostel_resident"),
    group("marriage", "Conditional husband's income evidence", ["husband_income_certificate"], "legacy_scholarship_documents", "married_female_applicant"),
]
PM_KISAN_GROUPS = [group(key, label, [key], "pm_kisan_verification") for key, label in PM_KISAN_CHECKS.items()]
CASTE_GROUPS = [
    group("identity", "One suitable identity proof", ["passport", "government_identity_card"], "caste_portal_checklist"),
    group("address", "One suitable address proof", ["voter_id", "electricity_bill"], "caste_portal_checklist"),
    group("supporting", "One suitable supporting document",
          ["school_leaving_certificate", "relative_caste_certificate", "caste_supporting_affidavit"], "caste_portal_checklist"),
]
TUMAKURU_GROUPS = {
    "ka-income-certificate": [
        group("income", "Examples of income evidence", ["salary_slip", "income_bank_statement"], "tumakuru_income_documents"),
        group("age", "Examples of age evidence", ["school_leaving_certificate"], "tumakuru_income_documents"),
        group("address", "Examples of address evidence", ["ration_card", "passport"], "tumakuru_income_documents"),
        group("identity", "Examples of identity evidence", ["voter_id", "driving_licence"], "tumakuru_income_documents"),
    ],
    "ka-caste-certificate": [
        group("identity", "One listed record", ["ration_card", "voter_id", "voter_list_entry"], "tumakuru_caste_documents"),
        group("residence", "Residence evidence", ["residence_evidence"], "tumakuru_caste_documents"),
        group("declaration", "Self-declaration", ["ka_caste_self_declaration"], "tumakuru_caste_documents"),
    ],
}
EXPANDED_SERVICE_GROUPS = {
    PMJAY: [
        group("identity", "Identity or Aadhaar-linked proof for NHA beneficiary check", ["identity_proof", "ration_card"], "pmjay_coverage"),
    ],
    PMAYG: [
        group("identity", "Identity and rural residence proof for Gram Panchayat check", ["identity_proof", "ration_card", "residence_evidence"], "pmayg_scope"),
        group("bank", "Aadhaar-linked bank passbook for housing instalments", ["bank_passbook_copy"], "pmayg_scope"),
    ],
    NSP: [
        group("income", "Family income certificate for scholarship verification", ["tahsildar_income_certificate", "income_evidence"], "nsp_pm_usp"),
        group("academic", "Latest examination marksheet", ["latest_marksheet", "ssc_hsc_marksheet"], "nsp_pm_usp"),
        group("bank", "Student bank account passbook", ["bank_passbook_copy"], "nsp_pm_usp"),
    ],
    GRUHA_LAKSHMI: [
        group("ration", "Ration card listing woman head of household", ["ration_card"], "ka_gruha_lakshmi_scope"),
        group("bank", "Aadhaar-linked bank passbook for DBT", ["bank_passbook_copy"], "ka_gruha_lakshmi_scope"),
    ],
}


def service_groups(service_id):
    if service_id == "mh-mahadbt-scholarship":
        return SCHOLARSHIP
    if service_id == "mh-income-certificate":
        return SATARA + MUMBAI
    if service_id == PM_KISAN:
        return PM_KISAN_GROUPS
    if service_id == CASTE_CERTIFICATE:
        return CASTE_GROUPS
    if service_id in EXPANDED_SERVICE_GROUPS:
        return EXPANDED_SERVICE_GROUPS[service_id]
    return TUMAKURU_GROUPS.get(service_id, [])


def readiness_fingerprint(service_id=None):
    if service_id is None:
        return digest({"version": READINESS_VERSION, "documents": LEGACY_DOCUMENTS, "satara": SATARA, "mumbai": MUMBAI, "scholarship": SCHOLARSHIP})
    groups = service_groups(service_id)
    documents = {key: DOCUMENTS[key] for group in groups for key in group["alternatives"]}
    return digest({"documents": documents, "groups": groups})


def service_policy_fingerprint(service_id, policy):
    rules = policy.eligibility.get(service_id, [])
    scope = policy.assessment_scopes.get(service_id)
    keys = {rule.basis for rule in rules} | {group["basis"] for group in service_groups(service_id)}
    if scope:
        keys.update(scope.academic_year_bases.values())
        if scope.scheme_period_basis:
            keys.add(scope.scheme_period_basis)
    if service_id == "mh-mahadbt-scholarship":
        keys.update(("legacy_scholarship_limits", "scholarship_route"))
    return digest({"rules": [rule.model_dump() for rule in rules], "scope": scope.model_dump(exclude_none=True) if scope else None,
                   "bases": {key: policy.bases[key].model_dump() for key in keys if key in policy.bases}})


def applicable_groups(case):
    if case["service_id"] == CASTE_CERTIFICATE:
        return CASTE_GROUPS, "Selected examples from the Maharashtra portal. Check the full list and ask the Revenue Department which proofs apply to your case."
    if case["service_id"] == PM_KISAN:
        return PM_KISAN_GROUPS, "Published PM-KISAN verification steps for benefit release."
    if case["service_id"] == "mh-mahadbt-scholarship":
        return SCHOLARSHIP, "Legacy scholarship guidance; current-year requirements are unverified."
    if case["service_id"] in EXPANDED_SERVICE_GROUPS:
        scopes = {
            PMJAY: "Beneficiary inclusion must be verified on the official NHA PM-JAY portal.",
            PMAYG: "Awaas+ / SECC beneficiary status and current phase continuation require official verification.",
            NSP: "NSP hosts multiple central and state schemes; confirm scheme-specific documents on scholarships.gov.in.",
            GRUHA_LAKSHMI: "Confirm ration-card head-of-household and DBT bank seeding on Karnataka Seva Sindhu.",
        }
        return EXPANDED_SERVICE_GROUPS[case["service_id"]], scopes[case["service_id"]]
    saved_district = confirmed(case, "district")
    district = district_name(saved_district)
    if case["service_id"] in KARNATAKA_DOCUMENT_SOURCES:
        if district == "Tumakuru":
            return TUMAKURU_GROUPS[case["service_id"]], "Selected examples from the Tumakuru district page. Check the current requirements with your local AJSK office."
        if not district:
            return [], "Confirm your application district. LokSetu has reviewed document examples for Tumakuru."
        return [], f"Confirm the checklist for {district} with your local AJSK office. LokSetu has reviewed document examples for Tumakuru."
    if district == "Satara":
        return SATARA, "Satara district examples; document suitability requires official confirmation."
    if district == "Mumbai City":
        return MUMBAI, "Mumbai City district examples; not a statewide exhaustive checklist."
    if saved_district is None or district is None:
        return [], "Confirm the exact district where you will apply. Mumbai City and Mumbai Suburban have separate district scopes."
    return [], f"LokSetu has not verified a checklist for {district}. Check Aaple Sarkar or the local revenue office for that district."


def assess_readiness(case, policy, current):
    groups, scope = applicable_groups(case)
    requirements, blockers = [], []
    scholarship = case["service_id"] == "mh-mahadbt-scholarship"
    checklist_scope = {PM_KISAN: "verification_step", CASTE_CERTIFICATE: "state_portal_examples"}.get(case["service_id"], "district_example")
    if not groups:
        blockers.append("District-specific document requirements are not established for this case.")
    if scholarship:
        year = confirmed(case, "academic_year")
        if year is None:
            blockers.append("Confirm the academic year.")
        blockers.append("Confirm the complete scholarship checklist for your academic year on the official portal.")
        if policy.resolve("legacy_scholarship_limits", current, case["service_id"]) is None:
            blockers.append("Legacy-checklist limitations also need evidence review.")
    for requirement in groups:
        condition = requirement["condition"]
        applies = True
        if condition == "minor":
            applies = confirmed(case, "minor_applicant")
        elif condition:
            applies = confirmed(case, condition)
        hit = policy.resolve(requirement["basis"], current, case["service_id"])
        available = [key for key in requirement["alternatives"] if case["documents"].get(key, {}).get("available")]
        status = "not_applicable" if applies is False else "needs_evidence_review" if hit is None else "condition_unknown" if applies is None else "reported_available" if available else "missing"
        if not scholarship and status not in ("not_applicable", "reported_available"):
            blockers.append(requirement["label"] + ": " + status.replace("_", " "))
        requirements.append({**requirement, "status": status, "applies": applies,
                             "scope": "legacy_reference" if scholarship else checklist_scope,
                             "available_alternatives": available, "evidence": hit.model_dump() if hit else None,
                             "options": [{"id": key, "label": DOCUMENTS[key]} for key in requirement["alternatives"]]})
    dependencies = []
    if scholarship:
        hit = policy.resolve("legacy_scholarship_documents", current, case["service_id"])
        dependencies.append({"service_id": "mh-income-certificate", "document_type": "tahsildar_income_certificate",
            "status": "reported_available" if case["documents"].get("tahsildar_income_certificate", {}).get("available") else "preparation_option",
            "evidence": hit.model_dump() if hit else None, "current_applicability": "unverified",
            "explanation": "The legacy scholarship page lists a Tahsildar-issued income certificate. You can prepare a separate income-certificate case; its acceptance for the current year must be confirmed. Linking a case does not establish document possession or approval."})
    return {"version": READINESS_VERSION, "requirements_sha256": readiness_fingerprint(), "scope": scope,
            "status": "blocked" if blockers else "listed_items_reported", "requirements": requirements,
            "blockers": blockers, "dependencies": dependencies, "ready_for_submission": False,
            "limitation": "Self-reported availability only; no document files, authenticity, issuer, contents or current complete government form have been verified."}
