from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from test_goals import confirm, save, task_for, workspace

from app.core.accounts import Accounts, Credentials
from app.db.sqlite import LokSetuStore
from app.integrations.department_client import DepartmentClient
from app.integrations.department_journey import DepartmentJourney, create_sandbox_router
from app.integrations.department_sandbox import DepartmentSandbox, create_department_app


TOKEN = "fictional-sandbox-test-credential"
PASSWORD = "fictional-application-password"


@pytest.fixture
def department(workspace, tmp_path):
    client, goals, _ = workspace
    provider_db = LokSetuStore(tmp_path / "departments.sqlite3")
    provider_app = create_department_app(DepartmentSandbox(provider_db), TOKEN)
    with TestClient(provider_app) as provider:
        gateway = DepartmentClient(8011, TOKEN, client=provider)
        clock = Mock(return_value=1000)
        service = DepartmentJourney(goals.cases.store, gateway, TOKEN, clock)
        goals.sandbox = service
        accounts = Accounts(goals.store.database)
        accounts.register(Credentials(username="fictional-officer", password=PASSWORD), role="admin")
        client.app.include_router(create_sandbox_router(service, accounts))
        with TestClient(client.app, base_url="http://localhost") as officer, TestClient(client.app, base_url="http://localhost") as other:
            assert officer.post("/auth/login", json={"username": "fictional-officer", "password": PASSWORD}).status_code == 200
            assert other.post("/auth/register", json={"username": "other-fictional-citizen", "password": PASSWORD}).status_code == 201
            yield client, goals, service, provider, officer, other


def review(client, base, packet):
    reply = client.post(base + "/review", json={"expected_revision": 1, "packet": packet})
    assert reply.status_code == 200, reply.text
    return reply.json()


def approval(preview):
    return {"expected_revision": preview["case_revision"], "packet_sha256": preview["packet_sha256"], "confirmed": True}


def command_path(base, preview):
    return f"{base}/commands/{preview['id']}"


def income_case(client):
    goal = save(client, "I need an income certificate in Maharashtra")
    reply = confirm(client, goal, task_for(goal, "open_case"))
    assert reply.status_code == 200, reply.text
    goal = reply.json()
    return goal, f"/sandbox/cases/{task_for(goal, 'open_case')['case_id']}"


def decide(officer, status, action):
    return officer.post(f"/sandbox/officer/{status['application_id']}",
                        json={"expected_revision": status["revision"], "action": action})


def test_flagship_security_correction_resubmission_and_education(department, monkeypatch, tmp_path):
    client, goals, service, provider, officer, other = department
    goal, base = income_case(client)
    goal_path = f"/goals/{goal['id']}"
    assert client.get("/sandbox/officer").status_code == 403
    assert other.get(base).status_code == 404
    assert provider.get("/officer").status_code == 401
    original = review(client, base, {"income_proof": "original_fixture"})
    assert other.post(command_path(base, original), json=approval(original)).status_code == 404
    assert client.post(command_path(base, original), json=approval(original) | {"confirmed": False}).status_code == 422
    assert client.post(command_path(base, original), json=approval(original) | {"packet_sha256": "0" * 64}).status_code == 409
    assert officer.get("/sandbox/officer").json()["applications"] == []

    real_request = provider.request
    def lose_response(method, url, **kwargs):
        result = real_request(method, url, **kwargs)
        if method == "PUT":
            assert result.is_success
            raise httpx.ReadTimeout("Fixture loses response after commit.")
        return result
    with monkeypatch.context() as faults:
        faults.setattr(provider, "request", lose_response)
        submitted = client.post(command_path(base, original), json=approval(original))
    assert submitted.json()["intent"]["state"] == "uncertain"
    assert task_for(client.get(goal_path).json(), "sandbox_tracking")["status"] == "awaiting_receipt"
    with TestClient(create_department_app(DepartmentSandbox(LokSetuStore(tmp_path / "departments.sqlite3")), TOKEN)) as restarted_provider:
        reopened = DepartmentJourney(service.cases, DepartmentClient(8011, TOKEN, client=restarted_provider), TOKEN, service.clock)
        assert reopened.sync_batch(0) == 0
    reconciled = client.post(command_path(base, original) + "/reconcile", json=approval(original)).json()
    first = reconciled["latest"]
    assert first["status"] == "submitted"
    assert len(reconciled["receipts"]) == len(officer.get("/sandbox/officer").json()["applications"]) == 1
    assert client.post(command_path(base, original), json=approval(original)).json()["receipts"] == reconciled["receipts"]
    goal = client.get(goal_path).json()
    assert task_for(goal, "sandbox_tracking")["status"] == "waiting_for_department"

    paused = client.post(goal_path + "/state", json={"action": "pause", "expected_revision": goal["revision"]}).json()
    assert decide(officer, first, "approve").status_code == 422
    correction = decide(officer, first, "request_correction")
    assert correction.status_code == 200
    assert decide(officer, first, "request_correction").status_code == 409
    service.sync_batch(0)
    service.sync_batch(0)
    assert client.get(goal_path).json() == paused
    resumed = client.post(goal_path + "/state", json={"action": "resume", "expected_revision": paused["revision"]}).json()
    assert task_for(resumed, "sandbox_tracking")["status"] == "correction_required"
    assert client.post(base + "/review", json={"expected_revision": 1, "packet": {"income_proof": "original_fixture"}}).status_code == 422

    replacement = review(client, base, {"income_proof": "replacement_fixture"})
    assert replacement["packet_sha256"] != original["packet_sha256"]
    sent = client.post(command_path(base, replacement), json=approval(replacement)).json()
    assert sent["latest"]["application_id"] == first["application_id"]
    assert len(sent["receipts"]) == 2
    assert decide(officer, sent["latest"], "approve").status_code == 200
    service.sync_batch(0)
    revenue = client.get(base).json()
    assert [item["kind"] for item in revenue["events"]] == ["submitted", "correction_requested", "resubmitted", "approved"]
    assert task_for(client.get(goal_path).json(), "sandbox_tracking")["status"] == "completed"

    for citizen, expected in ((other, 422), (client, 200)):
        new = citizen.post("/cases", json={"service_id": "mh-mahadbt-scholarship", "goal": "Fictional application"}).json()["case"]
        education = f"/sandbox/cases/{new['id']}"
        preview = review(citizen, education, {"certificate": revenue["latest"]["certificate"]})
        result = citizen.post(command_path(education, preview), json=approval(preview))
        assert result.status_code == expected, result.text
        if expected == 200:
            assert decide(officer, result.json()["latest"], "approve").status_code == 200
            assert citizen.post(education + "/refresh", json={}).json()["latest"]["status"] == "approved"


