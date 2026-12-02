import base64
import io
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from test_conversation_assistance import approve, install, turn
from test_department_sandbox import approval, command_path, decide, department
from test_document_vault import with_vault
from test_goals import workspace

from app.cases.fact_assistance import local_fact
from app.core.critical_values import date_value, money, period
from app.goals.live_discovery import official_candidates
from app.goals.models import GoalPlan
from app.goals.planning import validate_plan
from app.integrations.document_intelligence import analyse
from app.llm.gateway import ModelReply

ENROLMENT = ["College Enrolment Letter", "Course: B.Sc. Physics      Academic session: 2026-27",
             "Institution: Sahyadri Fictional College", "Name of student: Anika Rao", "Enrolment number: SSC-2026-042"]
INCOME = ["Fictional Income Statement", "Issued by: Example Revenue Office", "Financial year: 2025-26",
          "Applicant name: Anika Rao", "Annual household income: INR 1,80,000", "Dated: 12/06/2026"]
CERTIFICATE = ["Income Certificate", "Certificate number: REV-FICTION-42", "Date of issue: 2026-06-12",
               "Issuing authority: Fictional Revenue Office", "State: Maharashtra"]


def text_pdf(lines):
    output = io.BytesIO()
    pdf = Canvas(output)
    for index, line in enumerate(lines):
        pdf.drawString(48 + (index % 2) * 18, 750 - index * 31, line)
    pdf.save()
    return output.getvalue()


def scan(lines, format):
    output = io.BytesIO()
    image = Image.new("RGB", (1280, 700), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=36)
    for index, line in enumerate(lines):
        draw.text((55 + (index % 2) * 10, 45 + index * 94), line, font=font, fill="black")
    image.save(output, format=format)
    return output.getvalue()


@pytest.mark.parametrize(("content", "media", "kind", "method", "expected"), [
    (lambda: text_pdf(ENROLMENT), "application/pdf", "enrolment", "pdf_text",
     {"name": "Anika Rao", "institution": "Sahyadri Fictional College", "course": "B.Sc. Physics",
      "academic_year": "2026-27", "reference": "SSC-2026-042"}),
    (lambda: scan(INCOME, "PNG"), "image/png", "income", "ocr",
     {"name": "Anika Rao", "income_amount": 180000, "applicable_period": "2025-26", "document_date": "2026-06-12",
      "issuing_authority": "Example Revenue Office"}),
    (lambda: scan(CERTIFICATE, "PDF"), "application/pdf", "certificate", "ocr",
     {"reference": "REV-FICTION-42", "document_date": "2026-06-12", "issuing_authority": "Fictional Revenue Office",
      "jurisdiction": "Maharashtra"}),
])
def test_structured_document_fields_across_formats(content, media, kind, method, expected):
    analysis = analyse(media, content())
    assert analysis["type"] == kind
    assert {key: field["value"] for key, field in analysis["fields"].items()} == expected
    assert {field["method"] for field in analysis["fields"].values()} == {method}
    assert not analysis["missing"] and not analysis["ambiguous"] and not analysis["unreadable"]


def test_conflicting_invalid_and_unreadable_document_fields():
    analysis = analyse("application/pdf", text_pdf([*INCOME[:-1], "Annual income: INR 2,40,000", "Dated: 31/02/2026"]))
    assert analysis["ambiguous"] == ["income_amount"] and analysis["unreadable"] == ["document_date"]
    assert "income_amount" not in analysis["fields"]
    assert analyse("application/pdf", b"%PDF-1.7\ncorrupt file")["status"] == "unreadable"
    assert analyse("image/png", scan([], "PNG"))["status"] == "unreadable"


