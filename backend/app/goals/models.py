from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.cases.models import RevisionRequest, StrictModel
from app.core.locales import Locale


class GoalRequest(StrictModel):
    description: str = Field(min_length=1, max_length=400)
    search_official: bool = False
    locale: Locale = "en"


TaskKind = Literal["open_case", "review_packet", "handoff", "verify", "clarify_information", "research_requirement",
                   "check_requirements", "confirm_documents", "check_eligibility", "prepare_application", "verify_prerequisite"]


class TaskProposal(StrictModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    candidate: str = Field(max_length=100)
    kind: TaskKind
    depends_on: list[str] = Field(max_length=8)


class GoalPlan(StrictModel):
    tasks: list[TaskProposal] = Field(min_length=1, max_length=48)


class GoalAction(RevisionRequest):
    action: Literal["pause", "resume", "cancel"]


class GoalResearch(RevisionRequest):
    question: str = Field(min_length=1, max_length=400)
    locale: Locale = "en"
