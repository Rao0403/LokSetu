from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cases.api import create_case_router
from app.cases.service import CaseService
from app.cases.store import CaseStore
from app.core.accounts import Accounts, create_account_router
from app.db.sqlite import LokSetuStore
from app.evidence.models import now_utc
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.store import EvidenceStore
from app.goals.api import create_goal_router
from app.goals.models import GoalPlan
from app.goals.planning import compose, validate_plan
from app.goals.service import GoalService
from app.goals.store import GoalStore
from app.llm.gateway import ModelReply, ProviderUnavailable
from app.query.discovery import discover_services
from app.query.official import resolve_official
from app.retrieval.evidence import EvidenceCorpus, load_scope


@pytest.fixture
def workspace(tmp_path):
    db = LokSetuStore(tmp_path / "test.sqlite3")
    evidence = EvidenceStore(db)
    registry = load_registry()
    seed_publication(evidence, load_publication(DEFAULT_PUBLICATION, registry, DEFAULT_REGISTRY.read_bytes()))
    for source in registry.sources:
        evidence.record_check(source.id, last_success_at=now_utc().isoformat())
    cases = CaseService(CaseStore(db), EvidenceCorpus(evidence, registry, load_scope()))
    goals = GoalService(GoalStore(db), cases)
    accounts = Accounts(db)
    app = FastAPI()
    app.include_router(create_account_router(accounts))
    app.include_router(create_case_router(cases, accounts=accounts))
    app.include_router(create_goal_router(goals, accounts))
    with TestClient(app, base_url="http://localhost") as client:
        assert client.post("/auth/register", json={"username": "example-citizen", "password": "fictional-goal-password"}).status_code == 201
        yield client, goals, evidence


def save(client, description, live=False):
    result = client.post("/goals", json={"description": description, "search_official": live})
    assert result.status_code == 201, result.text
    return result.json()


def confirm(client, goal, task):
    return client.post(f"/goals/{goal['id']}/tasks/{task['key']}/confirm", json={"expected_revision": goal["revision"], "confirmed": True})


def task_for(goal, kind):
    return next(task for task in goal["tasks"] if task["kind"] == kind)


def test_catalog_and_unknown_goal_have_distinct_capabilities(workspace):
    client, _, _ = workspace
    caps = {item["service_id"]: item for item in client.get("/goals/capabilities").json()["services"]}
    assert len(caps) == 10
    assert caps["mh-mahadbt-scholarship"]["reviewed_eligibility"]
    assert not caps["mh-income-certificate"]["reviewed_eligibility"]
    assert not any(item["simulated_submission"] for item in caps.values())
    unknown = save(client, "Help me renew a fishing licence")
    assert [task["kind"] for task in unknown["tasks"]] == ["verify"]
    assert unknown["tasks"][0]["status"] == "blocked"


def official_fixture(url):
    return Mock(return_value=ModelReply(output=[
        {"type": "web_search_call", "status": "completed", "action": {"sources": [{"url": url}]}},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "ANSWER\nCheck the local college office.",
            "annotations": [{"type": "url_citation", "url": url, "title": "Additional public guidance", "start_index": 7, "end_index": 20}]}]},
    ]))


def test_mixed_goal_executes_independent_handoff_and_resumes(workspace):
    client, service, _ = workspace
    service.official_search = official_fixture("https://example.gov.in/education")
    objective = "I need help with college fees in Maharashtra"
    goal = save(client, objective, live=True)
    live = next(task for task in goal["tasks"] if task["candidate"].startswith("source-"))
    assert live["status"] == "waiting_for_you"
    goal = confirm(client, goal, live).json()
    assert any(task["status"] == "handed_off" for task in goal["tasks"])
    assert task_for(goal, "review_packet")["status"] == "waiting_for_dependency"
    client.post("/auth/logout")
    assert client.get(f"/goals/{goal['id']}").status_code == 401
    assert client.post("/auth/login", json={"username": "example-citizen", "password": "fictional-goal-password"}).status_code == 200
    assert client.get(f"/goals/{goal['id']}").json() == goal
    client.post("/auth/logout")
    client.post("/auth/register", json={"username": "second-citizen", "password": "fictional-goal-password"})
    assert client.get(f"/goals/{goal['id']}").status_code == 404
    assert confirm(client, goal, task_for(goal, "open_case")).status_code == 404


