import base64
from io import BytesIO

from pypdf import PdfReader

from test_department_sandbox import approval, command_path, decide, department, income_case
from test_goals import confirm, save, workspace

from app.core.accounts import Accounts
from app.integrations.document_vault import DocumentVault, FIXTURES, create_vault_router


def with_vault(department):
    client, goals, sandbox, _, _, _ = department
    vault = DocumentVault(goals.cases.store)
    sandbox.vault = vault
    client.app.include_router(create_vault_router(vault, Accounts(goals.store.database), sandbox))
    return vault


def test_vault_only_reuses_confirmed_owned_fields_and_revocation_invalidates_approval(department):
    vault = with_vault(department)
    client, goals, sandbox, _, officer, other = department
    _, base = income_case(client)
    case_id = base.rsplit("/", 1)[1]
    sample = client.post("/documents/samples/original")
    assert sample.status_code == 200, sample.text
    document = sample.json()
    path = f"/documents/{document['id']}"
    permission = {"expected_revision": 1, "confirmed": True, "purpose": "income_proof", "case_id": case_id}
    assert client.post(path + "/consents", json=permission).status_code == 409
    assert other.get(path + "/download").status_code == 404
    assert other.delete(path).status_code == 404
    download = client.get(path + "/download")
    assert download.status_code == 200
    assert "SYNTHETIC - DEMO ONLY" in PdfReader(BytesIO(download.content)).pages[0].extract_text()
    payload = {"expected_revision": 1, "confirmed": True, **document["suggested"]}
    assert client.post(path + "/confirm", json=payload).status_code == 200
    assert client.post(path + "/confirm", json=payload).status_code == 409
    permission["expected_revision"] = 2
    grant = client.post(path + "/consents", json=permission).json()["id"]
    assert client.post(path + "/consents", json=permission).json()["id"] == grant
    request = {"expected_revision": 1, "grants": [grant]}
    preview = client.post(base + "/review", json=request).json()
    assert client.delete(path + "/consents/" + grant).status_code == 200
    assert client.post(command_path(base, preview), json=approval(preview)).status_code == 409
    assert officer.get("/sandbox/officer").json()["applications"] == []
    assert client.post(base + "/review", json=request).status_code == 409
    assert client.get(base).json()["shared_documents"] == []
    restarted = DocumentVault(goals.cases.store)
    assert restarted.database.db_path == vault.database.db_path
    sandbox.vault = restarted
    assert client.get("/documents").json()["documents"][0]["confirmed"] == document["suggested"]
    assert client.delete(path).status_code == 200
    assert client.get(path + "/download").status_code == 404


def test_pdf_and_image_uploads_keep_provenance_and_manual_review(department):
    with_vault(department)
    client, _, _, _, _, _ = department
    for kind, (title, reference) in FIXTURES.items():
        sample = client.post("/documents/samples/" + kind).json()
        content = client.get(f"/documents/{sample['id']}/download").content
        result = client.post("/documents", json={"media": "application/pdf", "content": base64.b64encode(content).decode()})
        assert result.status_code == 200, result.text
        assert result.json()["suggested"] == sample["suggested"] == {"title": title, "reference": reference}
    # One-pixel fixture PNG. A local image remains available for manual review.
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMBA3n8H1sAAAAASUVORK5CYII="
    image = client.post("/documents", json={"media": "image/png", "content": png}).json()
    assert image["provenance"] == "uploaded_synthetic_unverified" and image["suggested"] == {}
    assert client.get(f"/documents/{image['id']}/download").content == base64.b64decode(png)
    assert client.post("/documents", json={"media": "application/pdf", "content": png}).status_code == 422