def test_lookup_before_explicit_retry_and_expiry_blocks_late_delivery(department, monkeypatch):
    client, _, service, provider, officer, _ = department
    _, base = income_case(client)
    preview = review(client, base, {"income_proof": "original_fixture"})
    path = command_path(base, preview)
    real_request = provider.request
    calls = []

    def offline(method, url, **kwargs):
        calls.append(method)
        if method == "PUT":
            raise httpx.ConnectError("Fixture provider unavailable.")
        return real_request(method, url, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(provider, "request", offline)
        assert client.post(path, json=approval(preview)).json()["intent"]["state"] == "uncertain"
        service.sync_batch(0)
        assert calls == ["PUT", "GET"]
        assert client.post(path + "/reconcile", json=approval(preview)).json()["intent"]["state"] == "uncertain"
        assert calls == ["PUT", "GET", "GET", "PUT"]
    with service.database.session() as conn:
        body = service._intent(conn, base.rsplit("/", 1)[1], preview["id"])["payload"]
    service.clock.return_value = 1301
    assert client.post(path + "/reconcile", json=approval(preview)).json()["intent"] is None
    delayed = provider.put(f"/commands/{preview['id']}", content=body, headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    assert delayed.status_code == 409
    assert officer.get("/sandbox/officer").json()["applications"] == []

    second = review(client, base, {"income_proof": "original_fixture"})
    assert client.post(command_path(base, second), json=approval(second)).status_code == 200
    assert len(officer.get("/sandbox/officer").json()["applications"]) == 1
    case_id = base.rsplit("/", 1)[1]
    export = client.get(f"/cases/{case_id}/export")
    assert export.status_code == 200, export.text
    assert export.json()["case"]["sandbox"]["observations"][0]["status"] == "submitted"
    assert client.request("DELETE", f"/cases/{case_id}", json={"expected_revision": 1, "confirmed": True}).status_code == 200
    assert client.get(base).status_code == 404
    with service.database.session() as conn:
        assert conn.execute("SELECT count(*) FROM sandbox_intents").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM sandbox_observations").fetchone()[0] == 0


def test_changed_case_needs_fresh_approval_and_rejection_is_terminal(department):
    client, _, _, _, officer, _ = department
    _, base = income_case(client)
    original = review(client, base, {"income_proof": "original_fixture"})
    case_id = base.rsplit("/", 1)[1]
    draft = client.put(f"/cases/{case_id}/draft", json={"expected_revision": 1, "fields": {"purpose": "Fictional draft"}})
    assert draft.status_code == 200, draft.text
    version = draft.json()["revision"]
    assert client.post(command_path(base, original), json=approval(original) | {"expected_revision": version}).status_code == 409
    assert officer.get("/sandbox/officer").json()["applications"] == []
    reviewed = client.post(base + "/review", json={"expected_revision": version, "packet": {"income_proof": "original_fixture"}}).json()
    assert reviewed["id"] != original["id"]
    result = client.post(command_path(base, reviewed), json=approval(reviewed)).json()
    rejected = decide(officer, result["latest"], "reject").json()
    assert rejected["status"] == "rejected"
    assert decide(officer, rejected, "request_correction").status_code == 409
    assert client.post(base + "/refresh", json={}).json()["latest"]["status"] == "rejected"
    assert client.post(base + "/review", json={"expected_revision": version, "packet": {"income_proof": "original_fixture"}}).status_code == 409
