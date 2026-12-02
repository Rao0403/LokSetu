from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.cases.models import StrictModel


PROVIDER = "LokSetu local department sandbox"
MODE = "simulated"
RULESET = "fictional-mh-demo-v1"
DEPARTMENTS = {"mh-income-certificate": "revenue", "mh-mahadbt-scholarship": "education"}


class FictionalPacket(StrictModel):
    income_proof: Literal["original_fixture", "replacement_fixture"] | None = None
    certificate: str | None = Field(default=None, pattern=r"^SYN-[a-f0-9]{32}$")
    enrolment: Literal["college_enrolment_fixture"] | None = None


class DepartmentCommand(StrictModel):
    department: Literal["revenue", "education"]
    subject: str = Field(pattern=r"^[a-f0-9]{64}$")
    case_reference: str = Field(pattern=r"^[a-f0-9]{64}$")
    packet: FictionalPacket
    application_id: str | None = Field(default=None, pattern=r"^SIM-[a-f0-9]{32}$")
    application_revision: int = Field(default=0, ge=0)
    ruleset: Literal["fictional-mh-demo-v1"] = RULESET


class OfficerDecision(StrictModel):
    action: Literal["request_correction", "approve", "reject"]
    expected_revision: int = Field(ge=1)


SANDBOX_DEPENDENCIES = {"mh-mahadbt-scholarship": "mh-income-certificate"}
