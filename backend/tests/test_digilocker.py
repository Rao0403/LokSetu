from io import BytesIO
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