def test_worker_updates_review_and_respects_pause_cancel_and_replay(workspace):
    client, service, evidence = workspace
    goal = save(client, "I need an income certificate in Maharashtra")
    path = f"/goals/{goal['id']}"
    opening = task_for(goal, "open_case")
    updated = confirm(client, goal, opening)
    assert updated.status_code == 200, updated.text
    assert confirm(client, goal, opening).status_code == 409
    goal = updated.json()
    assert len(client.get("/cases").json()["cases"]) == 1
    case_id = task_for(goal, "open_case")["case_id"]
    paused = client.post(path + "/state", json={"action": "pause", "expected_revision": goal["revision"]}).json()
    fields = {"applicant_name": "Fictional Citizen", "correspondence_address": "Fictional address", "purpose": "Fixture"}
    draft = client.put(f"/cases/{case_id}/draft", json={"expected_revision": 1, "fields": fields}).json()
    reviewed = client.post(f"/cases/{case_id}/draft/review", json={"expected_revision": draft["revision"], "confirmed": True})
    assert reviewed.status_code == 200, reviewed.text
    service = GoalService(GoalStore(service.store.database), service.cases)
    service.refresh_active()
    assert client.get(path).json() == paused
    resumed = client.post(path + "/state", json={"action": "resume", "expected_revision": paused["revision"]}).json()
    assert task_for(resumed, "review_packet")["status"] == "completed"
    assert task_for(resumed, "handoff")["status"] == "waiting_for_you"
    evidence.record_check("mumbai-income", error="Fictional withdrawal")
    service.refresh_active()
    changed = client.get(path).json()
    assert changed["revision"] > resumed["revision"]
    assert task_for(changed, "handoff")["status"] == "waiting_for_dependency"
    cancelled = client.post(path + "/state", json={"action": "cancel", "expected_revision": changed["revision"]}).json()
    service.refresh_active()
    assert cancelled["state"] == "cancelled" and client.get(path).json() == cancelled


def test_new_options_can_replace_an_unverified_route_and_preserve_existing_steps(workspace):
    client, _, _ = workspace
    goal = save(client, "Help with an undefined service")
    path = f"/goals/{goal['id']}/research"
    income = {"question": "How do I get an income certificate in Maharashtra?", "expected_revision": goal["revision"]}
    result = client.post(path, json=income)
    assert result.status_code == 200, result.text
    revised = result.json()
    assert len(revised["candidates"]) == 1
    assert revised["candidates"][0]["id"] == "mh-income-certificate"
    assert not any(task["kind"] == "verify" for task in revised["tasks"])
    assert client.post(path, json=income).status_code == 409

    opening = task_for(revised, "open_case")
    revised = confirm(client, revised, opening).json()
    original_key = opening["key"]
    result = client.post(path, json={"question": "How do I apply for PM-KISAN?",
                                    "expected_revision": revised["revision"]})
    assert result.status_code == 200, result.text
    enriched = result.json()
    assert len(enriched["candidates"]) == 2
    assert next(task for task in enriched["tasks"] if task["key"] == original_key) == task_for(revised, "open_case")
    assert len({task["key"] for task in enriched["tasks"]}) == len(enriched["tasks"])

    case_id = task_for(enriched, "open_case")["case_id"]
    deleted = client.request("DELETE", f"/cases/{case_id}", json={"expected_revision": 1, "confirmed": True})
    assert deleted.status_code == 200, deleted.text
    refreshed = client.get(f"/goals/{goal['id']}").json()
    replacement = next(task for task in refreshed["tasks"] if task["key"] == original_key)
    assert replacement["case_id"] is None and replacement["status"] == "waiting_for_you"
    assert len(client.get("/cases").json()["cases"]) == 0


