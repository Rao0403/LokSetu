from typing import Literal

from app.cases.models import FACT_FIELDS, StrictModel
from app.cases.preparation import form_fields
from app.core.tool_executor import Tool


Specialist = Literal["facts", "eligibility", "documents", "preparation", "policy", "tracking"]
SPECIALISTS = {
    "guided-facts": "facts", "case-facts": "facts", "assessment": "eligibility",
    "documents": "documents", "preparation": "preparation", "policy": "policy", "tracking": "tracking",
}
DOCUMENT_ACTIONS = {"review_documents", "verify_district_documents", "verify_academic_year"}


class CaseTask(StrictModel):
    action: str


class SpecialistResult(StrictModel):
    detail: str
    evidence_ids: list[str]


def specialist_tools(progress: dict, steps: dict) -> dict[str, Tool]:
    def handler(specialist):
        def run(task, _timeout):
            step = steps.get(task.action)
            if step is None or specialist_for(step) != specialist:
                return {"error": "unavailable_action"}
            detail = step.detail
            evidence = []
            if specialist == "facts":
                facts = progress["facts"]
                field = facts["pending_confirmation"] or facts["next_field"]
                if field in FACT_FIELDS:
                    detail = f'{detail} Field to review — {FACT_FIELDS[field]["label"]}.'
            elif specialist == "eligibility":
                evidence = [item["evidence_id"] for item in progress["eligibility"]["checks"]
                            if item["evidence_id"] and item["status"] == "not_satisfied"]
            elif specialist == "documents" and step.code == "review_documents":
                evidence = [item["evidence_id"] for item in progress["documents"]["requirements"]
                            if item["scope"] == "district_example" and item["status"] in {"missing", "condition_unknown"}
                            and item["evidence_id"]]
            elif specialist == "preparation" and step.code == "complete_preparation":
                missing = set(progress["preparation"]["missing_fields"])
                labels = [field["label"] for field in form_fields(progress["service_id"]) if field["id"] in missing]
                detail = "Complete or save these fields for later — " + ", ".join(labels) + "."
            return SpecialistResult(detail=detail, evidence_ids=list(dict.fromkeys(evidence))).model_dump()
        return run

    return {name: Tool(CaseTask, handler(name)) for name in {specialist_for(step) for step in steps.values()}}


def specialist_for(step) -> Specialist:
    if step.code in DOCUMENT_ACTIONS:
        return "documents"
    return SPECIALISTS[step.destination]