def test_goal_adds_prerequisite_and_reopens_revenue_task_on_correction(department):
    with_vault(department)
    client, _, sandbox, _, officer, _ = department
    goal = save(client, "I need Maharashtra post-matric scholarship support")
    path = f"/goals/{goal['id']}"
    goal = client.post(path + "/sandbox", json={"confirmed": True, "expected_revision": goal["revision"]}).json()
    existing = {task["key"] for task in goal["tasks"]}
    assert {dependency for task in goal["tasks"] for dependency in task["depends_on"]} <= existing
    revenue = "mh-income-certificate"
    education = "mh-mahadbt-scholarship"
    def task(record, service, kind):
        return next(item for item in record["tasks"] if item["kind"] == kind and item["candidate"] == service)

    goal = confirm(client, goal, task(goal, revenue, "open_case")).json()
    base = f"/sandbox/cases/{task(goal, revenue, 'open_case')['case_id']}"
    assert task(goal, education, "sandbox_preparation")["status"] == "waiting_for_dependency"
    assert task(goal, revenue, "sandbox_preparation")["status"] == "sandbox_documents_needed"

    def share(kind):
        doc = client.post(f"/documents/samples/{kind}").json()
        doc_path = f"/documents/{doc['id']}"
        assert client.post(doc_path + "/confirm", json={"expected_revision": 1, "confirmed": True, **doc["suggested"]}).status_code == 200
        response = client.post(doc_path + "/consents", json={"expected_revision": 2, "confirmed": True,
                               "purpose": "income_proof", "case_id": base.rsplit("/", 1)[1]})
        assert response.status_code == 200, response.text
        return response.json()["id"]

    original = share("original")
    assert task(client.get(path).json(), revenue, "sandbox_preparation")["status"] == "sandbox_review_needed"
    preview = client.post(base + "/review", json={"expected_revision": 1, "grants": [original]}).json()
    submitted = client.post(command_path(base, preview), json=approval(preview)).json()
    assert decide(officer, submitted["latest"], "request_correction").status_code == 200
    sandbox.sync_batch(0)
    goal = client.get(path).json()
    assert task(goal, revenue, "sandbox_preparation")["status"] == "replacement_needed"
    replacement = share("replacement")
    preview = client.post(base + "/review", json={"expected_revision": 1, "grants": [replacement]}).json()
    paused = client.post(path + "/state", json={"action": "pause", "expected_revision": client.get(path).json()["revision"]}).json()
    assert client.post(command_path(base, preview), json=approval(preview)).status_code == 409
    assert officer.get("/sandbox/officer").json()["applications"] == []
    assert client.post(path + "/state", json={"action": "resume", "expected_revision": paused["revision"]}).status_code == 200
    result = client.post(command_path(base, preview), json=approval(preview))
    assert result.status_code == 200, result.text
    assert decide(officer, result.json()["latest"], "approve").status_code == 200
    sandbox.sync_batch(0)
    issued = client.post("/documents/issued/" + base.rsplit("/", 1)[1])
    assert issued.status_code == 200 and issued.json()["provenance"] == "simulated_provider"


def test_structured_attributes_and_inline_preview(department):
    with_vault(department)
    client, _, _, _, _, _ = department
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMBA3n8H1sAAAAASUVORK5CYII="
    doc = client.post("/documents", json={"media": "image/png", "content": png}).json()
    inline = client.get(f"/documents/{doc['id']}/download?inline=true")
    assert inline.status_code == 200
    assert inline.headers["content-disposition"].startswith("inline;")
    confirmed = client.post(
        f"/documents/{doc['id']}/confirm",
        json={
            "expected_revision": 1,
            "confirmed": True,
            "title": "Satara Income Certificate",
            "reference": "INC-2026-0042",
            "attributes": {
                "document_type": "income_certificate",
                "holder_name": "Asha Demo",
                "state": "Maharashtra",
                "district": "Satara",
                "annual_income_inr": 180000,
                "issue_date": "2026-10-15",
                "issuing_authority": "Tahsildar Satara",
            },
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmed"]["attributes"]["district"] == "Satara"
    assert confirmed.json()["confirmed"]["attributes"]["annual_income_inr"] == 180000
