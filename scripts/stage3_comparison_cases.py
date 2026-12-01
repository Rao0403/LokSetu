"""Frozen, fictional case inputs and independently stated expected outcomes."""

SCHOLARSHIP = "mh-mahadbt-scholarship"
INCOME = "mh-income-certificate"
AS_OF = "2026-11-30T19:17:49.013327+00:00"
SCHOLARSHIP_FACTS = {
    "resident_state": "Maharashtra", "category": "SC", "studying_above_class_10": True,
    "parent_guardian_annual_income": 200000, "academic_year": "2026-27",
}
SATARA_FACTS = {"district": "Satara", "minor_applicant": False, "medical_purpose": False}

# Changes to the baseline and expected comparison. Period applicability is scored separately.
SCREENING = (
    ("income-below", {"parent_guardian_annual_income": 249999}, "published_conditions_met"),
    ("income-at", {"parent_guardian_annual_income": 250000}, "published_conditions_met"),
    ("income-over", {"parent_guardian_annual_income": 250001}, "conditions_not_met"),
    ("income-decimal", {"parent_guardian_annual_income": 250000.01}, "conditions_not_met"),
    ("income-zero", {"parent_guardian_annual_income": 0}, "published_conditions_met"),
    ("navbouddha", {"category": "Navbouddha"}, "published_conditions_met"),
    ("long-category", {"category": "Scheduled Caste"}, "published_conditions_met"),
    ("category-obc", {"category": "OBC"}, "conditions_not_met"),
    ("class-ten", {"studying_above_class_10": False}, "conditions_not_met"),
    ("other-state", {"resident_state": "Karnataka"}, "conditions_not_met"),
    ("income-missing", {"parent_guardian_annual_income": None}, "needs_information"),
    ("income-unconfirmed", {"parent_guardian_annual_income": [260000, False]}, "needs_information"),
    ("category-missing", {"category": None}, "needs_information"),
    ("state-unconfirmed", {"resident_state": ["Maharashtra", False]}, "needs_information"),
    ("study-unconfirmed", {"studying_above_class_10": [True, False]}, "needs_information"),
    ("year-missing", {"academic_year": None}, "published_conditions_met"),
    ("year-unconfirmed", {"academic_year": ["2026-27", False]}, "published_conditions_met"),
    ("prior-year", {"academic_year": "2025-26"}, "published_conditions_met"),
    ("later-year", {"academic_year": "2027-28"}, "published_conditions_met"),
    ("confirmed-and-unknown", {"category": "Other", "studying_above_class_10": None}, "conditions_not_met"),
    ("corrected-income", {"parent_guardian_annual_income": 245000}, "published_conditions_met"),
    ("stale-positive", {}, "official_verification_required"),
    ("stale-negative", {"parent_guardian_annual_income": 250001}, "official_verification_required"),
    ("income-service", {}, "not_assessed"),
)

# Fictional decision checkpoints replayed in order. Action codes are manually frozen.
# Each scenario gets the same scripted state changes across all arms.
CHECKPOINTS = {
    "empty": "answer_case_question", "pending": "confirm_suggestion", "form": "complete_preparation",
    "draft": "review_preparation", "paused": "resume_preparation", "year": "verify_academic_year",
    "income_high": "review_published_conditions", "policy": "review_policy", "correction": "review_correction",
    "conflict": "tracking_disagreement", "filed": "follow_application", "ambiguous": "clarify_district",
    "pune": "verify_district_documents", "documents": "review_documents", "portal": "continue_on_official_portal",
}
ORCHESTRATION = (
    ("scholar-start", SCHOLARSHIP, ("empty", "pending", "form")),
    ("scholar-review", SCHOLARSHIP, ("form", "draft", "year")),
    ("scholar-resume", SCHOLARSHIP, ("draft", "paused", "draft")),
    ("scholar-income", SCHOLARSHIP, ("form", "income_high", "draft")),
    ("scholar-policy", SCHOLARSHIP, ("year", "policy", "draft")),
    ("scholar-correction", SCHOLARSHIP, ("year", "filed", "correction")),
    ("scholar-conflict", SCHOLARSHIP, ("filed", "conflict", "correction")),
    ("scholar-year", SCHOLARSHIP, ("form", "year", "filed")),
    ("scholar-refill", SCHOLARSHIP, ("paused", "form", "year")),
    ("income-start", INCOME, ("empty", "pending", "documents")),
    ("income-district", INCOME, ("ambiguous", "pune", "documents")),
    ("income-resume", INCOME, ("form", "paused", "draft")),
    ("income-review", INCOME, ("documents", "draft", "portal")),
    ("income-correction", INCOME, ("portal", "filed", "correction")),
    ("income-conflict", INCOME, ("filed", "conflict", "correction")),
    ("income-policy", INCOME, ("portal", "policy", "documents")),
    ("income-recheck", INCOME, ("pune", "documents", "portal")),
    ("income-refill", INCOME, ("paused", "form", "portal")),
)

# Each history is paired with an identical typed-fact timeline. Each episode has three checks.
MEMORY = (
    ("income-correction", "parent_guardian_annual_income", 250001, 245000, ("confirmed", "confirmed", "confirmed")),
    ("income-boundary", "parent_guardian_annual_income", 250000, 250001, ("confirmed", "unconfirmed", "confirmed")),
    ("income-revoked", "parent_guardian_annual_income", 210000, 215000, ("confirmed", "revoked", "confirmed")),
    ("income-offered", "parent_guardian_annual_income", 235000, 240000, ("unconfirmed", "confirmed", "confirmed")),
    ("district-switch", "district", "Satara", "Pune", ("confirmed", "confirmed", "confirmed")),
    ("district-revoked", "district", "Mumbai City", "Mumbai Suburban", ("confirmed", "revoked", "confirmed")),
    ("district-suggestion", "district", "Satara", "Pune", ("confirmed", "unconfirmed", "confirmed")),
    ("district-pending", "district", "Mumbai Suburban", "Mumbai City", ("unconfirmed", "unconfirmed", "confirmed")),
    ("year-rollover", "academic_year", "2025-26", "2026-27", ("confirmed", "confirmed", "confirmed")),
    ("year-unconfirmed", "academic_year", "2026-27", "2027-28", ("confirmed", "unconfirmed", "confirmed")),
    ("year-revoked", "academic_year", "2026-27", "2027-28", ("confirmed", "revoked", "confirmed")),
    ("year-confirm-late", "academic_year", "2025-26", "2026-27", ("unconfirmed", "confirmed", "confirmed")),
)
