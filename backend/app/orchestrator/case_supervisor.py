from __future__ import annotations

from sqlite3 import OperationalError
from time import monotonic
from typing import Literal

from pydantic import Field

from app.cases.models import StrictModel
from app.cases.service import CaseService
from app.cases.tools import case_tools
from app.core.tool_executor import ToolRejected


Destination = Literal["guided-facts", "case-facts", "assessment", "documents", "preparation", "policy", "tracking"]
PlanStatus = Literal["action_needed", "official_verification_required", "official_handoff", "try_again"]


class PlanStep(StrictModel):
    code: str
    title: str
    detail: str
    destination: Destination | None
    status: PlanStatus = "action_needed"


class PlanEvent(StrictModel):
    phase: Literal["case_progress", "next_step"]
    outcome: Literal["completed", "unavailable", "deadline_reached"]
    tool: Literal["inspect_case_progress"] | None = None
    elapsed_ms: float = Field(ge=0)


class CasePlan(StrictModel):
    revision: int | None
    step: PlanStep
    trace: list[PlanEvent] = Field(max_length=2)


def select_step(progress: dict) -> PlanStep:
    facts, eligibility = progress["facts"], progress["eligibility"]
    documents, preparation, tracking = progress["documents"], progress["preparation"], progress["tracking"]
    observed = {tracking[lane] for lane in ("user_reported", "approved_api")} - {None, "unknown"}
    if len(observed) > 1:
        return PlanStep(code="tracking_disagreement", title="Check the latest official status", destination="tracking",
                        detail="Your report and the provider observation show different statuses. Compare their dates and confirm the current status on the official portal.",
                        status="official_verification_required")
    if observed == {"correction_required"}:
        return PlanStep(code="review_correction", title="Review the correction request", destination="tracking",
                        detail="Read the official notice, then update the affected preparation fields before making the correction on the portal.")
    if observed:
        return PlanStep(code="follow_application", title="Follow up on your application", destination="tracking",
                        detail="Open your recorded status and check the official portal for any update before starting another application.",
                        status="official_handoff")
    if progress["policy_impact"] == "needs_review":
        return PlanStep(code="review_policy", title="Review changes affecting this case", destination="policy",
                        detail="Check what changed in the reviewed evidence or preparation rules before relying on saved guidance.")
    if facts["pending_confirmation"]:
        return PlanStep(code="confirm_suggestion", title="Review the suggested answer", destination="guided-facts",
                        detail="Confirm or correct the suggestion so it can be used in the case.")
    if facts["next_field"]:
        return PlanStep(code="answer_case_question", title="Answer the next case question", destination="guided-facts",
                        detail="Provide the requested detail, then review the suggested value.")
    if documents["district_unclear"]:
        return PlanStep(code="clarify_district", title="Confirm your exact application district", destination="case-facts",
                        detail="Enter the district where you will apply so LokSetu can check which guidance applies.")
    if eligibility["comparison_status"] == "official_verification_required":
        return PlanStep(code="verify_published_conditions", title="Verify the scholarship conditions", destination="assessment",
                        detail="Some reviewed evidence is unavailable. Confirm the affected conditions with the official portal or your institution.",
                        status="official_verification_required")
    if eligibility["comparison_status"] == "conditions_not_met":
        return PlanStep(code="review_published_conditions", title="Review the published conditions", destination="assessment",
                        detail="One or more confirmed answers differ from the published summary. Check your answers and confirm the applicable rules with the department.")
    district_items = [item for item in documents["requirements"] if item["scope"] == "district_example"]
    district_statuses = {item["status"] for item in district_items}
    if progress["service_id"] == "mh-income-certificate" and (not district_items or "needs_evidence_review" in district_statuses):
        return PlanStep(code="verify_district_documents", title="Check your district’s document requirements", destination="preparation",
                        detail="Use the Aaple Sarkar link or the local revenue office to check the applicable checklist.",
                        status="official_verification_required")
    if district_statuses & {"missing", "condition_unknown"}:
        return PlanStep(code="review_documents", title="Review the district document checklist", destination="documents",
                        detail="Check the listed alternatives and record the documents you already have.")
    if preparation["status"] == "paused":
        return PlanStep(code="resume_preparation", title="Resume your preparation sheet", destination="preparation",
                        detail="Resume the saved sheet to make changes and review it again.")
    if preparation["missing_fields"]:
        return PlanStep(code="complete_preparation", title="Fill in your preparation sheet", destination="preparation",
                        detail="Enter the missing fields or save your progress to finish later.")
    if not preparation["review_valid"]:
        return PlanStep(code="review_preparation", title="Review your preparation sheet", destination="preparation",
                        detail="Check the saved values and unresolved requirements before confirming the review.")
    if eligibility["applicability"] == "official_verification_required":
        return PlanStep(code="verify_academic_year", title="Verify the requirements for your academic year", destination="preparation",
                        detail="Use the official portal links to check the current rules, checklist and deadline before applying.",
                        status="official_verification_required")
    return PlanStep(code="continue_on_official_portal", title="Continue on the official portal", destination="preparation",
                    detail="Use your reviewed sheet as a reference and confirm the official requirements before applying.",
                    status="official_handoff")


def plan_case(service: CaseService, case_id: str, token: str, *, timeout: float = 2) -> CasePlan:
    started = monotonic()
    deadline = started + timeout
    tools = case_tools(service, case_id, token, deadline=deadline, max_calls=1)
    trace: list[PlanEvent] = []

    def record(phase, outcome, tool=None):
        trace.append(PlanEvent(phase=phase, outcome=outcome, tool=tool, elapsed_ms=round((monotonic() - started) * 1000, 2)))

    def retry():
        return CasePlan(revision=None, trace=trace, step=PlanStep(
            code="retry_plan", title="Try getting the next step again", destination=None, status="try_again",
            detail="LokSetu couldn’t check the latest case progress. You can still use the existing case sections."))

    try:
        progress = tools.execute("inspect_case_progress", {})
    except (ToolRejected, OperationalError) as exc:
        outcome = "deadline_reached" if isinstance(exc, ToolRejected) and exc.code == "budget_exhausted" else "unavailable"
        record("case_progress", outcome, "inspect_case_progress")
        return retry()
    record("case_progress", "completed", "inspect_case_progress")
    step = select_step(progress)
    if monotonic() >= deadline:
        record("next_step", "deadline_reached")
        return retry()
    record("next_step", "completed")
    return CasePlan(revision=progress["revision"], step=step, trace=trace)
