from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from fastapi.routing import APIRoute

from app.cases.models import FACT_FIELDS, CreateCase, DocumentUpdate, DraftUpdate, FactDecision, FactProposalRequest, FactUpdate, RefreshTracking, ReportStatus, ReviewDraft, ReviewPreparation, RevisionRequest
from app.cases.tracking import TrackingUnavailable
from app.cases.service import CaseService
from app.cases.store import CaseConflict, CaseNotFound
from app.llm.gateway import ProviderUnavailable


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
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return handler


def create_case_router(service: CaseService) -> APIRouter:
    router = APIRouter(prefix="/cases", route_class=CaseRoute)

    @router.get("/meta")
    def metadata():
        return {"fact_fields": FACT_FIELDS, "services": [item.model_dump() for item in service.corpus.services.values()]}

    @router.post("")
    def create(request: CreateCase):
        return service.create(request)

    @router.get("/{case_id}")
    def get(case_id: str, x_case_token: str = Header(default="", max_length=100)):
        return service.get(case_id, x_case_token)

    @router.put("/{case_id}/facts")
    def facts(case_id: str, request: FactUpdate, x_case_token: str = Header(default="", max_length=100)):
        return service.update_fact(case_id, x_case_token, request)

    @router.post("/{case_id}/fact-assistance/propose")
    def propose(case_id: str, request: FactProposalRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.propose_fact(case_id, x_case_token, request)

    @router.post("/{case_id}/fact-assistance/decide")
    def decide(case_id: str, request: FactDecision, x_case_token: str = Header(default="", max_length=100)):
        return service.decide_fact(case_id, x_case_token, request)

    @router.post("/{case_id}/eligibility")
    def eligibility(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.save_assessment(case_id, x_case_token, request.expected_revision)

    @router.put("/{case_id}/documents")
    def document(case_id: str, request: DocumentUpdate, x_case_token: str = Header(default="", max_length=100)):
        return service.update_document(case_id, x_case_token, request)

    @router.post("/{case_id}/prerequisites/income-certificate")
    def prerequisite(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.create_prerequisite(case_id, x_case_token, request.expected_revision)

    @router.put("/{case_id}/draft")
    def draft(case_id: str, request: DraftUpdate, x_case_token: str = Header(default="", max_length=100)):
        return service.save_draft(case_id, x_case_token, request)

    @router.post("/{case_id}/draft/review")
    def review(case_id: str, request: ReviewPreparation, x_case_token: str = Header(default="", max_length=100)):
        return service.review_draft(case_id, x_case_token, request.expected_revision, request.expected_input_sha256)

    @router.post("/{case_id}/draft/pause")
    def pause(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.pause_draft(case_id, x_case_token, request.expected_revision)

    @router.post("/{case_id}/draft/resume")
    def resume(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.pause_draft(case_id, x_case_token, request.expected_revision, resume=True)

    @router.get("/{case_id}/packet")
    def packet(case_id: str, x_case_token: str = Header(default="", max_length=100)):
        return service.preparation_packet(case_id, x_case_token)

    @router.post("/{case_id}/policy/review")
    def policy_review(case_id: str, request: ReviewDraft, x_case_token: str = Header(default="", max_length=100)):
        return service.review_policy(case_id, x_case_token, request.expected_revision)

    @router.post("/{case_id}/tracking/report")
    def report(case_id: str, request: ReportStatus, x_case_token: str = Header(default="", max_length=100)):
        return service.report_status(case_id, x_case_token, request)

    @router.post("/{case_id}/tracking/refresh")
    def tracking_refresh(case_id: str, request: RefreshTracking, x_case_token: str = Header(default="", max_length=100)):
        return service.refresh_tracking(case_id, x_case_token, request)

    return router
