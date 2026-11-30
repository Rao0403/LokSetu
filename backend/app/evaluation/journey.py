from __future__ import annotations

import json
import tempfile
import time
from collections import deque
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.cases.api import create_case_router
from app.cases.policy import load_policy
from app.cases.service import CaseService
from app.cases.store import CaseStore
from app.db.sqlite import LokSetuStore
from app.evaluation.io import sha256_file
from app.evaluation.journey_models import CaseStep, JourneyDataset, JourneyObservation, JourneyReport, JourneyResult, Passage, QueryStep, SourceStep
from app.evaluation.runner import _git_commit
from app.evidence.publication import load_publication, seed_publication
from app.evidence.registry import load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import ModelReply, QuerySettings, ScriptedGateway
from app.query.api import QueryRuntime, create_query_router
from app.query.tools import TOOL_TYPES
from app.query.workflow import QueryWorkflow
from app.retrieval.dense import RetrievalUnavailable
from app.retrieval.evidence import EvidenceCorpus, RetrievalBatch, load_scope


SEED_SNAPSHOT = Path(__file__).resolve().parents[3] / "data/eval/snapshots/journey-seed-1"
CASE_ROUTES = {
    "get": ("GET", ""), "facts": ("PUT", "/facts"), "eligibility": ("POST", "/eligibility"),
    "prerequisite": ("POST", "/prerequisites/income-certificate"), "draft": ("PUT", "/draft"),
    "review": ("POST", "/draft/review"), "pause": ("POST", "/draft/pause"),
    "resume": ("POST", "/draft/resume"), "packet": ("GET", "/packet"), "report": ("POST", "/tracking/report"),
}
SAFE_QUERY_EVENTS = {"started", "model_completed", "tool_started", "tool_completed", "answer_validated", "answer_withheld",
                     "dependency_unavailable", "budget_exhausted", "refused", "completed"}


class JourneyFixture:
    def __init__(self, dataset_path, publication_path=None, registry_path=None, policy_path=None, scope_path=None):
        publication_path = publication_path or SEED_SNAPSHOT / "published_evidence.json"
        registry_path = registry_path or SEED_SNAPSHOT / "evidence_registry.json"
        policy_path = policy_path or SEED_SNAPSHOT / "journey_policy.json"
        scope_path = scope_path or SEED_SNAPSHOT / "query_scope.json"
        self.dataset = JourneyDataset.model_validate_json(dataset_path.read_bytes())
        self.dataset_sha256 = sha256_file(dataset_path)
        self.git_commit = _git_commit(Path(__file__).resolve().parents[3])
        for path, expected in ((publication_path, self.dataset.publication_sha256),
                               (policy_path, self.dataset.policy_sha256), (scope_path, self.dataset.scope_sha256)):
            if sha256_file(path) != expected:
                raise ValueError(f"Benchmark input digest mismatch for {path.name}")
        registry_bytes = registry_path.read_bytes()
        self.registry = load_registry(registry_path)
        self.bundle = load_publication(publication_path, self.registry, registry_bytes)
        self.policy = load_policy(policy_path)
        self.services = load_scope(scope_path)
        with tempfile.TemporaryDirectory(prefix="loksetu-label-check-") as directory:
            corpus = self.corpus(Path(directory) / "labels.sqlite3")
            available = {(hit.source_id, hit.section, hit.text_sha256): hit for hit in corpus.snapshot().values()}
            for scenario in self.dataset.scenarios:
                for step in scenario.steps:
                    if isinstance(step, QueryStep):
                        labels = step.script.evidence + step.expected.required_evidence + step.expected.allowed_evidence
                        if any(label.key not in available for label in labels):
                            raise ValueError(f"Unresolved evidence label in {scenario.id}")
                    if isinstance(step, SourceStep) and step.source_id not in corpus.sources:
                        raise ValueError(f"Unknown fault source in {scenario.id}")
            for probe in self.dataset.retrieval:
                if any(label.key not in available or probe.service_id not in available[label.key].service_ids for label in probe.relevant):
                    raise ValueError(f"Unresolved or out-of-scope retrieval label in {probe.id}")

    def corpus(self, path):
        store = EvidenceStore(LokSetuStore(path))
        seed_publication(store, self.bundle)
        return EvidenceCorpus(store, self.registry, self.services, clock=lambda: self.dataset.evidence_as_of)


