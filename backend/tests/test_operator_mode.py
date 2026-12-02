from pathlib import Path
import sys
from time import time

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_goals import workspace

from app.cases.operator import OperatorDelegations, create_operator_router
from app.core.accounts import Accounts, Credentials


def test_operator_delegation_isolation_provenance_and_revocation(workspace):
    client, goals, _ = workspace
    accounts = Accounts(goals.store.database)
    clock = [int(time())]
    delegations = OperatorDelegations(goals.cases, clock=lambda: clock[0])
    client.app.include_router(create_operator_router(goals.cases, accounts, delegations))

    # Self-registration remains citizen-only even if role is supplied (extra fields rejected).
    assert client.post("/auth/register", json={"username": "bad_op", "password": "StrongPassword123!", "role": "operator"}).status_code == 422

    op_acct = accounts.register(Credentials(username="csc_operator", password="StrongPassword123!"), role="operator")
    operator = TestClient(client.app, base_url="http://localhost")
    operator.cookies.set("loksetu_session", accounts.issue(op_acct, None))

    # Citizen creates two cases, shares only one.
    shared_case = client.post("/cases", json={"service_id": "mh-income-certificate", "goal": "Satara income proof"}).json()["case"]
    private_case = client.post("/cases", json={"service_id": "central-pm-kisan", "goal": "Private farmer check"}).json()["case"]

    delegation = client.post(
        "/operator/delegations",
        json={"case_id": shared_case["id"], "expires_minutes": 60, "confirmed": True},
    )
    assert delegation.status_code == 200, delegation.text
    del_data = delegation.json()

    # Operator cannot read unshared case or call citizen-only case endpoints.
    assert operator.get(f"/operator/cases/{private_case['id']}").status_code == 404
    assert operator.get("/cases").status_code == 403

    # Operator redeems delegation code and updates fact + draft with explicit provenance.
    redeemed = operator.post("/operator/delegations/redeem", json={"code": del_data["code"]})
    assert redeemed.status_code == 200, redeemed.text
    op_case = redeemed.json()["case"]
    assert op_case["id"] == shared_case["id"]

    fact_res = operator.put(
        f"/operator/cases/{shared_case['id']}/facts",
        json={"expected_revision": op_case["revision"], "field": "district", "value": "Satara", "confirmed": True},
    )
    assert fact_res.status_code == 200, fact_res.text
    op_case = fact_res.json()
    assert op_case["facts"]["district"]["origin"] == "operator_assisted"
    assert op_case["facts"]["district"]["assisted_by"] == "csc_operator"

    draft_res = operator.put(
        f"/operator/cases/{shared_case['id']}/draft",
        json={
            "expected_revision": op_case["revision"],
            "fields": {"applicant_name": "Ramesh Demo", "correspondence_address": "Satara, MH", "purpose": "Scholarship"},
        },
    )
    assert draft_res.status_code == 200, draft_res.text
    assert draft_res.json()["preparation"]["field_provenance"]["applicant_name"]["origin"] == "operator_assisted"

    # Operator cannot review/finalize the citizen's preparation sheet.
    assert operator.post(
        f"/cases/{shared_case['id']}/draft/review",
        json={"expected_revision": draft_res.json()["revision"], "confirmed": True},
    ).status_code == 403

    # Citizen sees the assisted updates and revokes operator access.
    citizen_view = client.get(f"/cases/{shared_case['id']}").json()
    assert citizen_view["facts"]["district"]["value"] == "Satara"
    assert any(event["kind"] == "operator_draft_saved" for event in citizen_view["events"])

    assert client.delete(f"/operator/delegations/{del_data['id']}").status_code == 200
    assert operator.get(f"/operator/cases/{shared_case['id']}").status_code == 404


def test_walkin_operator_case_creation_and_citizen_claim(workspace):
    client, goals, _ = workspace
    accounts = Accounts(goals.store.database)
    client.app.include_router(create_operator_router(goals.cases, accounts))

    op_acct = accounts.register(Credentials(username="csc_walkin", password="StrongPassword123!"), role="operator")
    operator = TestClient(client.app, base_url="http://localhost")
    operator.cookies.set("loksetu_session", accounts.issue(op_acct, None))

    created = operator.post(
        "/operator/cases",
        json={"service_id": "central-pmjay", "goal": "Senior citizen health check", "citizen_label": "Walk-in Ward 4"},
    )
    assert created.status_code == 200, created.text
    claim_code = created.json()["claim_code"]
    case_id = created.json()["case"]["id"]

    # Citizen claims walk-in case onto their account; operator access automatically closes on claim.
    claimed = client.post("/operator/cases/claim", json={"code": claim_code})
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["case"]["id"] == case_id
    assert client.get(f"/cases/{case_id}").status_code == 200
    assert operator.get(f"/operator/cases/{case_id}").status_code == 404
