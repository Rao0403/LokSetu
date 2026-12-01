from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app.core.accounts import Account, Accounts, COOKIE
from pydantic import BaseModel, ConfigDict, Field

from app.evidence.fetch import OfficialFetcher
from app.evidence.models import EvidenceReview, ReviewStatus, SourceRegistry, now_utc
from app.evidence.pipeline import EvidencePipeline
from app.evidence.registry import load_registry
from app.evidence.storage import configured_snapshots
from app.evidence.store import EvidenceStore
from app.evidence.worker import schedule_due


def require_admin(authorization: Annotated[str | None, Header()] = None) -> None:
    token = os.getenv("LOKSETU_ADMIN_TOKEN", "")
    if not token:
        raise HTTPException(status_code=503, detail="Evidence administration is disabled")
    if not authorization or not secrets.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(status_code=401, detail="Invalid administrator credentials", headers={"WWW-Authenticate": "Bearer"})


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ids: list[str] = Field(min_length=1, max_length=20)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: ReviewStatus
    reviewer: str = Field(min_length=3, max_length=120)
    review_method: str = Field(pattern=r"^(human|assisted)$")
    notes: str = Field(min_length=10, max_length=4000)


def create_evidence_router(store: EvidenceStore, *, registry: SourceRegistry | None = None,
                           accounts: Accounts | None = None) -> APIRouter:
    router = APIRouter()

    def admin_actor(request: Request, authorization: Annotated[str | None, Header()] = None) -> Account | None:
        if accounts and request.cookies.get(COOKIE):
            return accounts.require(request, "admin")
        require_admin(authorization)
        return None

    admin = APIRouter(prefix="/admin/evidence", dependencies=[Depends(admin_actor)])

    def current_registry() -> SourceRegistry:
        return registry or load_registry()

    def pipeline(fetcher: OfficialFetcher) -> EvidencePipeline:
        return EvidencePipeline(store, configured_snapshots(), fetcher)

    @router.get("/evidence")
    def evidence(service_id: str | None = None):
        registered = current_registry()
        if service_id and service_id not in {item for source in registered.sources for item in source.service_ids}:
            raise HTTPException(status_code=404, detail="No registered evidence source for service")
        documents = [document for document in store.published(registered) if not service_id or service_id in document.service_ids]
        return {
            "documents": [document.model_dump(mode="json", exclude={"raw_object_uri"}) for document in documents],
            "chunks": [chunk.model_dump(mode="json") for document in documents for chunk in store.chunks(document.id)],
        }

    @admin.get("/sources")
    def sources():
        items = []
        for source in current_registry().sources:
            state = store.state(source.id)
            timestamp = state.get("last_success_at")
            fresh = bool(timestamp and now_utc() - datetime.fromisoformat(timestamp) <= timedelta(hours=source.refresh_hours))
            items.append({"source": source.model_dump(mode="json"), "state": state, "fresh": fresh,
                          "current_revision_reviewed": bool(state.get("active_document_id") and state.get("active_document_id") == state.get("latest_document_id"))})
        return {"sources": items}

    @admin.get("/documents")
    def documents(limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
        all_documents = store.documents()
        return {"total": len(all_documents), "documents": [item.model_dump(mode="json") for item in all_documents[offset:offset + limit]]}

    @admin.get("/documents/{document_id}")
    def document(document_id: str):
        try:
            return {"document": store.document(document_id).model_dump(mode="json"),
                    "chunks": [chunk.model_dump(mode="json") for chunk in store.chunks(document_id)]}
        except KeyError:
            raise HTTPException(status_code=404, detail="Evidence document not found") from None

    @admin.get("/documents/{document_id}/diff")
    def diff(document_id: str):
        fetcher = OfficialFetcher(rate_limit=store.reserve_request)
        try:
            return pipeline(fetcher).diff(document_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Evidence document not found") from None
        finally:
            fetcher.close()

    @admin.post("/documents/{document_id}/reviews", status_code=201)
    def review(document_id: str, request: ReviewRequest, actor: Account | None = Depends(admin_actor)):
        decision = request.model_dump()
        if actor:
            decision["reviewer"] = actor.username
        item = EvidenceReview(id=uuid4().hex, document_id=document_id, reviewed_at=now_utc(), **decision)
        try:
            store.review(item)
        except KeyError:
            raise HTTPException(status_code=404, detail="Evidence document not found") from None
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        return item.model_dump(mode="json")

    @admin.post("/refresh-jobs", status_code=202)
    def refresh(request: RefreshRequest):
        registered = current_registry()
        if set(request.source_ids) - {source.id for source in registered.sources}:
            raise HTTPException(status_code=422, detail="Refresh accepts registered source IDs only")
        try:
            job = store.create_job(list(dict.fromkeys(request.source_ids)))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        return job.model_dump(mode="json")

    @admin.post("/schedule", status_code=202)
    def schedule():
        return schedule_due(store, current_registry())

    @admin.get("/review-tasks")
    def review_queue(status: str = Query(default="open", pattern=r"^(open|completed|superseded)$"),
                     limit: int = Query(default=100, ge=1, le=200)):
        return {"tasks": [task.model_dump(mode="json") for task in store.review_tasks(status=status, limit=limit)]}

    @admin.get("/refresh-jobs/{job_id}")
    def job(job_id: str):
        try:
            return store.job(job_id).model_dump(mode="json")
        except KeyError:
            raise HTTPException(status_code=404, detail="Refresh job not found") from None

    router.include_router(admin)
    return router
