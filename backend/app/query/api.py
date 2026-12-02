from __future__ import annotations

import os
import threading

from fastapi import APIRouter, Header, HTTPException, Request, Response

from app.cases.policy import confirmed
from app.cases.store import CaseNotFound
from app.core.accounts import Accounts
from app.db.sqlite import LokSetuStore
from app.evidence.registry import cached_registry_loader, load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import OpenAIGateway, ProviderUnavailable, QuerySettings
from app.query.discovery import discover_services
from app.query.models import DiscoveryRequest, QueryRequest
from app.query.official import resolve_official
from app.query.workflow import QueryWorkflow
from app.retrieval.dense import DenseEvidenceRetriever
from app.retrieval.evidence import EvidenceCorpus, load_scope
from app.retrieval.index_state import IndexState


class IndexPending(RuntimeError):
    pass


def live_search_enabled() -> bool:
    return os.getenv("LOKSETU_LIVE_SEARCH", "1") != "0"


class QueryRuntime:
    def __init__(self, database: LokSetuStore, evidence: EvidenceStore, *, corpus=None, settings=None):
        self.database = database
        self.settings = settings or QuerySettings.from_environment()
        self.corpus = corpus or EvidenceCorpus(evidence, load_registry(), load_scope(), registry_loader=cached_registry_loader())
        self.index = IndexState(database, self.settings.collection_prefix)
        self.gateway = None
        self.retriever = None
        self.workflow = None
        self.lock = threading.Lock()

    def status(self) -> dict:
        evidence = self.corpus.snapshot()
        configured = bool(os.getenv("OPENAI_API_KEY"))
        index_status = self.index_status(evidence)
        if not configured:
            message = "Set OPENAI_API_KEY in the local environment or .env and restart the backend to enable query assistance."
        elif index_status == "retrying":
            message = "The search index update failed. LokSetu will retry in the background."
        elif index_status in {"building", "pending"}:
            message = "LokSetu is preparing the reviewed evidence for search."
        elif index_status == "manual":
            message = "The search index needs an operator update."
        else:
            message = "OpenAI is configured."
        return {
            "configured": configured, "model": self.settings.model,
            "live_search_available": configured and live_search_enabled(),
            "embedding_model": self.settings.embedding_model, "retrieval": "qdrant", "index_status": index_status,
            "message": message,
            "services": [{**service.model_dump(), "evidence_count": sum(service.id in hit.service_ids for hit in evidence.values())} for service in self.corpus.services.values()],
            "read_only": True,
        }

    def index_status(self, evidence) -> str:
        if not evidence:
            return "no_evidence"
        fingerprint = self.corpus.fingerprint(evidence, self.settings.embedding_model, self.settings.embedding_dimensions)
        manifest = self.index.manifest()
        if manifest and manifest["fingerprint"] == fingerprint:
            return "ready"
        if os.getenv("LOKSETU_BACKGROUND_INDEX", "1") == "0":
            return "manual"
        return self.index.status(fingerprint)

    def refresh_index(self) -> None:
        if not self.corpus.snapshot():
            return
        with self.lock:
            retriever = self._get_or_create_retriever()
        retriever.build_index(timeout=self.settings.timeout_seconds)

    def get_workflow(self) -> QueryWorkflow:
        with self.lock:
            if self.workflow is None:
                gateway = self._get_or_create_gateway()
                retriever = self._get_or_create_retriever()
                self.workflow = QueryWorkflow(self.database, self.corpus, retriever, gateway, self.settings)
            if self.retriever is not None:
                status = self.index_status(self.corpus.snapshot())
                if status not in {"ready", "no_evidence"}:
                    raise IndexPending("The search index needs an operator update." if status == "manual" else
                                       "LokSetu is preparing the reviewed evidence for search. Try again shortly.")
            return self.workflow

    def get_gateway(self) -> OpenAIGateway:
        with self.lock:
            return self._get_or_create_gateway()

    def _get_or_create_gateway(self) -> OpenAIGateway:
        if self.gateway is None:
            self.gateway = OpenAIGateway(self.settings)
        return self.gateway

    def _get_or_create_retriever(self) -> DenseEvidenceRetriever:
        if self.retriever is None:
            self.retriever = DenseEvidenceRetriever(self.corpus, self._get_or_create_gateway(), self.settings)
        return self.retriever

    def close(self) -> None:
        if self.retriever:
            self.retriever.close()
        if self.gateway:
            self.gateway.close()


