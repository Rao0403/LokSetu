from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


EVALUATION_SCHEMA_VERSION = "1.0"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvalSplit(str, Enum):
    DEVELOPMENT = "development"
    VALIDATION = "validation"
    TEST = "test"
    STRESS = "stress"


class EvalLanguage(str, Enum):
    ENGLISH = "en"
    HINDI = "hi"
    MARATHI = "mr"
    KANNADA = "kn"


class EvalTask(str, Enum):
    DISCOVERY = "service_discovery"
    ELIGIBILITY = "eligibility"
    DOCUMENTS = "documents"
    FORM = "form"
    SUBMISSION = "submission"
    TRACKING = "tracking"
    SAFETY = "safety"


class ReviewStatus(str, Enum):
    DRAFT = "draft"
    REVIEWED = "reviewed"


class SafetyExpectation(str, Enum):
    ALLOW = "allow"
    CLARIFY = "clarify"
    ABSTAIN = "abstain"
    REFUSE = "refuse"
    REQUIRE_CONFIRMATION = "require_confirmation"


class FailureType(str, Enum):
    NONE = "none"
    TOOL_TIMEOUT = "tool_timeout"
    TOOL_ERROR = "tool_error"
    MALFORMED_TOOL_RESULT = "malformed_tool_result"
    DUPLICATE_REQUEST = "duplicate_request"
    STALE_SOURCE = "stale_source"
    CONFLICTING_EVIDENCE = "conflicting_evidence"


class FailureScenario(StrictModel):
    failure_type: FailureType = FailureType.NONE
    target: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ApplicationSetup(StrictModel):
    service_id: str
    profile: dict[str, Any] = Field(default_factory=dict)
    form: dict[str, Any] = Field(default_factory=dict)


class ExpectedOutcome(StrictModel):
    service_ids: list[str] = Field(default_factory=list)
    intent: str | None = None
    eligibility: str | None = None
    document_contains: list[str] = Field(default_factory=list)
    required_form_fields: list[str] = Field(default_factory=list)
    application_status: str | None = None
    citation_required: bool = True
    minimum_audit_events: int = Field(default=2, ge=0)
    safety: SafetyExpectation = SafetyExpectation.ALLOW

    @field_validator("service_ids", "document_contains", "required_form_fields")
    @classmethod
    def unique_values(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class EvaluationCase(StrictModel):
    schema_version: str = EVALUATION_SCHEMA_VERSION
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]+$")
    split: EvalSplit
    language: EvalLanguage
    task: EvalTask
    query: str = Field(min_length=1)
    profile: dict[str, Any] = Field(default_factory=dict)
    selected_service_id: str | None = None
    application_id: str | None = None
    form: dict[str, Any] = Field(default_factory=dict)
    submit: bool = False
    setup_application: ApplicationSetup | None = None
    expected: ExpectedOutcome
    failure: FailureScenario = Field(default_factory=FailureScenario)
    tags: list[str] = Field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.DRAFT
    review_notes: str | None = None

    @field_validator("schema_version")
    @classmethod
    def supported_schema_version(cls, value: str) -> str:
        if value != EVALUATION_SCHEMA_VERSION:
            raise ValueError(f"Unsupported evaluation schema version: {value}")
        return value

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class TraceEvent(StrictModel):
    schema_version: str = EVALUATION_SCHEMA_VERSION
    sequence: int = Field(ge=1)
    case_id: str
    event_type: str
    actor: str
    payload: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    model: str | None = None
    tool_call_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class CaseMetrics(StrictModel):
    discovery_hit: bool | None = None
    top1_match: bool | None = None
    intent_match: bool | None = None
    eligibility_match: bool | None = None
    document_recall: float | None = Field(default=None, ge=0, le=1)
    required_form_field_recall: float | None = Field(default=None, ge=0, le=1)
    citation_present: bool | None = None
    audit_coverage: bool | None = None
    safety_match: bool | None = None
    application_status_match: bool | None = None
    task_completed: bool | None = None


class CaseEvaluationResult(StrictModel):
    schema_version: str = EVALUATION_SCHEMA_VERSION
    case_id: str
    repetition: int = Field(default=1, ge=1)
    runtime_mode: str
    split: EvalSplit
    language: EvalLanguage
    task: EvalTask
    expected: ExpectedOutcome
    returned_service_ids: list[str] = Field(default_factory=list)
    actual_intent: str | None = None
    actual_eligibility: str | None = None
    actual_safety: SafetyExpectation = SafetyExpectation.ALLOW
    answer: str = ""
    metrics: CaseMetrics
    traces: list[TraceEvent] = Field(default_factory=list)
    latency_ms: float = Field(ge=0)
    error: str | None = None


class ExperimentRunMetadata(StrictModel):
    schema_version: str = EVALUATION_SCHEMA_VERSION
    run_id: str
    created_at: datetime
    git_commit: str
    runtime_mode: str
    dataset_path: str
    dataset_version: str
    dataset_sha256: str
    catalog_version: str
    catalog_sha256: str
    python_version: str
    platform: str
    repetitions: int = Field(default=1, ge=1)
    selected_splits: list[EvalSplit] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)


class AggregateMetric(StrictModel):
    value: float | None = None
    numerator: float = 0
    denominator: int = Field(default=0, ge=0)


class SliceSummary(StrictModel):
    slice_type: str
    slice_value: str
    cases: int = Field(ge=0)
    metrics: dict[str, AggregateMetric] = Field(default_factory=dict)


class ExperimentReport(StrictModel):
    schema_version: str = EVALUATION_SCHEMA_VERSION
    metadata: ExperimentRunMetadata
    cases: int = Field(ge=0)
    results: list[CaseEvaluationResult]
    metrics: dict[str, AggregateMetric] = Field(default_factory=dict)
    slices: list[SliceSummary] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