@pytest.mark.parametrize("objective,catalog,official", [
    ("I need an income certificate in Maharashtra", True, False),
    ("Help me renew a fishing licence", False, False),
    ("I need an income certificate in Maharashtra and help renewing a fishing licence", True, True),
], ids=["supported", "unsupported", "mixed"])
def test_compare_case_and_goal_paths(workspace, objective, catalog, official):
    client, service, _ = workspace
    url = "https://example.gov.in/assistance"
    service.official_search = official_fixture(url) if official else Mock(side_effect=ProviderUnavailable("Fixture unavailable"))
    discovery = discover_services(objective, service.cases.corpus)
    assert bool(discovery["candidates"]) == catalog
    goal = save(client, objective, live=True)
    assert bool([item for item in goal["candidates"] if item["source"] == "reviewed_catalog"]) == catalog
    if catalog:
        discovered_id = discovery["candidates"][0]["id"]
        created = client.post("/cases", json={"service_id": discovered_id, "goal": objective}).json()["case"]
        opening = task_for(goal, "open_case")
        assert task_for(goal, "review_packet")["status"] == "waiting_for_dependency"
        assert confirm(client, goal, task_for(goal, "review_packet")).status_code == 409
        goal = confirm(client, goal, opening).json()
        guided = client.get(f"/cases/{task_for(goal, 'open_case')['case_id']}").json()
        assert guided["handoff_urls"] == created["handoff_urls"]
        for branch in (created, guided):
            case_path = f"/cases/{branch['id']}"
            fields = {"applicant_name": "Fictional Citizen", "correspondence_address": "Fictional address", "purpose": "Fixture"}
            draft = client.put(case_path + "/draft", json={"expected_revision": branch["revision"], "fields": fields}).json()
            review = client.post(case_path + "/draft/review", json={"expected_revision": draft["revision"], "confirmed": True})
            assert review.status_code == 200, review.text
            assert review.json()["preparation"]["review_valid"]
        goal = client.get(f"/goals/{goal['id']}").json()
        assert task_for(goal, "review_packet")["status"] == "completed"
    if official or not catalog:
        answer = resolve_official(objective, None, service.official_search, timeout=5)
        if official:
            live = next(item for item in goal["candidates"] if item["source"] == "live_official")
            assert live["urls"] == [item["url"] for item in answer["citations"]] == [url]
            task = next(item for item in goal["tasks"] if item["candidate"] == live["id"])
            assert task["status"] == "waiting_for_you"
        else:
            assert answer["status"] == "abstained"
            assert task_for(goal, "verify")["status"] == "blocked"


def test_invalid_model_graph_falls_back_and_valid_alternative_is_used():
    candidate = {"id": "one", "title": "Test", "urls": ["https://example.gov.in/"], "capabilities": {"guided_case": True, "preparation_schema": True}}
    plan = GoalPlan.model_validate({"tasks": [
        {"key": "case", "candidate": "one", "kind": "open_case", "depends_on": ["review"]},
        {"key": "review", "candidate": "one", "kind": "review_packet", "depends_on": ["case"]},
        {"key": "route", "candidate": "one", "kind": "handoff", "depends_on": []},
    ]})
    with pytest.raises(ValueError, match="cycle"):
        validate_plan(plan, [candidate])
    model = Mock()
    model.respond.return_value = ModelReply(output=[], text=plan.model_dump_json())
    assert compose("Fictional goal", [candidate], lambda: model)[1] == "local"
    plan.tasks[0].depends_on = []
    model.respond.return_value = ModelReply(output=[], text=plan.model_dump_json())
    tasks, mode = compose("Fictional goal", [candidate], lambda: model)
    assert mode == "model_assisted"
    assert next(task for task in tasks if task["kind"] == "handoff")["depends_on"] == []
