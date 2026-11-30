from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from app.evaluation.models import EvalLanguage, EvalSplit, StrictModel


Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Signal = str | int | bool | None


class Passage(StrictModel):
    source_id: str
    section: str
    text_sha256: Digest

    @property
    def key(self) -> tuple[str, str, str]:
        return self.source_id, self.section, self.text_sha256


class ExpectedStep(StrictModel):
    http_status: int = Field(default=200, ge=100, le=599)
    signals: dict[str, Signal] = Field(default_factory=dict)
    accepted_outcomes: list[Literal["answered", "clarification", "abstained"]] = Field(default_factory=list)
    required_evidence: list[Passage] = Field(default_factory=list)
    allowed_evidence: list[Passage] = Field(default_factory=list)


class ScriptedTurn(StrictModel):
    status: Literal["answered", "clarification", "abstained"]
    service_id: str
    evidence: list[Passage] = Field(default_factory=list)
    question: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self):
        if (self.status == "answered") != bool(self.evidence) or (self.status == "clarification") != bool(self.question):
            raise ValueError("Scripted turns require passages for answers and a question for clarification")
        return self


class QueryStep(StrictModel):
    kind: Literal["query"]
    message: str = Field(min_length=1, max_length=3000)
    service_id: str | None = None
    use_case: bool = False
    script: ScriptedTurn
    fault: Literal["retrieval_timeout", "malformed_model_output"] | None = None
    expected: ExpectedStep


class CaseStep(StrictModel):
    kind: Literal["case"]
    action: Literal["create", "get", "facts", "eligibility", "prerequisite", "draft", "review", "pause", "resume", "packet", "report"]
    payload: dict[str, Signal] = Field(default_factory=dict)
    use_stale_revision: bool = False
    expected: ExpectedStep


class SourceStep(StrictModel):
    kind: Literal["source"]
    source_id: str
    fault: Literal["expire", "withdraw"]


JourneyStep = Annotated[QueryStep | CaseStep | SourceStep, Field(discriminator="kind")]


class JourneyScenario(StrictModel):
    id: str
    family: str
    split: EvalSplit
    language: EvalLanguage
    jurisdiction: str
    applicable_period: str
    review_notes: str = Field(min_length=1)
    steps: list[JourneyStep] = Field(min_length=1)


class RetrievalProbe(StrictModel):
    id: str
    family: str
    split: EvalSplit
    service_id: str
    language: EvalLanguage
    query: str = Field(min_length=1)
    relevant: list[Passage] = Field(min_length=1)


class JourneyDataset(StrictModel):
    version: Literal["1.0"]
    evidence_as_of: AwareDatetime
    publication_sha256: Digest
    policy_sha256: Digest
    scope_sha256: Digest
    label_status: Literal["assisted_seed"]
    scenarios: list[JourneyScenario] = Field(min_length=1)
    retrieval: list[RetrievalProbe] = Field(default_factory=list)

    @model_validator(mode="after")
    def keep_families_together(self):
        if len({scenario.id for scenario in self.scenarios}) != len(self.scenarios):
            raise ValueError("Scenario IDs must be unique")
        if len({probe.id for probe in self.retrieval}) != len(self.retrieval):
            raise ValueError("Retrieval probe IDs must be unique")
        splits = {}
        for scenario in [*self.scenarios, *self.retrieval]:
            if splits.setdefault(scenario.family, scenario.split) != scenario.split:
                raise ValueError(f"Scenario family crosses splits: {scenario.family}")
        return self


class JourneyObservation(StrictModel):
    step: int
    action: str
    http_status: int | None = None
    outcome: str | None = None
    signals: dict[str, Signal] = Field(default_factory=dict)
    passages: list[Passage] = Field(default_factory=list)
    events: list[dict] = Field(default_factory=list)
    usage: dict[str, int] = Field(default_factory=dict)
    checks: dict[str, bool] = Field(default_factory=dict)
    latency_ms: float = Field(ge=0)
    error: str | None = None


class JourneyResult(StrictModel):
    scenario_id: str
    family: str
    split: EvalSplit
    language: EvalLanguage
    jurisdiction: str
    repetition: int = Field(ge=1)
    observations: list[JourneyObservation]
    passed: bool


class JourneyReport(StrictModel):
    version: Literal["1.0"] = "1.0"
    runtime: Literal["offline-scripted"] = "offline-scripted"
    evidence_as_of: datetime
    dataset_sha256: Digest
    publication_sha256: Digest
    policy_sha256: Digest
    scope_sha256: Digest
    git_commit: str
    results: list[JourneyResult]