def test_vault_document_conflict_and_selective_reuse(department):
    with_vault(department)
    client, _, _, _, _, _ = department
    case = client.post("/cases", json={"service_id": "mh-mahadbt-scholarship", "goal": "Help with college fees"}).json()["case"]
    path = f"/cases/{case['id']}"
    response = client.put(path + "/facts", json={"field": "parent_guardian_annual_income", "value": 240000,
                                                       "confirmed": True, "expected_revision": case["revision"]})
    assert response.status_code == 200, response.text
    uploaded = client.post("/documents", json={"media": "application/pdf", "content": base64.b64encode(text_pdf(INCOME)).decode()})
    assert uploaded.status_code == 200, uploaded.text
    doc = f"/documents/{uploaded.json()['id']}"
    assert uploaded.json()["kind"] is None
    fields = {key: str(item["value"]) for key, item in uploaded.json()["analysis"]["fields"].items()}
    assert client.post(doc + "/confirm", json={"expected_revision": 1, "confirmed": True,
                                              "title": "Fictional income statement", "fields": fields}).status_code == 200
    compared = client.get(doc + "/case-review/" + case["id"]).json()
    conflict, = compared["conflicts"]
    assert (conflict["field"], conflict["document_value"], conflict["case_value"]) == ("income_amount", 180000, 240000)
    permission = {"expected_revision": 2, "confirmed": True, "case_id": case["id"], "purpose": "case_income_proof"}
    assert client.post(doc + "/consents", json={**permission, "fields": ["income_amount"]}).status_code == 409
    granted = client.post(doc + "/consents", json={**permission, "fields": ["name"]})
    assert granted.status_code == 200, granted.text
    for_case = "/documents/for-case/" + case["id"]
    assert client.get(for_case).json()["draft_suggestions"] == {"applicant_name": "Anika Rao"}
    assert client.get(path).json()["facts"]["parent_guardian_annual_income"]["value"] == 240000
    assert client.delete(doc + "/consents/" + granted.json()["id"]).status_code == 200
    assert client.get(for_case).json()["draft_suggestions"] == {}


def test_two_services_on_one_page_and_one_service_on_multiple_pages():
    sources = [{"number": number, "url": url, "title": "Official publication", "retrieved_at": "2026-12-02"}
               for number, url in enumerate(["https://example.gov.in/schemes", "https://example.gov.in/details", "https://example.com/"], 1)]
    def block(text, numbers):
        return {"text": text, "citation_numbers": numbers}

    result = {"citations": sources, "answer_blocks": [
        block("SERVICE: College Travel Grant Scheme | AUTHORITY: State Education Department | JURISDICTION: Maharashtra | PURPOSE: Transit support", [1]),
        block("SERVICE: College Travel Grant | JURISDICTION: Maharashtra | DOCUMENTS: Student ID | ROUTE: College office", [2]),
        block("SERVICE: Food Support Card | JURISDICTION: Maharashtra | MISSING: District", [1]),
        block("SERVICE: Unsupported third service", [3]),
    ]}
    first, second = official_candidates(result, [])
    assert first["urls"] == [sources[0]["url"], sources[1]["url"]]
    assert first["documents"] == "Student ID" and first["route"] == "College office"
    assert second["urls"] == [sources[0]["url"]] and second["missing"] == "District"
    assert first["match_status"] == "potential_service" and first["capabilities"] == {"official_handoff": True}
    assert official_candidates(result, [first, second]) == []
    guidance, = official_candidates({"citations": sources, "answer_blocks": [block("Contact the department office.", [1])]}, [])
    assert guidance["match_status"] == "guidance_only"


@pytest.mark.parametrize(("amount", "year", "issued"), [
    ("INR 1.8 lakh", "Academic year 2026 to 2027", "twelve June two thousand twenty six"),
    ("एक लाख अस्सी हजार रुपये", "शैक्षणिक वर्ष दो हज़ार छब्बीस सत्ताईस है", "१२ जून २०२६"),
    ("एक लाख ऐंशी हजार रुपये", "शैक्षणिक वर्ष दोन हजार सव्वीस सत्तावीस आहे", "बारा जून २०२६"),
    ("ಒಂದು ಲಕ್ಷ ಎಂಬತ್ತು ಸಾವಿರ ರೂಪಾಯಿ", "ಶೈಕ್ಷಣಿಕ ವರ್ಷ ಎರಡು ಸಾವಿರ ಇಪ್ಪತ್ತಾರು ಇಪ್ಪತ್ತೇಳು", "೧೨ ಜೂನ್ ೨೦೨೬"),
    ("₹१,८०,०००", "academic year ೨೦೨೬–೨೭", "१२/०६/२०२६"),
])
def test_equivalent_amount_year_and_date_normalization(amount, year, issued):
    assert money(amount) == 180000
    assert local_fact("parent_guardian_annual_income", amount) == 180000
    assert period(year) == "2026-27"
    assert date_value(issued) == "2026-06-12"
    assert money("one crore two lakh") == 10200000
    assert money("₹1,25,000 or ₹1,80,000") is None and date_value("31/02/2026") is None


def test_r10_recorded_transcripts_replay_to_confirmable_case_values():
    ledger = Path(__file__).resolve().parents[2] / "experiments/results/stage6-r10-1/results.jsonl"
    records = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert {item["locale"]: (local_fact("academic_year", item["text"]), local_fact("parent_guardian_annual_income", item["text"]))
            for item in records if item.get("operation") == "transcription" and "comparison" in item} == {
                "en": ("2026-27", 125000), "hi": ("2026-27", 125000), "mr": ("2026-27", 125000), "kn": (None, None)
            }


