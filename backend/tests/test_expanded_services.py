from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_conversation_assistance import approve, install, turn
from test_goals import workspace

from app.query.discovery import discover_services


def test_ten_services_are_discoverable_and_create_guided_cases(workspace):
    client, goals, _ = workspace
    caps = {item["service_id"]: item for item in client.get("/goals/capabilities").json()["services"]}
    expected_ten = {
        "mh-income-certificate",
        "mh-mahadbt-scholarship",
        "central-pm-kisan",
        "mh-caste-certificate",
        "ka-income-certificate",
        "ka-caste-certificate",
        "central-pmjay",
        "central-pmayg",
        "central-national-scholarship-portal",
        "ka-gruha-lakshmi",
    }
    assert set(caps) == expected_ten

    probes = [
        ("I need Ayushman Bharat PM-JAY health cover", "central-pmjay"),
        ("Looking for PMAY-G rural housing assistance", "central-pmayg"),
        ("Apply via National Scholarship Portal PM-USP", "central-national-scholarship-portal"),
        ("Karnataka Gruha Lakshmi women household assistance", "ka-gruha-lakshmi"),
    ]
    for prompt, expected_id in probes:
        found = discover_services(prompt, goals.cases.corpus)
        assert found["candidates"][0]["id"] == expected_id
        created = client.post("/cases", json={"service_id": expected_id, "goal": prompt})
        assert created.status_code == 200, created.text
        case = created.json()["case"]
        assert case["readiness"]["requirements"]
        assert case["preparation"]["fields"]
        assert case["handoff_urls"]


def test_offline_life_event_bundles_and_situations(workspace):
    client, goals, _ = workspace
    install(client, goals)

    health = turn(client, "My elderly parents need hospital treatment and medical insurance")
    assert health["kind"] == "options"
    assert health["candidates"][0]["id"] == "central-pmjay"

    housing = turn(client, "We need help building a house in our village")
    assert housing["kind"] == "options"
    assert housing["candidates"][0]["id"] == "central-pmayg"

    college = turn(client, "My daughter is starting college in Maharashtra and needs help")
    assert college["kind"] == "options"
    ids = {item["id"] for item in college["candidates"]}
    assert {"mh-mahadbt-scholarship", "mh-income-certificate"} <= ids

    approved = approve(client, college, ["mh-mahadbt-scholarship", "mh-income-certificate"])
    assert approved.status_code == 200, approved.text
    assert len(client.get("/cases").json()["cases"]) == 2
