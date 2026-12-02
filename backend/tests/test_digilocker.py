from io import BytesIO
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_department_sandbox import department
from test_document_vault import with_vault
from test_goals import workspace

from app.core.accounts import Accounts, Credentials
from app.db.sqlite import LokSetuStore
from app.integrations.digilocker import (
    DEMO_ISSUED_CATALOG,
    DemoDigiLockerProvider,
    DigiLockerOAuthProvider,
    DocumentProviderUnavailable,
    UnavailableDocumentProvider,
    create_digilocker_router,
)
from app.integrations.document_vault import DocumentVault, create_vault_router


class DummyCases:
    def __init__(self, database):
        self.database = database


def make_digilocker_app(tmp_path, provider=None):
    db = LokSetuStore(tmp_path / "dl.sqlite")
    accounts = Accounts(db)
    vault = DocumentVault(DummyCases(db))
    dl = provider or DemoDigiLockerProvider(db)
    app = FastAPI()
    app.include_router(create_vault_router(vault, accounts, None))
    app.include_router(create_digilocker_router(dl, vault, accounts))
    return db, accounts, vault, dl, app


def auth_client(app, accounts, username="citizen1"):
    account = accounts.register(Credentials(username=username, password="StrongPassword123!"))
    client = TestClient(app)
    token = accounts.issue(account, None)
    client.cookies.set("loksetu_session", token)
    return client


def test_unavailable_and_oauth_skeleton_fail_closed():
    unavail = UnavailableDocumentProvider()
    assert not unavail.available
    assert unavail.catalog() == []
    try:
        unavail.start_consent("acct-1", ["income_certificate"], "Import proof")
        raise AssertionError("Expected DocumentProviderUnavailable")
    except DocumentProviderUnavailable:
        pass

    oauth = DigiLockerOAuthProvider()
    assert oauth.mode == "oauth_partner"
    try:
        oauth.pull_documents("acct-1", "dlconsent-" + "a" * 32)
        raise AssertionError("Expected DocumentProviderUnavailable")
    except DocumentProviderUnavailable:
        pass


def test_digilocker_consent_pull_isolation_expiry_and_deduplication(tmp_path):
    clock = [1000]
    db = LokSetuStore(tmp_path / "dl.sqlite")
    provider = DemoDigiLockerProvider(db, clock=lambda: clock[0])
    _, accounts, _, _, app = make_digilocker_app(tmp_path, provider=provider)
    alice = auth_client(app, accounts, "alice_dl")
    bob = auth_client(app, accounts, "bob_dl")

    status = alice.get("/integrations/digilocker/status")
    assert status.status_code == 200
    assert status.json()["available"] is True
    assert status.json()["mode"] == "demo_sandbox"
    assert len(status.json()["catalog"]) == len(DEMO_ISSUED_CATALOG)

    uri = "in.maharashtra.revenue-INCER-2026-0042"
    consent = alice.post(
        "/integrations/digilocker/consents",
        json={"doctypes": ["income_certificate"], "confirmed": True},
    )
    assert consent.status_code == 200, consent.text
    cid = consent.json()["consent_id"]

    # Cross-account isolation: Bob cannot consume Alice's consent.
    assert bob.post("/integrations/digilocker/pull", json={"consent_id": cid, "uris": [uri], "confirmed": True}).status_code == 404

    # Scope violation: pulling a caste certificate when only income_certificate was consented fails.
    assert alice.post(
        "/integrations/digilocker/pull",
        json={"consent_id": cid, "uris": ["in.maharashtra.revenue-CASTE-2025-0199"], "confirmed": True},
    ).status_code == 422

    pulled = alice.post("/integrations/digilocker/pull", json={"consent_id": cid, "uris": [uri], "confirmed": True})
    assert pulled.status_code == 200, pulled.text
    imported = pulled.json()["imported"]
    assert len(imported) == 1
    doc = imported[0]
    assert doc["provenance"] == "digilocker_sandbox_verified"
    assert doc["suggested"]["attributes"]["district"] == "Satara"
    assert doc["suggested"]["attributes"]["annual_income_inr"] == 180000

    # Single-use consent replay is rejected.
    assert alice.post("/integrations/digilocker/pull", json={"consent_id": cid, "uris": [uri], "confirmed": True}).status_code == 409

    # PDF download includes explicit synthetic DigiLocker sandbox watermark.
    pdf = alice.get(f"/documents/{doc['id']}/download").content
    text = PdfReader(BytesIO(pdf)).pages[0].extract_text()
    assert "SYNTHETIC - DEMO ONLY (DigiLocker Sandbox)" in text
    assert "DL-MH-INC-2026-0042" in text

    # Fresh consent deduplicates already-imported DigiLocker document by reference.
    consent2 = alice.post("/integrations/digilocker/consents", json={"doctypes": ["income_certificate"], "confirmed": True}).json()
    pulled2 = alice.post("/integrations/digilocker/pull", json={"consent_id": consent2["consent_id"], "uris": [uri], "confirmed": True})
    assert pulled2.status_code == 200
    assert pulled2.json()["imported"][0]["id"] == doc["id"]
    assert len(alice.get("/documents").json()["documents"]) == 1

    # Expired consent cannot be pulled.
    consent3 = alice.post("/integrations/digilocker/consents", json={"doctypes": ["caste_certificate"], "confirmed": True}).json()
    clock[0] += 700
    assert alice.post("/integrations/digilocker/pull", json={"consent_id": consent3["consent_id"], "confirmed": True}).status_code == 409


