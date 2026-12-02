from fastapi.testclient import TestClient
import pytest

from test_conversation_assistance import approve, install, turn
from test_goals import workspace


def new(client, service):
    response = client.post("/cases", json={"service_id": service, "goal": "Fictional case for preparation"})
    assert response.status_code == 200, response.text
    return response.json()["case"]


def record(client, case, field, value, *, confirmed=True):
    response = client.put(f"/cases/{case['id']}/facts", json={"expected_revision": case["revision"],
                                                              "field": field, "value": value, "confirmed": confirmed})
    assert response.status_code == 200, response.text
    return response.json()


def reuse(client, case, *, consent=True, suggestion=None):
    return client.post(f"/cases/{case['id']}/fact-assistance/reuse", json={
        "expected_revision": case["revision"], "confirmed": consent,
        "suggestion_id": suggestion or case["fact_assistance"]["reuse"]["id"],
    })


@pytest.mark.parametrize(("source", "target", "field", "value"), [
    ("mh-mahadbt-scholarship", "mh-income-certificate", "district", "Pune"),
    ("mh-income-certificate", "mh-mahadbt-scholarship", "resident_state", "Maharashtra"),
    ("ka-income-certificate", "ka-caste-certificate", "district", "Tumakuru"),
])
def test_reuse_requires_confirmation_and_records_provenance(workspace, source, target, field, value):
    client, _, _ = workspace
    previous = record(client, new(client, source), field, value)
    current = new(client, target)
    suggestion = current["fact_assistance"]["reuse"]
    assert suggestion["value"] == value and suggestion["source_service_id"] == source
    assert field not in current["facts"]
    assert reuse(client, current, consent="true").status_code == 422
    result = reuse(client, current)
    assert result.status_code == 200, result.text
    fact = result.json()["facts"][field]
    assert fact["value"] == value and fact["confirmed"] and fact["collection"] == "confirmed_reuse"
    assert fact["reused_from"] == {"source_service_id": source, "source_confirmed_at": previous["facts"][field]["updated_at"]}
    assert reuse(client, current).status_code == 409


@pytest.mark.parametrize("change", ["edit", "delete", "conflict"])
def test_reuse_declines_stale_or_conflicting_details(workspace, change):
    client, _, _ = workspace
    source = record(client, new(client, "mh-mahadbt-scholarship"), "district", "Pune")
    target = new(client, "mh-income-certificate")
    if change == "edit":
        record(client, source, "district", "Satara")
    elif change == "delete":
        response = client.request("DELETE", f"/cases/{source['id']}",
                                  json={"confirmed": True, "expected_revision": source["revision"]})
        assert response.status_code == 200
    else:
        record(client, new(client, "mh-income-certificate"), "district", "Satara")
    assert reuse(client, target).status_code == 409
    current = client.get(f"/cases/{target['id']}").json()
    assert not current["facts"]
    if change != "edit":
        assert "reuse" not in current["fact_assistance"]
    manual = record(client, current, "district", "Mumbai City")
    assert manual["facts"]["district"]["value"] == "Mumbai City"


def test_conversation_reuse_is_account_and_jurisdiction_bound(workspace):
    client, goals, _ = workspace
    install(client, goals)
    record(client, new(client, "ka-income-certificate"), "district", "Tumakuru")
    record(client, new(client, "mh-mahadbt-scholarship"), "district", "Satara", confirmed=False)
    assert "reuse" not in new(client, "mh-income-certificate")["fact_assistance"]
    record(client, new(client, "mh-mahadbt-scholarship"), "district", "Pune")
    proposal = turn(client, "I need an income certificate in Maharashtra")
    current = approve(client, proposal, ["mh-income-certificate"]).json()
    candidate = current["fact_assistance"]["reuse"]
    assert candidate["value"] == "Pune"
    with TestClient(client.app, base_url="http://localhost") as other:
        other.post("/auth/register", json={"username": "another-citizen", "password": "fictional-second-password"})
        theirs = new(other, "mh-income-certificate")
        assert "reuse" not in theirs["fact_assistance"]
        assert reuse(other, theirs, suggestion=candidate["id"]).status_code == 409
        assert reuse(other, {**current, "id": current["case_id"]}).status_code == 404
    assert reuse(client, {**current, "id": current["case_id"]}).status_code == 200
