from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.core.locales import Locale


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QueryRequest(StrictModel):
    message: str = Field(min_length=1, max_length=3000)
    session_id: str | None = Field(default=None, pattern=r"^query-[a-f0-9]{32}$")
    selected_service_id: str | None = Field(default=None, max_length=100)
    case_id: str | None = Field(default=None, pattern=r"^case-[a-f0-9]{32}$")
    mode: Literal["reviewed", "auto", "official"] = "reviewed"
    official_context: str | None = Field(default=None, min_length=1, max_length=3000)
    locale: Locale = "en"


class DiscoveryRequest(StrictModel):
    goal: str = Field(min_length=1, max_length=400)
    locale: Locale = "en"


class GroundedClaim(StrictModel):
    text: str = Field(min_length=1, max_length=1000)
    evidence_id: str = Field(min_length=1, max_length=250)
    supporting_quote: str = Field(min_length=15, max_length=1500)


class AgentAnswer(StrictModel):
    status: Literal["answered", "clarification", "abstained"]
    service_id: str | None
    claims: list[GroundedClaim] = Field(max_length=8)
    question: str | None = Field(max_length=600)

    @model_validator(mode="after")
    def coherent_answer(self) -> "AgentAnswer":
        if self.status == "answered" and (not self.claims or self.question):
            raise ValueError("An answer requires supported claims and no clarification question")
        if self.status == "clarification" and (not self.question or self.claims):
            raise ValueError("A clarification requires a question and no factual claims")
        if self.status == "abstained" and (self.claims or self.question):
            raise ValueError("Abstention must not contain unsupported claims or questions")
        return self