def test_case_pdf_contains_owner_scoped_working_draft(workspace):
    client, _, _ = workspace
    created = client.post("/cases", json={"service_id": "mh-income-certificate", "goal": "A readable <preparation> for Satara"})
    assert created.status_code in {200, 201}, created.text
    path = f"/cases/{created.json()['case']['id']}/packet"
    assert client.get(path).status_code == 409
    response = client.get(path + ".pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    pdf = PdfReader(io.BytesIO(response.content))
    message = "\n".join(page.extract_text() for page in pdf.pages)
    for text in ["Working draft", "Citizen objective", "A readable <preparation> for Satara", "Official handoff", "Outstanding information"]:
        assert text in message
    assert any(page.get("/Annots") for page in pdf.pages)
    client.post("/auth/logout")
    client.post("/auth/register", json={"username": "unrelated-pdf-citizen", "password": "fictional-private-password"})
    assert client.get(path + ".pdf").status_code == 404


def test_model_steps_survive_conversational_approval(workspace):
    client, goals, _ = workspace
    model = Mock()
    service = "mh-mahadbt-scholarship"
    model.respond.return_value = ModelReply([], text=json.dumps({"tasks": [
        {"key": "case", "candidate": service, "kind": "open_case", "depends_on": []},
        {"key": "facts", "candidate": service, "kind": "clarify_information", "depends_on": ["case"]},
        {"key": "review", "candidate": service, "kind": "review_packet", "depends_on": ["case", "facts"]},
        {"key": "portal", "candidate": service, "kind": "handoff", "depends_on": ["review"]},
    ]}))
    goals.planner_gateway = lambda: model
    install(client, goals)
    proposal = turn(client, "I need help with college fees in Maharashtra", use_live=True)
    assert proposal["planning_mode"] == "model_assisted"
    current = approve(client, proposal, [service]).json()["goal"]
    assert current["planning_mode"] == "model_assisted"
    tasks = {task["key"]: task for task in current["tasks"]}
    assert tasks["facts"]["status"] == "waiting_for_information"
    assert tasks["review"]["status"] == "waiting_for_dependency"
    assert model.respond.call_count == 1


def test_live_discovery_clarification_preserves_the_objective(workspace):
    client, goals, _ = workspace
    search = Mock()
    source = "https://example.gov.in/fisheries"
    body = "ANSWER\nSERVICE: Fishing Licence | AUTHORITY: Fisheries Department | JURISDICTION: Goa | MISSING: Vessel type"
    search.side_effect = [
        ModelReply([{"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": "CLARIFY\nIs the licence for recreational or commercial fishing?"}]}]),
        ModelReply([{"type": "web_search_call", "status": "completed", "action": {"sources": [{"url": source}]}},
                    {"type": "message", "role": "assistant", "content": [
                        {"type": "output_text", "text": body, "annotations": [
                            {"type": "url_citation", "url": source, "title": "Fisheries Office", "start_index": 8, "end_index": 31}]}]}]),
    ]
    goals.official_search = search
    install(client, goals)
    reply = turn(client, "I need help finding a fishing licence in Goa", use_live=True)
    assert reply["context"]["awaiting"] == "official_requirement"
    proposal = turn(client, "Commercial fishing", use_live=True, **reply["context"])
    candidate, = proposal["candidates"]
    assert candidate["title"] == "Fishing Licence" and candidate["missing"] == "Vessel type"
    question = json.loads(search.call_args.args[0])["question"]
    assert "in Goa" in question and "Commercial fishing" in question
    current = approve(client, proposal, [candidate["id"]]).json()
    assert [task["kind"] for task in current["goal"]["tasks"]] == ["handoff"]


def test_new_case_fact_changes_the_goal_task_status(workspace):
    client, goals, _ = workspace
    install(client, goals)
    proposal = turn(client, "I need a Maharashtra income certificate")
    service = "mh-income-certificate"
    current = approve(client, proposal, [service]).json()
    def states(goal):
        return {task["kind"]: task["status"] for task in goal["tasks"]}

    assert states(current["goal"])["clarify_information"] == "waiting_for_information"
    case_url = f"/cases/{current['case_id']}"
    response = client.put(case_url + "/facts", json={"expected_revision": current["revision"], "field": "district",
                                                   "value": "Mumbai City", "confirmed": True})
    assert response.status_code == 200, response.text
    updated = client.get(f"/goals/{current['goal']['id']}").json()
    assert states(updated)["clarify_information"] == "completed"
    assert states(updated)["confirm_documents"] == "waiting_for_document_review"


