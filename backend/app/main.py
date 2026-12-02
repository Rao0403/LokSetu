from __future__ import annotations

from typing import Any
import asyncio
import os
from pathlib import Path
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.core.catalog import get_catalog
from app.core.accounts import Accounts, BROWSER_ORIGINS, create_account_router
from app.core.readiness import WorkerHealth, create_readiness_router, sandbox_health
from app.db.sqlite import LokSetuStore
from app.evidence.api import create_evidence_router
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, configured_registry_path, load_registry
from app.evidence.store import EvidenceStore
from app.integrations.simulated_government import SimulatedGovernmentAdapter
from app.integrations.department_client import DepartmentClient, SandboxUnavailable
from app.integrations.department_journey import DepartmentJourney, create_sandbox_router
from app.integrations.digilocker import configured_digilocker_provider, create_digilocker_router
from app.integrations.document_vault import DocumentVault, create_vault_router
from app.orchestrator.workflow import LokSetuWorkflow
from app.orchestrator.runtime import get_runtime_mode
from app.schemas.api import ChatRequest, SubmitApplicationRequest
from app.query.api import QueryRuntime, create_query_router
from app.query.voice import create_voice_router
from app.cases.api import create_case_router
from app.cases.fact_assistance import openai_fact_extractor
from app.cases.operator import OperatorDelegations, create_operator_router
from app.cases.service import CaseService
from app.cases.store import CaseStore
from app.goals.api import create_goal_router
from app.goals.assistance import ConversationAssistant, create_assistance_router
from app.goals.service import GoalService
from app.goals.store import GoalStore


catalog = get_catalog()
store = LokSetuStore()
accounts = Accounts(store)
evidence_store = EvidenceStore(store)
evidence_registry = load_registry()
if configured_registry_path().resolve() == DEFAULT_REGISTRY.resolve():
    seed_publication(evidence_store, load_publication(DEFAULT_PUBLICATION, evidence_registry, DEFAULT_REGISTRY.read_bytes()))
adapter = SimulatedGovernmentAdapter(store)
runtime_mode = get_runtime_mode()
workflow = LokSetuWorkflow(
    catalog=catalog,
    store=store,
    application_adapter=adapter,
    runtime_mode=runtime_mode,
)
query_runtime = QueryRuntime(store, evidence_store)
case_service = CaseService(CaseStore(store), query_runtime.corpus,
                           fact_extractor=openai_fact_extractor(query_runtime.settings) if os.getenv("OPENAI_API_KEY") else None)
department_token = os.getenv("LOKSETU_SANDBOX_TOKEN", "")
vault = DocumentVault(case_service.store)
digilocker_provider = configured_digilocker_provider(store)
department = None
if len(department_token) >= 24:
    department = DepartmentJourney(case_service.store, DepartmentClient(int(os.getenv("LOKSETU_SANDBOX_PORT", "8011")), department_token),
                                   department_token, vault=vault)
goal_service = GoalService(GoalStore(store), case_service,
                           planner_gateway=query_runtime.get_gateway if os.getenv("OPENAI_API_KEY") else None,
                           official_search=(lambda *args, **kwargs: query_runtime.get_gateway().search_official(*args, **kwargs))
                           if os.getenv("OPENAI_API_KEY") and os.getenv("LOKSETU_LIVE_SEARCH", "1") != "0" else None,
                           sandbox=department)


worker_health = WorkerHealth()


@asynccontextmanager
async def lifespan(application: FastAPI):
    stop = asyncio.Event()
    case_cursor = 0
    goal_cursor = 0
    sandbox_cursor = 0

    def refresh_case_notices():
        nonlocal case_cursor
        case_cursor = case_service.refresh_notices(after=case_cursor)

    def refresh_goals():
        nonlocal goal_cursor
        goal_cursor = goal_service.refresh_active(after=goal_cursor)

    def refresh_sandbox():
        nonlocal sandbox_cursor
        if sandbox_health(department) != "ready":
            raise SandboxUnavailable("Simulated department unavailable.")
        sandbox_cursor = department.sync_batch(sandbox_cursor)

    jobs = {"case_notices": refresh_case_notices, "goals": refresh_goals}
    if department:
        jobs["sandbox"] = refresh_sandbox
    if os.getenv("OPENAI_API_KEY") and os.getenv("LOKSETU_BACKGROUND_INDEX", "1") != "0":
        jobs["evidence_index"] = query_runtime.refresh_index
    worker_health.workers.clear()
    workers = [asyncio.create_task(worker_health.run(stop, name, job)) for name, job in jobs.items()]
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(*workers)
        if department:
            department.provider.http.close()
        query_runtime.close()