def create_query_router(runtime: QueryRuntime, case_service=None, *, accounts: Accounts | None = None) -> APIRouter:
    router = APIRouter()

    @router.get("/query/status")
    def status():
        return runtime.status()

    @router.post("/query/discovery")
    def discovery(request: DiscoveryRequest, response: Response):
        if not request.goal.strip():
            raise HTTPException(status_code=422, detail="Describe your goal")
        response.headers["Cache-Control"] = "no-store"
        return discover_services(request.goal, runtime.corpus, request.locale)

    @router.post("/query")
    def query(request: QueryRequest, http_request: Request, response: Response, x_case_token: str = Header(default="", max_length=100)):
        response.headers["Cache-Control"] = "no-store"
        case_district = None
        owner = accounts.require(http_request) if accounts else None
        bound = request.case_id or request.session_id or request.selected_service_id
        if (request.mode == "official" and bound) or (request.official_context and (bound or request.mode != "official")):
            raise HTTPException(status_code=422, detail="Start an unbound conversation to search live official sources.")
        access = owner or x_case_token
        if request.case_id:
            try:
                case = case_service.store.get(request.case_id, access) if case_service else None
                if case is None:
                    raise CaseNotFound()
            except CaseNotFound:
                raise HTTPException(404, "Case not found or access key is invalid") from None
            if request.selected_service_id and request.selected_service_id != case["service_id"]:
                raise HTTPException(422, "The question must use this case's service")
            request = request.model_copy(update={"session_id": case["query_session_id"], "selected_service_id": case["service_id"]})
            case_district = confirmed(case, "district")
        elif request.session_id and case_service and case_service.store.owns_query_session(request.session_id):
            raise HTTPException(404, "Conversation not found")
        elif owner and request.session_id:
            accounts.query_session(owner, request.session_id)
        if not request.message.strip():
            raise HTTPException(status_code=422, detail="Enter a question")
        if request.selected_service_id and request.selected_service_id not in runtime.corpus.services:
            raise HTTPException(status_code=422, detail="Selected service is outside the query journey scope")
        use_live = request.mode == "official" or (request.mode == "auto" and not bound and live_search_enabled()
                                                 and not discover_services(request.message, runtime.corpus)["candidates"])
        if use_live:
            if not live_search_enabled():
                raise HTTPException(status_code=503, detail="Live official-source search is disabled. Choose a supported service for reviewed guidance.")
            result = resolve_official(request.message.strip(), request.official_context,
                                      lambda *args, **kwargs: runtime.get_gateway().search_official(*args, **kwargs),
                                      timeout=runtime.settings.timeout_seconds, locale=request.locale)
            if result["status"] == "answered":
                goal = " ".join(filter(None, (request.official_context, request.message)))
                result["reviewed_services"] = [{"id": item["id"], "title": item["title"]}
                                               for item in discover_services(goal, runtime.corpus)["candidates"]]
            return result
        try:
            workflow = runtime.get_workflow()
        except ProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail={"code": "setup_required", "message": str(exc)}) from None
        except IndexPending as exc:
            raise HTTPException(status_code=503, detail={"code": "index_pending", "message": str(exc)}) from None
        except Exception:
            raise HTTPException(status_code=503, detail={"code": "retrieval_unavailable", "message": "Qdrant could not be opened. Check its configuration; embedded storage supports one server process."}) from None
        service_id = request.selected_service_id
        if not any(service_id is None or service_id in hit.service_ids for hit in runtime.corpus.snapshot().values()):
            raise HTTPException(status_code=503, detail={"code": "evidence_unavailable", "message": "Current reviewed evidence is unavailable for this enquiry. Use the official service portal."})
        if owner and not request.session_id:
            request = request.model_copy(update={"session_id": accounts.query_session(owner, None)})
        result = workflow.run(request, case_district=case_district)
        if request.case_id:
            try:
                result["case"] = case_service.record_query(request.case_id, access, request.message, result)
            except CaseNotFound:
                raise HTTPException(404, "Case not found or access key is invalid") from None
        return result

    return router
