from __future__ import annotations

from time import monotonic

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.cases.models import FACT_FIELDS, CreateCase, DocumentUpdate, DraftUpdate, FactDecision, FactProposalRequest, FactUpdate, RefreshTracking, ReportStatus, ReviewDraft, ReviewPolicy, ReviewPreparation, RevisionRequest, TrackingAuthorizationRequest, TrackingConsentRequest
from app.cases.models import ReuseFact
from app.cases.tracking import TrackingUnavailable
from app.cases.tracking_authority import TrackingPermissionDenied
from app.cases.service import CaseService
from app.cases.packet_pdf import preparation_pdf
from app.cases.store import CaseAccess, CaseConflict, CaseNotFound
from app.cases.tools import case_tools
from app.core.tool_executor import ToolRejected
from app.core.accounts import Account, Accounts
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
            except TrackingPermissionDenied as exc:
                raise HTTPException(403, str(exc)) from None
            except ToolRejected as exc:
                status = {"budget_exhausted": 503, "confirmation_required": 403, "tool_not_allowed": 404}
                raise HTTPException(status.get(exc.code, 422), str(exc)) from None
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return handler


def create_case_router(service: CaseService, *, planner_gateway=None, accounts: Accounts | None = None) -> APIRouter:
    router = APIRouter(prefix="/cases", route_class=CaseRoute)

    def case_access(request: Request, x_case_token: str = Header(default="", max_length=100)) -> CaseAccess:
        return accounts.require(request) if accounts else x_case_token

    def execute(name: str, case_id: str, token: CaseAccess, request: BaseModel | None = None):
        tools = case_tools(service, case_id, token, deadline=monotonic() + 20, max_calls=1, citizen_action=name)
        return tools.execute(name, request.model_dump() if request else {})

    @router.get("/meta")
    def metadata():
        return {"fact_fields": FACT_FIELDS, "services": [item.model_dump() for item in service.corpus.services.values()],
                "model_planning_available": planner_gateway is not None}

    @router.post("")
    def create(request: CreateCase, access: CaseAccess = Depends(case_access)):
        return service.create(request, access if isinstance(access, Account) else None)

    if accounts:
        @router.post("/{case_id}/fact-assistance/reuse")
        def reuse(case_id: str, payload: ReuseFact, request: Request):
            return execute("reuse_fact", case_id, accounts.require(request), payload)

        @router.get("")
        def list_cases(request: Request):
            owner = accounts.require(request)
            service.refresh_notices(owner=owner)
            return {"cases": [{**item, "title": service.corpus.services[item["service_id"]].title}
                              for item in service.store.list_owned(owner)]}

        @router.post("/{case_id}/claim")
        def claim(case_id: str, request: Request, x_case_token: str = Header(default="", max_length=100)):
            owner = accounts.require(request)
            case = service.store.claim(case_id, x_case_token, owner)
            return service.view(case, owner)

        @router.get("/{case_id}/export")
        def export(case_id: str, request: Request):
            owner = accounts.require(request)
            return {"format": "loksetu-case-export-v1", "case": service.store.export(case_id, owner)}

        @router.delete("/{case_id}")
        def delete(case_id: str, payload: ReviewDraft, request: Request):
            owner = accounts.require(request)
            service.store.delete(case_id, owner, payload.expected_revision)
            return {"deleted": True}

        @router.post("/{case_id}/tracking/consents")
        def grant_consent(case_id: str, payload: TrackingConsentRequest, request: Request):
            return service.grant_tracking_consent(case_id, accounts.require(request), payload)

        @router.delete("/{case_id}/tracking/consents/{consent_id}")
        def revoke_consent(case_id: str, consent_id: str, request: Request):
            return service.revoke_tracking_consent(case_id, accounts.require(request), consent_id)

        @router.post("/{case_id}/tracking/authorizations")
        def authorize_tracking(case_id: str, payload: TrackingAuthorizationRequest, request: Request):
            return service.authorize_tracking(case_id, accounts.require(request), payload)

    @router.get("/{case_id}")
    def get(case_id: str, access: CaseAccess = Depends(case_access)):
        return execute("read_case", case_id, access)

    @router.get("/{case_id}/plan", response_model=CasePlan)
    def plan(case_id: str, access: CaseAccess = Depends(case_access)):
        return plan_case(service, case_id, access)

    @router.post("/{case_id}/plan", response_model=CasePlan)
    def assisted_plan(case_id: str, request: PlanRequest, access: CaseAccess = Depends(case_access)):
        return plan_case(service, case_id, access, timeout=10, focus=request.focus, gateway_factory=planner_gateway)

    @router.put("/{case_id}/facts")
    def facts(case_id: str, request: FactUpdate, access: CaseAccess = Depends(case_access)):
        return execute("update_fact", case_id, access, request)

    @router.post("/{case_id}/fact-assistance/propose")
    def propose(case_id: str, request: FactProposalRequest, access: CaseAccess = Depends(case_access)):
        return execute("propose_fact", case_id, access, request)

    @router.post("/{case_id}/fact-assistance/decide")
    def decide(case_id: str, request: FactDecision, access: CaseAccess = Depends(case_access)):
        return execute("decide_fact", case_id, access, request)

    @router.post("/{case_id}/eligibility")
    def eligibility(case_id: str, request: RevisionRequest, access: CaseAccess = Depends(case_access)):
        return execute("save_assessment", case_id, access, request)

    @router.put("/{case_id}/documents")
    def document(case_id: str, request: DocumentUpdate, access: CaseAccess = Depends(case_access)):
        return execute("report_document", case_id, access, request)

    @router.post("/{case_id}/prerequisites/income-certificate")
    def prerequisite(case_id: str, request: RevisionRequest, access: CaseAccess = Depends(case_access)):
        return execute("link_income_certificate", case_id, access, request)

    @router.put("/{case_id}/draft")
    def draft(case_id: str, request: DraftUpdate, access: CaseAccess = Depends(case_access)):
        return execute("save_preparation", case_id, access, request)

    @router.post("/{case_id}/draft/review")
    def review(case_id: str, request: ReviewPreparation, access: CaseAccess = Depends(case_access)):
        return execute("review_preparation", case_id, access, request)

    @router.post("/{case_id}/draft/pause")
    def pause(case_id: str, request: RevisionRequest, access: CaseAccess = Depends(case_access)):
        return execute("pause_preparation", case_id, access, request)

    @router.post("/{case_id}/draft/resume")
    def resume(case_id: str, request: RevisionRequest, access: CaseAccess = Depends(case_access)):
        return execute("resume_preparation", case_id, access, request)

    @router.get("/{case_id}/packet")
    def packet(case_id: str, access: CaseAccess = Depends(case_access)):
        return execute("read_preparation_packet", case_id, access)

    @router.get("/{case_id}/packet.pdf")
    def packet_pdf(case_id: str, access: CaseAccess = Depends(case_access)):
        content = preparation_pdf(service.preparation_packet(case_id, access, allow_draft=True))
        return Response(content, media_type="application/pdf",
                        headers={"Content-Disposition": 'attachment; filename="loksetu-preparation.pdf"',
                                 "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @router.post("/{case_id}/policy/review")
    def policy_review(case_id: str, request: ReviewPolicy, access: CaseAccess = Depends(case_access)):
        return execute("acknowledge_policy", case_id, access, request)

    @router.post("/{case_id}/tracking/report")
    def report(case_id: str, request: ReportStatus, access: CaseAccess = Depends(case_access)):
        return execute("report_tracking_status", case_id, access, request)

    @router.post("/{case_id}/tracking/refresh")
    def tracking_refresh(case_id: str, request: RefreshTracking, access: CaseAccess = Depends(case_access)):
        name = "refresh_approved_tracking" if request.mode == "approved_api" else "advance_tracking_simulation"
        return execute(name, case_id, access, request)

    return router
