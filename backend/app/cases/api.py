from __future__ import annotations

from time import monotonic

from fastapi import APIRouter, Header, HTTPException
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.cases.models import FACT_FIELDS, CreateCase, DocumentUpdate, DraftUpdate, FactDecision, FactProposalRequest, FactUpdate, RefreshTracking, ReportStatus, ReviewDraft, ReviewPreparation, RevisionRequest
from app.cases.tracking import TrackingUnavailable
from app.cases.service import CaseService
from app.cases.store import CaseConflict, CaseNotFound
from app.cases.tools import case_tools
from app.core.tool_executor import ToolRejected
from app.llm.gateway import ProviderUnavailable
from app.orchestrator.case_supervisor import CasePlan, PlanRequest, plan_case


class CaseRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def handler(request):
            try:
                response = await original(request)
                response.headers["Cache-Control"] = "no-store"
                return response
            except CaseNotFound as exc:
                raise HTTPException(404, str(exc)) from None
            except CaseConflict as exc:
                raise HTTPException(409, str(exc)) from None
            except (TrackingUnavailable, ProviderUnavailable) as exc:
                raise HTTPException(503, str(exc)) from None
            except ToolRejected as exc:
                status = {"budget_exhausted": 503, "confirmation_required": 403, "tool_not_allowed": 404}
                raise HTTPException(status.get(exc.code, 422), str(exc)) from None
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return handler


def create_case_router(service: CaseService, *, planner_gateway=None) -> APIRouter:
    router = APIRouter(prefix="/cases", route_class=CaseRoute)

    def execute(name: str, case_id: str, token: str, request: BaseModel | None = None):
        tools = case_tools(service, case_id, token, deadline=monotonic() + 20, max_calls=1, citizen_action=name)
        return tools.execute(name, request.model_dump() if request else {})

    @router.get("/meta")
    def metadata():
        return {"fact_fields": FACT_FIELDS, "services": [item.model_dump() for item in service.corpus.services.values()],
                "model_planning_available": planner_gateway is not None}

    @router.post("")
    def create(request: CreateCase):
        return service.create(request)

    @router.get("/{case_id}")
    def get(case_id: str, x_case_token: str = Header(default="", max_length=100)):
        return execute("read_case", case_id, x_case_token)

    @router.get("/{case_id}/plan", response_model=CasePlan)
    def plan(case_id: str, x_case_token: str = Header(default="", max_length=100)):
        return plan_case(service, case_id, x_case_token)

    @router.post("/{case_id}/plan", response_model=CasePlan)
    def assisted_plan(case_id: str, request: PlanRequest, x_case_token: str = Header(default="", max_length=100)):
        return plan_case(service, case_id, x_case_token, timeout=10, focus=request.focus, gateway_factory=planner_gateway)

    @router.put("/{case_id}/facts")
    def facts(case_id: str, request: FactUpdate, x_case_token: str = Header(default="", max_length=100)):
        return execute("update_fact", case_id, x_case_token, request)

    @router.post("/{case_id}/fact-assistance/propose")
    def propose(case_id: str, request: FactProposalRequest, x_case_token: str = Header(default="", max_length=100)):
        return execute("propose_fact", case_id, x_case_token, request)

    @router.post("/{case_id}/fact-assistance/decide")
    def decide(case_id: str, request: FactDecision, x_case_token: str = Header(default="", max_length=100)):
        return execute("decide_fact", case_id, x_case_token, request)

    @router.post("/{case_id}/eligibility")
    def eligibility(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return execute("save_assessment", case_id, x_case_token, request)

    @router.put("/{case_id}/documents")
    def document(case_id: str, request: DocumentUpdate, x_case_token: str = Header(default="", max_length=100)):
        return execute("report_document", case_id, x_case_token, request)

    @router.post("/{case_id}/prerequisites/income-certificate")
    def prerequisite(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return execute("link_income_certificate", case_id, x_case_token, request)

    @router.put("/{case_id}/draft")
    def draft(case_id: str, request: DraftUpdate, x_case_token: str = Header(default="", max_length=100)):
        return execute("save_preparation", case_id, x_case_token, request)

    @router.post("/{case_id}/draft/review")
    def review(case_id: str, request: ReviewPreparation, x_case_token: str = Header(default="", max_length=100)):
        return execute("review_preparation", case_id, x_case_token, request)

    @router.post("/{case_id}/draft/pause")
    def pause(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return execute("pause_preparation", case_id, x_case_token, request)

    @router.post("/{case_id}/draft/resume")
    def resume(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return execute("resume_preparation", case_id, x_case_token, request)

    @router.get("/{case_id}/packet")
    def packet(case_id: str, x_case_token: str = Header(default="", max_length=100)):
        return execute("read_preparation_packet", case_id, x_case_token)

    @router.post("/{case_id}/policy/review")
    def policy_review(case_id: str, request: ReviewDraft, x_case_token: str = Header(default="", max_length=100)):
        return execute("acknowledge_policy", case_id, x_case_token, request)

    @router.post("/{case_id}/tracking/report")
    def report(case_id: str, request: ReportStatus, x_case_token: str = Header(default="", max_length=100)):
        return execute("report_tracking_status", case_id, x_case_token, request)

    @router.post("/{case_id}/tracking/refresh")
    def tracking_refresh(case_id: str, request: RefreshTracking, x_case_token: str = Header(default="", max_length=100)):
        name = "refresh_approved_tracking" if request.mode == "approved_api" else "advance_tracking_simulation"
        return execute(name, case_id, x_case_token, request)

    return router
