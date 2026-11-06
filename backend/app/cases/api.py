from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from fastapi.routing import APIRoute

from app.cases.models import FACT_FIELDS, CreateCase, DocumentUpdate, FactUpdate, RevisionRequest
from app.cases.service import CaseService
from app.cases.store import CaseConflict, CaseNotFound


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
        result = service.get(case_id, x_case_token)
        result["events"] = service.store.events(case_id, x_case_token)
        return result

    @router.put("/{case_id}/facts")
    def facts(case_id: str, request: FactUpdate, x_case_token: str = Header(default="", max_length=100)):
        return service.update_fact(case_id, x_case_token, request)

    @router.post("/{case_id}/eligibility")
    def eligibility(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.save_assessment(case_id, x_case_token, request.expected_revision)

    @router.put("/{case_id}/documents")
    def document(case_id: str, request: DocumentUpdate, x_case_token: str = Header(default="", max_length=100)):
        return service.update_document(case_id, x_case_token, request)

    @router.post("/{case_id}/prerequisites/income-certificate")
    def prerequisite(case_id: str, request: RevisionRequest, x_case_token: str = Header(default="", max_length=100)):
        return service.create_prerequisite(case_id, x_case_token, request.expected_revision)

    return router