def test_digilocker_cross_case_autofill_and_revocation(department):
    with_vault(department)
    client, goals, _, _, _, _ = department
    db = goals.store.database
    provider = DemoDigiLockerProvider(db)
    client.app.include_router(create_digilocker_router(provider, DocumentVault(goals.cases.store), Accounts(db)))

    consent = client.post("/integrations/digilocker/consents", json={"doctypes": ["income_certificate"], "confirmed": True}).json()
    pulled = client.post(
        "/integrations/digilocker/pull",
        json={"consent_id": consent["consent_id"], "uris": ["in.maharashtra.revenue-INCER-2026-0042"], "confirmed": True},
    ).json()
    doc = pulled["imported"][0]
    confirmed = client.post(
        f"/documents/{doc['id']}/confirm",
        json={"expected_revision": 1, "confirmed": True, **doc["suggested"]},
    ).json()
    assert confirmed["revision"] == 2

    income_case = client.post("/cases", json={"service_id": "mh-income-certificate", "goal": "Get income proof"}).json()["case"]
    scholarship_case = client.post("/cases", json={"service_id": "mh-mahadbt-scholarship", "goal": "Fund college"}).json()["case"]

    g1 = client.post(
        f"/documents/{doc['id']}/consents",
        json={"case_id": income_case["id"], "purpose": "case_autofill", "expected_revision": 2, "confirmed": True},
    )
    assert g1.status_code == 200, g1.text
    g2 = client.post(
        f"/documents/{doc['id']}/consents",
        json={"case_id": scholarship_case["id"], "purpose": "case_autofill", "expected_revision": 2, "confirmed": True},
    )
    assert g2.status_code == 200, g2.text

    c1 = client.get(f"/cases/{income_case['id']}").json()
    assert c1["facts"]["district"]["value"] == "Satara"
    assert c1["facts"]["district"]["origin"] == "digilocker_sandbox_verified"
    assert c1["facts"]["parent_guardian_annual_income"]["value"] == 180000
    assert c1["preparation"]["values"]["applicant_name"] == "Asha Demo"
    assert c1["preparation"]["field_provenance"]["applicant_name"]["origin"] == "digilocker_sandbox_verified"
    income_req = next(req for req in c1["readiness"]["requirements"] if req["id"] == "income")
    assert income_req["status"] == "reported_available"

    c2 = client.get(f"/cases/{scholarship_case['id']}").json()
    assert c2["facts"]["resident_state"]["value"] == "Maharashtra"
    assert c2["facts"]["parent_guardian_annual_income"]["value"] == 180000
    assert c2["preparation"]["values"]["applicant_name"] == "Asha Demo"
    tahsildar_req = next(req for req in c2["readiness"]["requirements"] if req["id"] == "tahsildar_income_certificate")
    assert tahsildar_req["status"] == "reported_available"

    # Manual draft edit updates provenance to preparation_entry and is preserved on consent revocation.
    edited = client.put(
        f"/cases/{scholarship_case['id']}/draft",
        json={"expected_revision": c2["revision"], "fields": {"applicant_name": "Asha Manual"}},
    ).json()
    assert edited["preparation"]["field_provenance"]["applicant_name"]["origin"] == "preparation_entry"

    # Revoking income case consent clears auto-filled facts, checklist link, and draft field.
    assert client.delete(f"/documents/{doc['id']}/consents/{g1.json()['id']}").status_code == 200
    c1_after = client.get(f"/cases/{income_case['id']}").json()
    assert "district" not in c1_after["facts"]
    assert "applicant_name" not in c1_after["preparation"]["values"]
    assert c1_after["documents"] == {}

    # Revoking scholarship case consent clears auto-filled facts/docs, while keeping manually edited applicant_name.
    assert client.delete(f"/documents/{doc['id']}/consents/{g2.json()['id']}").status_code == 200
    c2_after = client.get(f"/cases/{scholarship_case['id']}").json()
    assert "resident_state" not in c2_after["facts"]
    assert c2_after["preparation"]["values"]["applicant_name"] == "Asha Manual"