def test_cross_service_graph_requires_configured_prerequisite():
    caps = {"guided_case": True, "document_requirements": True}
    candidates = [{"id": "enrolment", "title": "Fictional enrolment", "urls": [], "capabilities": caps,
                   "verified_prerequisites": ["prerequisite"]},
                  {"id": "prerequisite", "title": "Fictional prior service", "urls": [], "capabilities": caps}]
    plan = GoalPlan.model_validate({"tasks": [
        {"key": "case", "candidate": "enrolment", "kind": "open_case", "depends_on": []},
        {"key": "prior", "candidate": "prerequisite", "kind": "open_case", "depends_on": []},
        {"key": "verify", "candidate": "prerequisite", "kind": "verify_prerequisite", "depends_on": ["prior"]},
        {"key": "documents", "candidate": "enrolment", "kind": "confirm_documents", "depends_on": ["case", "verify"]},
    ]})
    assert [task["key"] for task in validate_plan(plan, candidates)].index("verify") < 3
    candidates[0].pop("verified_prerequisites")
    with pytest.raises(ValueError, match="configured prerequisite"):
        validate_plan(plan, candidates)


def test_goal_prepares_correction_and_reuses_a_completed_prerequisite(department):
    with_vault(department)
    client, goals, simulation, _, officer, _ = department
    install(client, goals)
    service = "mh-mahadbt-scholarship"
    objective = "I need help with college fees in Maharashtra"
    proposal = turn(client, objective)
    assert proposal["reusable_revenue"] is None
    initial = approve(client, proposal, [service], simulate=True).json()
    path = f"/assist/goals/{initial['goal']['id']}"
    revenue_id = initial["case_id"]
    base = f"/sandbox/cases/{revenue_id}"

    def share(document, case_id, purpose):
        url = f"/documents/{document['id']}"
        confirmed = client.post(url + "/confirm", json={"expected_revision": document["revision"], "confirmed": True, **document["suggested"]})
        assert confirmed.status_code == 200, confirmed.text
        grant = client.post(url + "/consents", json={"expected_revision": confirmed.json()["revision"], "confirmed": True,
                                                     "case_id": case_id, "purpose": purpose})
        assert grant.status_code == 200, grant.text

    share(client.post("/documents/samples/original").json(), revenue_id, "income_proof")
    assert client.get(path).json()["step"]["title"] == "Review the simulated packet"
    state = client.get(base).json()
    assert state["intent"]["state"] == "reviewed" and not state["receipts"]
    sent = client.post(command_path(base, state["intent"]), json=approval(state["intent"])).json()
    assert decide(officer, sent["latest"], "request_correction").status_code == 200
    simulation.sync_batch(0)
    replacement = client.post("/documents/samples/replacement").json()
    assert client.get(path).json()["suggested_documents"][0]["id"] == replacement["id"]
    share(replacement, revenue_id, "income_proof")
    client.get(path)
    state = client.get(base).json()
    assert state["intent"]["packet"]["income_proof"] == "replacement_fixture" and len(state["receipts"]) == 1
    fixed = client.post(command_path(base, state["intent"]), json=approval(state["intent"])).json()
    assert decide(officer, fixed["latest"], "approve").status_code == 200
    simulation.sync_batch(0)
    client.get(path)
    document, = [doc for doc in client.get("/documents").json()["documents"] if doc["provenance"] == "simulated_provider"]
    renewed = turn(client, objective)
    assert renewed["reusable_revenue"] is None  # The citizen must first confirm the issued document.
    url = f"/documents/{document['id']}"
    assert client.post(url + "/confirm", json={"expected_revision": document["revision"], "confirmed": True,
                                              **document["suggested"]}).status_code == 200
    renewal = turn(client, objective)
    assert renewal["reusable_revenue"]["case_id"] == revenue_id
    reused = approve(client, renewal, [service], simulate=True, reuse_revenue=True)
    assert reused.status_code == 200, reused.text
    assert len(client.get("/cases").json()["cases"]) == 3
    next_goal = reused.json()
    education_id = next_goal["case_id"]
    assert education_id != revenue_id and client.get(f"/sandbox/cases/{education_id}").json()["shared_documents"] == []
    share(client.post("/documents/samples/enrolment").json(), education_id, "enrolment")
    refreshed = next(doc for doc in client.get("/documents").json()["documents"] if doc["id"] == document["id"])
    share(refreshed, education_id, "revenue_certificate")
    client.get(f"/assist/goals/{next_goal['goal']['id']}")
    education = client.get(f"/sandbox/cases/{education_id}").json()
    assert education["intent"]["packet"]["certificate"] == document["suggested"]["reference"]
    assert education["intent"]["state"] == "reviewed" and education["receipts"] == []