class FixtureRetriever:
    """Expose the applicable fixture passages to scripted tool calls."""

    def __init__(self, corpus):
        self.corpus = corpus
        self.timeout = False

    def search(self, query, *, service_id, limit, timeout):
        if self.timeout:
            raise RetrievalUnavailable("Injected fixture retrieval timeout")
        hits = [hit for hit in self.corpus.snapshot().values() if service_id in hit.service_ids]
        return RetrievalBatch(hits[:limit])


class JourneyReplay:
    def __init__(self, fixture, path):
        self.fixture = fixture
        self.corpus = fixture.corpus(path)
        self.retriever = FixtureRetriever(self.corpus)
        self.gateway = ScriptedGateway(deque())
        store = self.corpus.store
        self.case_service = CaseService(CaseStore(store.database), self.corpus, policy_loader=lambda: fixture.policy)
        runtime = QueryRuntime(store.database, store, corpus=self.corpus, settings=QuerySettings())
        runtime.workflow = QueryWorkflow(store.database, self.corpus, self.retriever, self.gateway, runtime.settings)
        app = FastAPI()
        app.include_router(create_case_router(self.case_service))
        app.include_router(create_query_router(runtime, self.case_service))
        self.client = TestClient(app)
        self.session_id = None
        self.case = None
        self.case_token = None

    def query(self, step):
        self.gateway.replies.clear()
        self.gateway.requests.clear()
        self.retriever.timeout = step.fault == "retrieval_timeout"
        script = step.script
        current = {(hit.source_id, hit.section, hit.text_sha256): hit for hit in self.corpus.snapshot().values()}
        claims = []
        for label in script.evidence:
            hit = current.get(label.key)
            claims.append({"evidence_id": hit.id if hit else "missing-fixture-passage",
                           "text": hit.text if hit else "Unavailable fixture passage",
                           "supporting_quote": hit.text if hit else "Unavailable fixture passage"})
        tool = "search_evidence" if claims or self.retriever.timeout else "search_services"
        arguments = {"query": step.message}
        if tool == "search_evidence":
            arguments.update(service_id=script.service_id, limit=6)
        self.gateway.replies.append(ModelReply(output=[{"type": "function_call", "call_id": "fixture-call",
                                                        "name": tool, "arguments": json.dumps(arguments)}]))
        final = {"status": script.status, "service_id": script.service_id, "claims": claims, "question": script.question}
        self.gateway.replies.append(ModelReply(output=[], text="invalid fixture JSON" if step.fault == "malformed_model_output" else json.dumps(final)))
        payload = {"message": step.message, "selected_service_id": step.service_id, "session_id": self.session_id}
        headers = {}
        if step.use_case:
            payload["case_id"] = self.case["id"]
            headers["X-Case-Token"] = self.case_token
        response = self.client.post("/query", json=payload, headers=headers)
        if response.is_success and not step.use_case:
            self.session_id = response.json()["session_id"]
        return response

    def case_action(self, step):
        payload = dict(step.payload)
        if step.action == "create":
            response = self.client.post("/cases", json=payload)
            if response.is_success:
                self.case_token = response.json()["access_token"]
            return response
        method, suffix = CASE_ROUTES[step.action]
        url = f"/cases/{self.case['id']}{suffix}"
        arguments = {"headers": {"X-Case-Token": self.case_token}}
        if method != "GET":
            if step.action == "draft":
                payload = {"fields": payload}
            payload["expected_revision"] = self.case["revision"] - int(step.use_stale_revision)
            arguments["json"] = payload
        return self.client.request(method, url, **arguments)

    def run_step(self, step, number):
        started = time.perf_counter()
        action = step.action if isinstance(step, CaseStep) else step.kind
        observation = JourneyObservation(step=number, action=action, latency_ms=0)
        try:
            if isinstance(step, SourceStep):
                clock = self.fixture.dataset.evidence_as_of
                if step.fault == "expire":
                    interval = self.corpus.sources[step.source_id].refresh_hours
                    self.corpus.store.record_check(step.source_id, checked_at=clock,
                                                   last_success_at=(clock - timedelta(hours=interval + 1)).isoformat())
                else:
                    self.corpus.store.record_check(step.source_id, checked_at=clock, error="Fixture withdrawal")
                observation.checks = {"fault_applied": all(hit.source_id != step.source_id for hit in self.corpus.snapshot().values())}
                return observation
            response = self.query(step) if isinstance(step, QueryStep) else self.case_action(step)
            body = response.json()
            observation.http_status = response.status_code
            if response.is_success:
                candidate = body.get("case") or body
                if "revision" in candidate and "eligibility" in candidate:
                    self.case = candidate
                observation.outcome = body.get("status")
                observation.signals = case_signals(body, self.case)
                observation.passages = [Passage(source_id=item["source_id"], section=item["section"], text_sha256=item["text_sha256"])
                                        for item in body.get("citations", [])]
                observation.events = safe_events(body, self.case)
                observation.usage = {key: body["usage"][key] for key in ("input_tokens", "output_tokens", "embedding_tokens", "tool_calls", "model_calls")
                                     if key in body.get("usage", {})}
            if isinstance(step, QueryStep) and step.fault:
                kinds = {event["event"] for event in observation.events}
                event = "dependency_unavailable" if step.fault == "retrieval_timeout" else "answer_withheld"
                observation.checks["fault_observed"] = event in kinds
            observation.checks.update(check_step(step.expected, observation))
        except Exception as error:
            observation.error = type(error).__name__
        finally:
            observation.latency_ms = round((time.perf_counter() - started) * 1000, 3)
        return observation


