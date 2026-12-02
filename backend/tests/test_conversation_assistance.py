from unittest.mock import Mock

from fastapi.testclient import TestClient

from test_department_sandbox import approval, command_path, decide, department
from test_document_vault import with_vault
from test_goals import official_fixture, save, workspace

from app.core.accounts import Accounts
from app.goals.assistance import ConversationAssistant, create_assistance_router
from app.llm.gateway import ModelReply


def install(client, goals, gateway=None):
    assistant = ConversationAssistant(goals, gateway)
    client.app.include_router(create_assistance_router(assistant, Accounts(goals.store.database)))
    return assistant


def turn(client, message, **context):
    response = client.post("/assist/turn", json={"message": message, **context})
    assert response.status_code == 200, response.text
    return response.json()


def approve(client, proposal, selected, **extra):
    return client.post(f"/assist/plans/{proposal['plan_id']}/approve", json={"confirmed": True, "selected": selected, **extra})


def test_vague_goal_conversation_creates_only_approved_case_and_resumes(workspace):
    client, goals, _ = workspace
    install(client, goals)
    old = save(client, "My family is struggling and needs help")
    assert old["tasks"][0]["kind"] == "verify"
    assert turn(client, "Where can I apply for an income certificate?") == {"kind": "question"}
    first = turn(client, "My family is struggling and needs help")
    assert first["context"]["awaiting"] == "need"
    second = turn(client, "College fees", **first["context"])
    assert second["context"]["awaiting"] == "state"
    result = turn(client, "Maharashtra", **second["context"])
    assert result["kind"] == "options"
    service = result["candidates"][0]["id"]
    assert service == "mh-mahadbt-scholarship"
    assert client.get("/cases").json()["cases"] == []
    assert approve(client, result, ["fabricated"]).status_code == 409
    response = approve(client, result, [service])
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved["step"]["destination"] == "guided-facts"
    assert approved["fact_assistance"]["question"]
    case_id = approved["case_id"]
    assert approve(client, result, [service]).json()["case_id"] == case_id
    assert len(client.get("/cases").json()["cases"]) == 1
    resumed = client.get(f"/assist/goals/{approved['goal']['id']}").json()
    assert resumed["case_id"] == case_id and resumed["step"]["code"] == approved["step"]["code"]
    resumed_by_text = turn(client, "Resume my saved scholarship case")
    assert resumed_by_text["kind"] == "resumed" and resumed_by_text["progress"]["case_id"] == case_id
    with TestClient(client.app, base_url="http://localhost") as unrelated:
        unrelated.post("/auth/register", json={"username": "different-assistance-citizen", "password": "fixture-private-password"})
        assert turn(unrelated, "Resume my saved scholarship case")["kind"] == "no_options"
    paused = client.post(f"/goals/{approved['goal']['id']}/state",
                         json={"action": "pause", "expected_revision": resumed["goal"]["revision"]}).json()
    assert paused["state"] == "paused"
    assert client.get(f"/assist/goals/{paused['id']}").json()["step"]["title"] == "This goal is paused."


def test_mixed_official_option_stays_handoff_and_approval_is_owner_bound(workspace):
    client, goals, _ = workspace
    goals.official_search = official_fixture("https://example.gov.in/fisheries")
    assistant = install(client, goals)
    objective = "I need a Maharashtra income certificate and help renewing a fishing licence"
    baseline = save(client, objective, live=True)
    assert {task["kind"] for task in baseline["tasks"] if task["candidate"].startswith("source-")} == {"handoff"}
    proposal = turn(client, objective, use_live=True)
    external = next(item for item in proposal["candidates"] if item["source"] == "live_official")
    assert external["guidance"] and external["urls"] == ["https://example.gov.in/fisheries"]
    with TestClient(client.app, base_url="http://localhost") as other:
        other.post("/auth/register", json={"username": "other-assistance-citizen", "password": "fixture-private-password"})
        assert approve(other, proposal, [external["id"]]).status_code == 404
    invalid = client.post(f"/assist/plans/{proposal['plan_id']}/approve", json={"confirmed": "true", "selected": [external["id"]]})
    assert invalid.status_code == 422
    result = approve(client, proposal, [external["id"]]).json()
    assert [task["kind"] for task in result["goal"]["tasks"]] == ["handoff"]
    assert client.get("/cases").json()["cases"] == []
    assert approve(client, proposal, [external["id"]], simulate=True).status_code == 409
    assert assistant._interpret("How do I renew a licence?", True).intent == "question"


def test_model_interprets_unfamiliar_wording_but_cannot_add_a_state(workspace):
    client, goals, _ = workspace
    model = Mock()
    model.respond.return_value = ModelReply([], text='{"intent":"goal","public_terms":"college fees Maharashtra"}')
    goals.official_search = official_fixture("https://example.gov.in/college")
    install(client, goals, lambda: model)
    first = turn(client, "The tuition bill is more than our household can cover in Maharashtra", use_live=True)
    assert first["kind"] == "options"
    assert first["candidates"][0]["id"] == "mh-mahadbt-scholarship"
    assert model.respond.call_count == 1
    model.respond.return_value = ModelReply([], text='{"intent":"goal","public_terms":"college fees Kerala"}')
    denied = turn(client, "Unexpected expense in Maharashtra", use_live=True)
    assert denied["kind"] == "question"
    turn(client, "Help with contact at demo@example.com in Maharashtra", use_live=True)
    assert model.respond.call_count == 2


def test_simulated_correction_updates_existing_conversation_step(department):
    with_vault(department)
    client, goals, sandbox, _, officer, _ = department
    install(client, goals)
    proposal = turn(client, "I need help with college fees in Maharashtra")
    result = approve(client, proposal, ["mh-mahadbt-scholarship"], simulate=True)
    assert result.status_code == 200, result.text
    current = result.json()
    assert len(client.get("/cases").json()["cases"]) == 2
    goal_path = f"/assist/goals/{current['goal']['id']}"
    revenue_id = next(task["case_id"] for task in current["goal"]["tasks"]
                      if task["kind"] == "open_case" and task["candidate"] == "mh-income-certificate")
    assert current["case_id"] == revenue_id and current["step"]["destination"] == "simulation"
    base = f"/sandbox/cases/{revenue_id}"
    document = client.post("/documents/samples/original").json()
    doc_path = f"/documents/{document['id']}"
    result = client.post(doc_path + "/confirm", json={"expected_revision": 1, "confirmed": True, **document["suggested"]})
    assert result.status_code == 200, result.text
    grant = client.post(doc_path + "/consents", json={"expected_revision": 2, "confirmed": True, "case_id": revenue_id,
                                                    "purpose": "income_proof"}).json()["id"]
    case_revision = client.get(f"/cases/{revenue_id}").json()["revision"]
    assert client.get(goal_path).json()["step"]["title"] == "Review the simulated packet"
    review = client.post(base + "/review", json={"expected_revision": case_revision, "grants": [grant]}).json()
    sent = client.post(command_path(base, review), json=approval(review))
    assert sent.status_code == 200, sent.text
    assert decide(officer, sent.json()["latest"], "request_correction").status_code == 200
    sandbox.sync_batch(0)
    corrected = client.get(goal_path).json()
    assert corrected["case_id"] == revenue_id and corrected["step"]["title"] == "Review the simulated correction"
    assert len(client.get(base).json()["receipts"]) == 1