app = FastAPI(
    title="LokSetu API",
    version="0.1.0",
    description="Multi-agent prototype for government services, schemes, simulated applications, and tracking.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(BROWSER_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(create_evidence_router(evidence_store, accounts=accounts))
app.include_router(create_account_router(accounts))
app.include_router(create_case_router(case_service, planner_gateway=query_runtime.get_gateway if os.getenv("OPENAI_API_KEY") else None,
                                    accounts=accounts))
app.include_router(create_operator_router(case_service, accounts, OperatorDelegations(case_service)))
app.include_router(create_query_router(query_runtime, case_service, accounts=accounts))
app.include_router(create_voice_router(accounts, query_runtime.get_gateway))
app.include_router(create_goal_router(goal_service, accounts))
app.include_router(create_assistance_router(ConversationAssistant(goal_service, goal_service.planner_gateway), accounts))
app.include_router(create_sandbox_router(department, accounts))
app.include_router(create_vault_router(vault, accounts, department))
app.include_router(create_digilocker_router(digilocker_provider, vault, accounts))
app.include_router(create_readiness_router(store, query_runtime, department, worker_health))


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service_count": len(catalog.records),
        "transaction_mode": "simulated",
        "runtime_mode": runtime_mode,
    }


@app.get("/sources")
def sources() -> dict[str, Any]:
    source_map: dict[str, dict[str, str]] = {}
    for service in catalog.records:
        for source in service.source_urls:
            source_map[source.url] = source.to_dict()
    return {"sources": list(source_map.values())}


@app.get("/services")
def services(
    q: str | None = None,
    jurisdiction: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    state: str | None = Query(default=None),
) -> dict[str, Any]:
    if q:
        results = catalog.search(q, jurisdiction=jurisdiction, kind=kind, state=state, limit=20)
        return {"services": [record.to_dict(score=score) for record, score in results]}
    return {
        "services": [
            service.to_dict()
            for service in catalog.list_services(jurisdiction=jurisdiction, kind=kind, state=state)
        ]
    }


@app.get("/services/{service_id}")
def service_detail(service_id: str) -> dict[str, Any]:
    service = catalog.get(service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return service.to_dict()


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    if request.session_id and request.session_id.startswith("query-"):
        raise HTTPException(status_code=422, detail="Use a simulation session ID")
    result = workflow.run(
        message=request.message,
        profile=request.profile,
        session_id=request.session_id,
        selected_service_id=request.selected_service_id,
        application_id=request.application_id,
        form=request.form,
        submit=request.submit,
    )
    if result.get("tracking"):
        result["tracking"] = simulation_status(result["tracking"])
    return result


@app.post("/applications/{service_id}/submit")
def submit_application(service_id: str, request: SubmitApplicationRequest) -> dict[str, Any]:
    if request.session_id and request.session_id.startswith("query-"):
        raise HTTPException(status_code=422, detail="Use a simulation session ID")
    service = catalog.get(service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    result = adapter.submit_application(service, profile=request.profile, form=request.form or request.profile)
    if request.session_id:
        store.log_audit(
            request.session_id,
            "application_submitted_direct",
            {
                "service_id": service_id,
                "accepted": result.get("accepted", False),
                "application_id": result.get("application_id"),
            },
        )
    return result


@app.get("/applications/{application_id}")
def track_application(application_id: str) -> dict[str, Any]:
    result = adapter.track_application(application_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return simulation_status(result)


def simulation_status(result: dict[str, Any]) -> dict[str, Any]:
    return {key: result[key] for key in ("application_id", "service_id", "service_title", "status", "timeline", "created_at")}


@app.get("/audit/{session_id}")
def audit_events(session_id: str) -> dict[str, Any]:
    if session_id.startswith("query-"):
        raise HTTPException(status_code=404, detail="Simulation session not found")
    return {"events": store.list_audit(session_id)}
