from __future__ import annotations

from app.cases.models import (
    ApprovedTrackingAction, DocumentUpdate, DraftUpdate, FactDecision, FactProposalRequest, FactUpdate,
    ReportStatus, ReuseFact, ReviewPolicy, ReviewPreparation, RevisionRequest, SimulatedTrackingAction, StrictModel,
)
from app.cases.policy import confirmed
from app.cases.service import CaseService
from app.cases.store import CaseAccess
from app.core.districts import district_name
from app.core.tool_executor import Tool, ToolExecutor


def case_tools(service: CaseService, case_id: str, token: CaseAccess, *, deadline: float, max_calls: int,
               citizen_action: str | None = None) -> ToolExecutor:
    """Bind a case and its access key in trusted code, outside all tool arguments."""
    tools = {
        "inspect_case_progress": Tool(StrictModel, lambda _, _timeout: case_progress(service.get(case_id, token))),
    }
    if citizen_action is None:
        return ToolExecutor(tools, deadline=deadline, max_calls=max_calls)

    actions = {
        "read_case": Tool(StrictModel, lambda _, _timeout: service.get(case_id, token), "sensitive_read"),
        "read_preparation_packet": Tool(StrictModel, lambda _, _timeout: service.preparation_packet(case_id, token), "sensitive_read"),
        "update_fact": Tool(FactUpdate, lambda args, _: service.update_fact(case_id, token, args), "case_write"),
        "propose_fact": Tool(FactProposalRequest, lambda args, _: service.propose_fact(case_id, token, args), "case_write"),
        "decide_fact": Tool(FactDecision, lambda args, _: service.decide_fact(case_id, token, args), "case_write"),
        "reuse_fact": Tool(ReuseFact, lambda args, _: service.reuse_fact(case_id, token, args), "case_write"),
        "save_assessment": Tool(RevisionRequest, lambda args, _: service.save_assessment(case_id, token, args.expected_revision), "case_write"),
        "report_document": Tool(DocumentUpdate, lambda args, _: service.update_document(case_id, token, args), "case_write"),
        "link_income_certificate": Tool(RevisionRequest, lambda args, _: service.create_prerequisite(case_id, token, args.expected_revision), "case_write"),
        "save_preparation": Tool(DraftUpdate, lambda args, _: service.save_draft(case_id, token, args), "case_write"),
        "review_preparation": Tool(ReviewPreparation, lambda args, _: service.review_draft(
            case_id, token, args.expected_revision, args.expected_input_sha256), "case_write"),
        "pause_preparation": Tool(RevisionRequest, lambda args, _: service.pause_draft(case_id, token, args.expected_revision), "case_write"),
        "resume_preparation": Tool(RevisionRequest, lambda args, _: service.pause_draft(case_id, token, args.expected_revision, resume=True), "case_write"),
        "acknowledge_policy": Tool(ReviewPolicy, lambda args, _: service.review_policy(
            case_id, token, args.expected_revision, args.expected_observed_sha256), "case_write"),
        "report_tracking_status": Tool(ReportStatus, lambda args, _: service.report_status(case_id, token, args), "case_write"),
        "advance_tracking_simulation": Tool(SimulatedTrackingAction, lambda args, timeout: service.refresh_tracking(
            case_id, token, args, timeout=timeout), "case_write"),
        "refresh_approved_tracking": Tool(ApprovedTrackingAction, lambda args, timeout: service.refresh_tracking(
            case_id, token, args, timeout=timeout), "sensitive_read"),
    }
    action = actions[citizen_action]
    return ToolExecutor({citizen_action: action}, deadline=deadline, max_calls=max_calls,
                        allowed=frozenset({action.capability}))


def case_progress(case: dict) -> dict:
    eligibility, readiness, preparation = case["eligibility"], case["readiness"], case["preparation"]
    assistance = case["fact_assistance"]
    return {
        "service_id": case["service_id"],
        "revision": case["revision"],
        "facts": {
            "next_field": (assistance["question"] or {}).get("field"),
            "pending_confirmation": (assistance["proposal"] or {}).get("field"),
        },
        "eligibility": {
            "status": eligibility["status"],
            "comparison_status": eligibility["comparison_status"],
            "applicability": (eligibility["applicability"] or {}).get("status"),
            "checks": [{"id": check["id"], "status": check["status"],
                        "evidence_id": (check["evidence"] or {}).get("id")} for check in eligibility["checks"]],
        },
        "documents": {
            "status": readiness["status"],
            "requirements": [{"id": item["id"], "status": item["status"], "scope": item["scope"],
                              "evidence_id": (item["evidence"] or {}).get("id")} for item in readiness["requirements"]],
            "linked_prerequisite": bool(case["links"]),
            "district_unclear": case["service_id"] == "mh-income-certificate" and district_name(confirmed(case, "district")) is None,
        },
        "preparation": {
            "status": preparation["status"],
            "missing_fields": preparation["missing_fields"],
            "review_valid": preparation["review_valid"],
            "handoff": preparation["handoff"]["kind"],
        },
        "tracking": {
            origin: (lane["latest"] or {}).get("status")
            for origin, lane in case["tracking_view"]["lanes"].items()
        },
        "policy_impact": case["policy_impact"]["status"],
    }