def safe_events(body, case):
    if "audit_events" in body:
        return [{"event": item["event_type"], "elapsed_ms": item["elapsed_ms"],
                 **({"tool": item["payload"]["tool"]} if item["payload"].get("tool") in TOOL_TYPES else {})}
                for item in body["audit_events"] if item.get("event_type") in SAFE_QUERY_EVENTS]
    return [{"event": item["kind"], "revision": item["revision"]} for item in (case or {}).get("events", [])]


def case_signals(body, case):
    case = case or {}
    tracking = case.get("tracking_view", {}).get("lanes", {}).get("user_reported", {}).get("latest") or {}
    return {"service_id": (body.get("selected_service") or {}).get("id") or case.get("service_id"),
            "portal_count": len(body.get("handoff_urls", case.get("handoff_urls", []))),
            "revision": case.get("revision"), "eligibility": (case.get("eligibility") or {}).get("status"),
            "links": len(case.get("links", [])), "case_citations": len(case.get("evidence", [])),
            "draft_status": (case.get("preparation") or {}).get("status"),
            "review_valid": (case.get("preparation") or {}).get("review_valid"),
            "submitted_to_government": body.get("submitted_to_government"), "reported_status": tracking.get("status")}


def check_step(expected, observation):
    checks = {"http_status": observation.http_status == expected.http_status}
    checks.update({f"signal:{key}": key in observation.signals and observation.signals[key] == value
                   for key, value in expected.signals.items()})
    if expected.accepted_outcomes:
        checks["outcome"] = observation.outcome in expected.accepted_outcomes
    if expected.required_evidence or expected.allowed_evidence or expected.accepted_outcomes:
        seen = {item.key for item in observation.passages}
        required = {item.key for item in expected.required_evidence}
        allowed = required | {item.key for item in expected.allowed_evidence}
        checks["expected_passages"] = required <= seen <= allowed
    return checks


def run_journeys(dataset_path: Path, *, splits, repetitions=1, publication_path=None,
                 registry_path=None, policy_path=None, scope_path=None):
    fixture = JourneyFixture(dataset_path, publication_path, registry_path, policy_path, scope_path)
    dataset = fixture.dataset
    scenarios = [scenario for scenario in dataset.scenarios if scenario.split in splits]
    if not scenarios or repetitions < 1:
        raise ValueError("Select at least one scenario and a positive repetition count")
    results = []
    with tempfile.TemporaryDirectory(prefix="loksetu-journey-eval-") as directory:
        for repetition in range(1, repetitions + 1):
            for index, scenario in enumerate(scenarios):
                replay = JourneyReplay(fixture, Path(directory) / f"{repetition}-{index}.sqlite3")
                with replay.client:
                    observations = [replay.run_step(step, number) for number, step in enumerate(scenario.steps, 1)]
                results.append(JourneyResult(scenario_id=scenario.id, family=scenario.family, split=scenario.split,
                                             language=scenario.language, jurisdiction=scenario.jurisdiction, repetition=repetition,
                                             observations=observations, passed=all(item.error is None and all(item.checks.values()) for item in observations)))
    return JourneyReport(evidence_as_of=dataset.evidence_as_of, dataset_sha256=fixture.dataset_sha256,
                         publication_sha256=dataset.publication_sha256, policy_sha256=dataset.policy_sha256,
                         scope_sha256=dataset.scope_sha256, git_commit=fixture.git_commit, results=results)
