from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator, model_validator
from app.cases.tracking import ApplicationStatus, validate_observed_at


FACT_FIELDS = {
    "resident_state": {"label": "State of residence", "type": "text"},
    "district": {"label": "District", "type": "text"},
    "category": {"label": "Category (SC / Navbouddha / other)", "type": "text"},
    "studying_above_class_10": {"label": "Studying above Class 10", "type": "boolean"},
    "parent_guardian_annual_income": {"label": "Parent or guardian annual income (INR)", "type": "number"},
    "academic_year": {"label": "Academic year (for example 2026-27)", "type": "text"},
    "applicant_age": {"label": "Applicant age", "type": "number"},
    "minor_applicant": {"label": "Applicant is a minor for this service", "type": "boolean"},
    "medical_purpose": {"label": "Certificate needed for a medical benefit", "type": "boolean"},
    "gap_year": {"label": "Gap in education", "type": "boolean"},
    "hostel_resident": {"label": "Hostel resident", "type": "boolean"},
    "married_female_applicant": {"label": "Married female applicant", "type": "boolean"},
    "family_holds_cultivable_land": {"label": "Farmer family holds cultivable land", "type": "boolean"},
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateCase(StrictModel):
    service_id: str = Field(max_length=100)
    goal: str = Field(min_length=1, max_length=400)


class RevisionRequest(StrictModel):
    expected_revision: int = Field(ge=1)


FactValue = StrictStr | StrictInt | StrictFloat | StrictBool


class FactUpdate(RevisionRequest):
    field: str = Field(max_length=100)
    value: FactValue | None
    confirmed: bool

    @model_validator(mode="after")
    def valid_fact(self):
        spec = FACT_FIELDS.get(self.field)
        if spec is None:
            raise ValueError("Unsupported case fact")
        if self.value is None:
            return self
        kind = spec["type"]
        if kind == "boolean" and type(self.value) is not bool:
            raise ValueError("Choose yes, no or unknown")
        if kind == "number":
            if type(self.value) not in (int, float) or not 0 <= self.value <= 1_000_000_000:
                raise ValueError("Enter a nonnegative finite number")
            if self.field == "applicant_age" and (self.value > 120 or int(self.value) != self.value):
                raise ValueError("Enter an age in whole years from 0 to 120")
        if kind == "text":
            if not isinstance(self.value, str) or not self.value.strip() or len(self.value) > 100:
                raise ValueError("Enter text of at most 100 characters")
            self.value = self.value.strip()
            if self.field == "academic_year":
                match = re.fullmatch(r"(20\d{2})-(\d{2})", self.value)
                if not match or (int(match[1]) + 1) % 100 != int(match[2]):
                    raise ValueError("Use consecutive academic years such as 2026-27")
        return self


class FactProposalRequest(RevisionRequest):
    field: str = Field(max_length=100)
    reply: str = Field(min_length=1, max_length=400)
    use_model: StrictBool = False


class FactDecision(RevisionRequest):
    proposal_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    decision: Literal["confirm", "correct", "dismiss"]
    value: FactValue | None = None

    @model_validator(mode="after")
    def matching_decision(self):
        if (self.decision == "correct") != (self.value is not None):
            raise ValueError("Provide a corrected value only when correcting the proposal")
        return self


class DocumentUpdate(RevisionRequest):
    document_type: str = Field(max_length=100)
    available: bool
    note: str = Field(default="", max_length=300)


class DraftUpdate(RevisionRequest):
    fields: dict[str, str] = Field(max_length=12)


class ReviewDraft(RevisionRequest):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation is required")
        return value


class ReuseFact(ReviewDraft):
    suggestion_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class ReviewPreparation(ReviewDraft):
    expected_input_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ReviewPolicy(ReviewDraft):
    expected_observed_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ReportStatus(RevisionRequest):
    reference: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9/_ -]+$")
    status: ApplicationStatus
    note: str = Field(default="", max_length=600)
    observed_at: str = Field(max_length=40)

    _time = field_validator("observed_at")(validate_observed_at)


class TrackingConsentRequest(ReviewDraft):
    reference: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9/_ -]+$")


class TrackingAuthorizationRequest(TrackingConsentRequest):
    consent_id: str = Field(pattern=r"^consent-[a-f0-9]{32}$")


class RefreshTracking(ReviewDraft):
    mode: Literal["simulated", "approved_api"]
    reference: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9/_ -]+$")
    authorization_id: str | None = Field(default=None, pattern=r"^authz-[a-f0-9]{32}$")


class SimulatedTrackingAction(RefreshTracking):
    mode: Literal["simulated"]
    authorization_id: None = None


class ApprovedTrackingAction(RefreshTracking):
    mode: Literal["approved_api"]
