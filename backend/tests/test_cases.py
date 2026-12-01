from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path
from sqlite3 import OperationalError
from types import SimpleNamespace
from time import monotonic
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cases.api import create_case_router
from app.cases.models import CreateCase, DraftUpdate, FactUpdate
from app.cases.service import CaseService
from app.cases.store import CaseNotFound, CaseStore
from app.cases.tools import case_tools
from app.cases.tracking import ProviderStatus, TrackingUnavailable
from app.core.accounts import Accounts, COOKIE, Credentials, create_account_router
from app.core.tool_executor import ToolRejected
from app.db.sqlite import LokSetuStore
from app.evidence.models import now_utc
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import ModelReply, ProviderUnavailable, QuerySettings, ScriptedGateway
from app.orchestrator.case_supervisor import plan_case
from app.query.api import create_query_router
from app.query.workflow import QueryWorkflow
from app.retrieval.evidence import EvidenceCorpus, load_scope


class CaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = LokSetuStore(Path(self.temp.name) / "cases.sqlite3")
        self.evidence = EvidenceStore(self.db)
        self.registry = load_registry()
        bundle = load_publication(DEFAULT_PUBLICATION, self.registry, DEFAULT_REGISTRY.read_bytes())
        seed_publication(self.evidence, bundle)
        for document in bundle.documents:
            self.evidence.record_check(document.source_id, last_success_at=now_utc().isoformat())
        self.corpus = EvidenceCorpus(self.evidence, self.registry, load_scope())
        self.service = CaseService(CaseStore(self.db), self.corpus)
        app = FastAPI()
        app.include_router(create_case_router(self.service))
        self.client = TestClient(app)
        created = self.client.post("/cases", json={"service_id": "mh-mahadbt-scholarship", "goal": "Prepare a scholarship application"}).json()
        self.case = created["case"]
        self.token = created["access_token"]
        self.headers = {"X-Case-Token": self.token}
        self.base = "/cases/" + self.case["id"]

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def fact(self, field, value, confirmed=True):
        self.case = self.service.update_fact(self.case["id"], self.token, FactUpdate(
            expected_revision=self.case["revision"], field=field, value=value, confirmed=confirmed))
        return self.case

    def propose(self, field, reply, **options):
        return self.client.post(self.base + "/fact-assistance/propose", headers=self.headers,
                                json={"expected_revision": self.case["revision"], "field": field, "reply": reply, **options})

    def decide(self, proposal_id, decision, **options):
        return self.client.post(self.base + "/fact-assistance/decide", headers=self.headers,
                                json={"expected_revision": self.case["revision"], "proposal_id": proposal_id, "decision": decision, **options})

    def account_app(self):
        accounts = Accounts(self.db)
        runtime = SimpleNamespace(corpus=self.corpus, get_workflow=lambda: SimpleNamespace(
            run=lambda request, **_: {"session_id": request.session_id, "answer": "Fictional response",
                                       "status": "clarification", "citations": []}))
        app = FastAPI()
        app.include_router(create_account_router(accounts))
        app.include_router(create_case_router(self.service, accounts=accounts))
        app.include_router(create_query_router(runtime, self.service, accounts=accounts))
        return app, accounts

    def test_owner_has_exclusive_access_and_browser_keys_are_consumed(self):
        app, _ = self.account_app()
        password = "made-up-test-passphrase"
        with TestClient(app, base_url="http://localhost") as owner, TestClient(app, base_url="http://localhost") as other:
            self.assertEqual(owner.get(self.base, headers=self.headers).status_code, 401)
            created = owner.post("/auth/register", json={"username": "citizen-owner", "password": password})
            self.assertEqual(created.status_code, 201)
            self.assertIn("HttpOnly", created.headers["set-cookie"])
            self.assertIn("SameSite=strict", created.headers["set-cookie"])
            self.assertEqual(owner.get(self.base, headers=self.headers).status_code, 404)
            self.assertEqual(owner.post(self.base + "/claim", headers={**self.headers, "Origin": "https://example.invalid"}).status_code, 403)
            claimed = owner.post(self.base + "/claim", headers=self.headers)
            self.assertEqual(claimed.status_code, 200)
            self.assertEqual(claimed.json()["events"][-1]["kind"], "case_claimed")
            self.assertEqual(owner.post(self.base + "/claim", headers=self.headers).json()["revision"], claimed.json()["revision"])
            with self.assertRaises(CaseNotFound):
                self.service.get(self.case["id"], self.token)
            self.assertEqual(other.post("/auth/register", json={"username": "citizen-other", "password": password}).status_code, 201)
            self.assertEqual(other.get("/cases").json()["cases"], [])
            for suffix in ("", "/plan", "/packet", "/export"):
                self.assertEqual(other.get(self.base + suffix, headers=self.headers).status_code, 404)
            self.assertEqual(other.request("DELETE", self.base, json={"expected_revision": claimed.json()["revision"],
                                                                     "confirmed": True}).status_code, 404)
            self.assertEqual(other.post(self.base + "/claim", headers=self.headers).status_code, 404)
            child = owner.post(self.base + "/prerequisites/income-certificate",
                               json={"expected_revision": claimed.json()["revision"]}).json()["prerequisite"]
            self.assertNotIn("access_token", child)
            self.assertEqual(len(owner.get("/cases").json()["cases"]), 2)
            self.assertEqual(other.get("/cases/" + child["case"]["id"]).status_code, 404)

            standalone = owner.post("/query", json={"message": "Test enquiry"}).json()
            self.assertIn("session_id", standalone)
            self.assertEqual(other.post("/query", json={"message": "Continue", "session_id": standalone["session_id"]}).status_code, 404)
            self.assertEqual(owner.post("/query", json={"message": "Continue", "session_id": standalone["session_id"]}).status_code, 200)
            self.assertEqual(other.post("/query", json={"message": "Continue", "case_id": self.case["id"]}).status_code, 404)
            self.assertEqual(owner.post("/query", json={"message": "Continue", "case_id": self.case["id"]}).status_code, 200)
            old_cookie = owner.cookies.get(COOKIE)
            self.assertEqual(owner.post("/auth/logout").status_code, 200)
            self.assertEqual(owner.get(self.base, headers={"Cookie": COOKIE + "=" + old_cookie}).status_code, 401)
            self.assertEqual(owner.post("/auth/login", json={"username": "citizen-owner", "password": password}).status_code, 200)
            self.assertEqual(owner.get(self.base).status_code, 200)

    def test_pm_kisan_case_confirmation_preparation_and_withdrawal(self):
        app, _ = self.account_app()
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/auth/register", json={"username": "farmer-test", "password": "fictional-farmer-password"})
            case = client.post("/cases", json={"service_id": "central-pm-kisan", "goal": "Check farmer income support"}).json()["case"]
            path = "/cases/" + case["id"]
            field = "family_holds_cultivable_land"
            self.assertEqual(case["fact_assistance"]["question"]["field"], field)
            self.assertEqual(case["eligibility"]["status"], "needs_information")
            self.assertEqual(case["eligibility"]["applicability"]["scheme_period"], "2026-27 to 2030-31")
            proposal = client.post(path + "/fact-assistance/propose", json={
                "expected_revision": case["revision"], "field": field, "reply": "Yes"}).json()["case"]
            self.assertEqual(proposal["eligibility"]["status"], "needs_information")
            case = client.post(path + "/fact-assistance/decide", json={"expected_revision": proposal["revision"],
                "proposal_id": proposal["fact_assistance"]["proposal"]["id"], "decision": "confirm"}).json()
            self.assertEqual(case["eligibility"]["status"], "published_conditions_met")
            case = client.put(path + "/facts", json={"expected_revision": case["revision"], "field": field, "value": False, "confirmed": True}).json()
            self.assertEqual(case["eligibility"]["status"], "conditions_not_met")
            self.assertEqual({item["scope"] for item in case["readiness"]["requirements"]}, {"verification_step"})
            self.assertEqual(len(case["readiness"]["requirements"]), 3)
            self.assertEqual(case["preparation"]["handoff"]["links"][0]["url"], "https://pmkisan.gov.in/")
            self.assertEqual(client.put(path + "/draft", json={"expected_revision": case["revision"],
                "fields": {"registration_or_verification_step": "Fictional bank account reference"}}).status_code, 422)
            case = client.put(path + "/draft", json={"expected_revision": case["revision"],
                "fields": {"registration_or_verification_step": "Complete e-KYC"}}).json()
            case = client.post(path + "/draft/review", json={"expected_revision": case["revision"], "confirmed": True}).json()
            self.assertTrue(case["preparation"]["review_valid"])
            self.assertFalse(client.get(path + "/packet").json()["submitted_to_government"])

            self.evidence.record_check("pib-pm-kisan-verification", error="Synthetic withdrawal")
            case = client.get(path).json()
            self.assertEqual(case["eligibility"]["status"], "official_verification_required")
            self.assertTrue(all(item["status"] == "needs_evidence_review" for item in case["readiness"]["requirements"]))
            self.assertEqual(client.get(path + "/packet").status_code, 409)
            self.assertIsNotNone(client.get("/cases").json()["cases"][0]["notice"])

    def test_caste_certificate_uses_scoped_alternatives_and_requires_official_verification(self):
        created = self.client.post("/cases", json={"service_id": "mh-caste-certificate", "goal": "Prepare my Maharashtra certificate"}).json()
        case = created["case"]
        headers, path = {"X-Case-Token": created["access_token"]}, "/cases/" + case["id"]
        self.assertEqual(case["eligibility"]["status"], "not_assessed")
        requirements = case["readiness"]["requirements"]
        self.assertEqual([item["id"] for item in requirements], ["identity", "address", "supporting"])
        self.assertTrue(all(item["evidence"]["source_id"] == "maharashtra-caste-portal" for item in requirements))
        self.assertEqual(self.client.put(path + "/documents", headers=headers, json={
            "expected_revision": case["revision"], "document_type": "tahsildar_income_certificate", "available": True}).status_code, 422)
        for document in ("passport", "electricity_bill", "school_leaving_certificate"):
            case = self.client.put(path + "/documents", headers=headers, json={
                "expected_revision": case["revision"], "document_type": document, "available": True}).json()
        self.assertEqual(case["readiness"]["status"], "listed_items_reported")
        self.assertFalse(case["readiness"]["ready_for_submission"])
        self.assertEqual(case["preparation"]["handoff"]["links"][0]["url"].split("=")[-1], "1289")
        case = self.client.put(path + "/draft", headers=headers, json={"expected_revision": case["revision"],
            "fields": {"document_preparation_step": "Compare proofs with the portal"}}).json()
        reviewed = self.client.post(path + "/draft/review", headers=headers, json={
            "expected_revision": case["revision"], "expected_input_sha256": case["preparation"]["input_sha256"], "confirmed": True}).json()
        self.assertTrue(reviewed["preparation"]["review_valid"])
        self.evidence.record_check("maharashtra-caste-portal", error="Synthetic withdrawal")
        refreshed = self.client.get(path, headers=headers).json()
        self.assertTrue(all(item["status"] == "needs_evidence_review" for item in refreshed["readiness"]["requirements"]))
        self.assertEqual(self.client.get(path + "/packet", headers=headers).status_code, 409)

    def test_karnataka_certificate_cases_scope_preparation_to_confirmed_district(self):
        for kind, document in (("income", "salary_slip"), ("caste", "ka_caste_self_declaration")):
            with self.subTest(kind=kind):
                created = self.client.post("/cases", json={"service_id": f"ka-{kind}-certificate", "goal": "Prepare a certificate"}).json()
                case = created["case"]
                headers, path = {"X-Case-Token": created["access_token"]}, "/cases/" + case["id"]
                self.assertFalse(case["readiness"]["requirements"])
                self.assertEqual(case["fact_assistance"]["question"]["field"], "district")
                proposed = self.client.post(path + "/fact-assistance/propose", headers=headers, json={
                    "expected_revision": case["revision"], "field": "district", "reply": "Tumkur"}).json()["case"]
                self.assertFalse(proposed["readiness"]["requirements"])
                case = self.client.post(path + "/fact-assistance/decide", headers=headers, json={
                    "expected_revision": proposed["revision"], "proposal_id": proposed["fact_assistance"]["proposal"]["id"], "decision": "confirm"}).json()
                self.assertTrue(all(item["evidence"]["source_id"] == f"tumakuru-{kind}" for item in case["readiness"]["requirements"]))
                self.assertEqual(case["preparation"]["case_fields"][0]["value"], "Tumakuru")
                case = self.client.put(path + "/documents", headers=headers, json={
                    "expected_revision": case["revision"], "document_type": document, "available": True}).json()
                self.assertTrue(case["documents"][document]["available"])
                case = self.client.put(path + "/draft", headers=headers, json={"expected_revision": case["revision"],
                    "fields": {"document_preparation_step": "Confirm my district checklist"}}).json()
                case = self.client.post(path + "/draft/review", headers=headers, json={
                    "expected_revision": case["revision"], "expected_input_sha256": case["preparation"]["input_sha256"], "confirmed": True}).json()
                self.assertTrue(case["preparation"]["review_valid"])
                revised = self.client.put(path + "/facts", headers=headers, json={"expected_revision": case["revision"],
                    "field": "district", "value": "Udupi", "confirmed": True}).json()
                self.assertFalse(revised["readiness"]["requirements"])
                self.assertIn("Udupi", revised["readiness"]["scope"])
                self.assertEqual(revised["eligibility"]["status"], "not_assessed")
                self.assertEqual(revised["preparation"]["handoff"]["links"][0]["url"], "https://nadakacheri.karnataka.gov.in/ajsk")
                self.assertEqual(self.client.get(path + "/packet", headers=headers).status_code, 409)

    def test_role_and_auth_validation_do_not_expose_citizen_records_or_passwords(self):
        app, accounts = self.account_app()
        password = "made-up-admin-passphrase"
        accounts.register(Credentials(username="test-admin", password=password), role="admin")
        with TestClient(app, base_url="https://testserver") as client:
            denied = client.post("/auth/register", json={"username": "wrong-input", "password": "short-secret", "role": "admin"})
            self.assertEqual(denied.status_code, 422)
            self.assertNotIn("short-secret", denied.text)
            logged_in = client.post("/auth/login", json={"username": "test-admin", "password": password})
            self.assertEqual(logged_in.status_code, 200)
            self.assertIn("Secure", logged_in.headers["set-cookie"])
            self.assertEqual(client.get("/auth/admin/overview").json(), {"citizen_accounts": 0})
            self.assertEqual(client.get("/cases").status_code, 403)
            self.assertEqual(client.get(self.base, headers=self.headers).status_code, 403)

    def test_case_export_and_deletion_remove_owned_data_and_prevent_late_writes(self):
        app, _ = self.account_app()
        QueryWorkflow(self.db, self.corpus, None, ScriptedGateway(deque()), QuerySettings())
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/auth/register", json={"username": "privacy-owner", "password": "fictional-privacy-password"})
            parent = client.post(self.base + "/claim", headers=self.headers).json()
            result = client.post(self.base + "/prerequisites/income-certificate",
                                 json={"expected_revision": parent["revision"]}).json()
            child = result["prerequisite"]["case"]
            child_path = "/cases/" + child["id"]
            session_id = child["query_session_id"]
            child = client.put(child_path + "/draft", json={"expected_revision": child["revision"],
                                  "fields": {"applicant_name": "Fictional Citizen"}}).json()
            self.db.log_audit(session_id, "query_started", {}, case_id=child["id"])
            self.db.log_query_turn(session_id, "Test message", "Test answer", case_id=child["id"])
            client.post("/query", json={"case_id": child["id"], "message": "Fictional question"})
            exported = client.get(child_path + "/export").json()
            self.assertEqual(exported["case"]["draft"]["fields"]["applicant_name"], "Fictional Citizen")
            self.assertEqual(exported["case"]["queries"][0]["question"], "Fictional question")
            self.assertNotIn("query_session_id", exported["case"])
            revision = exported["case"]["revision"]
            self.assertEqual(client.request("DELETE", child_path, json={"expected_revision": revision, "confirmed": False}).status_code, 422)
            self.assertEqual(client.request("DELETE", child_path, json={"expected_revision": revision, "confirmed": 1}).status_code, 422)
            self.assertEqual(client.request("DELETE", child_path, json={"expected_revision": revision - 1, "confirmed": True}).status_code, 409)
            self.assertEqual(client.request("DELETE", child_path, json={"expected_revision": revision, "confirmed": True}).json(), {"deleted": True})
            self.assertEqual(client.get(child_path + "/export").status_code, 404)
            self.assertEqual(client.get(child_path + "/packet").status_code, 404)
            remaining = client.get(self.base).json()
            self.assertEqual(remaining["links"], [])
            self.assertEqual(remaining["events"][-1]["kind"], "linked_case_removed")
            self.assertNotIn(child["id"], repr(remaining))
            self.db.log_query_turn(session_id, "Late message", "Late answer", case_id=child["id"])
            self.db.log_audit(session_id, "late_audit", {}, case_id=child["id"])
            with self.db.session() as connection:
                self.assertIsNone(connection.execute("SELECT 1 FROM query_turns WHERE session_id = ?", (session_id,)).fetchone())
                self.assertIsNone(connection.execute("SELECT 1 FROM audit_events WHERE session_id = ?", (session_id,)).fetchone())
                self.assertIsNone(connection.execute("SELECT 1 FROM citizen_case_events WHERE case_id = ?", (child["id"],)).fetchone())

    def test_tracking_consent_is_separate_from_single_use_status_authorization(self):
        app, _ = self.account_app()
        provider = SimpleNamespace(available=True, provider_id="fixture-one", provider_name="Fictional test provider",
                                   track=Mock(return_value=ProviderStatus(status="under_review", observed_at="2026-01-01T00:00:00+00:00")))
        self.service.approved_tracking = provider
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/auth/register", json={"username": "tracking-owner", "password": "fictional-tracking-passphrase"})
            case = client.post("/cases", json={"service_id": "mh-income-certificate", "goal": "Test tracking"}).json()["case"]
            path = f"/cases/{case['id']}/tracking"
            payload = {"expected_revision": case["revision"], "reference": "TEST-REFERENCE", "confirmed": True}
            check = {**payload, "mode": "approved_api"}
            self.assertEqual(client.post(path + "/refresh", json=check).status_code, 403)
            first = client.post(path + "/consents", json=payload).json()["consent"]
            self.assertEqual(client.post(path + "/consents", json=payload).json()["consent"]["id"], first["id"])
            self.assertEqual(client.post(path + "/refresh", json=check).status_code, 403)
            consent = {**payload, "consent_id": first["id"]}
            provider.provider_id = "fixture-replaced"
            self.assertEqual(client.post(path + "/authorizations", json=consent).status_code, 403)
            provider.provider_id = "fixture-one"
            self.assertEqual(client.post(path + "/authorizations", json={**consent, "reference": "OTHER"}).status_code, 403)
            expiring = client.post(path + "/authorizations", json=consent).json()
            with patch("app.cases.tracking_authority.time", return_value=expiring["expires_at"] + 1):
                self.assertEqual(client.post(path + "/refresh", json={**check, "authorization_id": expiring["id"]}).status_code, 403)
            old = client.post(path + "/authorizations", json=consent).json()["id"]
            self.assertEqual(client.delete(path + "/consents/" + first["id"]).status_code, 200)
            self.assertEqual(client.post(path + "/refresh", json={**check, "authorization_id": old}).status_code, 403)
            provider.track.assert_not_called()

            current = client.post(path + "/consents", json=payload).json()["consent"]
            permitted = {**payload, "consent_id": current["id"]}
            authorization = client.post(path + "/authorizations", json=permitted).json()["id"]
            reference_check = {**check, "authorization_id": authorization}
            self.assertEqual(client.post(path + "/refresh", json={**reference_check, "reference": "OTHER"}).status_code, 403)
            provider.track.side_effect = TrackingUnavailable("Fictional provider outage")
            self.assertEqual(client.post(path + "/refresh", json=reference_check).status_code, 503)
            self.assertEqual(client.post(path + "/refresh", json=reference_check).status_code, 403)
            provider.track.assert_called_once()
            provider.track.side_effect = None
            fresh = client.post(path + "/authorizations", json=permitted).json()["id"]
            response = client.post(path + "/refresh", json={**check, "authorization_id": fresh})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(provider.track.call_count, 2)
            self.assertEqual(response.json()["tracking_view"]["lanes"]["approved_api"]["latest"]["status"], "under_review")
            self.assertEqual(client.post(path + "/refresh", json={**check, "authorization_id": fresh}).status_code, 409)
            export = client.get(f"/cases/{case['id']}/export").json()["case"]["data_access"]
            self.assertTrue(export["consents"][0]["revoked_at"] is None)
            self.assertTrue(any(item["consumed_at"] is not None for item in export["authorizations"]))
            self.assertNotIn("TEST-REFERENCE", repr(export))

    def test_guided_suggestion_survives_reload_and_needs_explicit_confirmation(self):
        response = self.propose("resident_state", "I live in Karnataka")
        self.assertEqual(response.status_code, 200)
        self.case = response.json()["case"]
        saved = self.client.get(self.base, headers=self.headers).json()
        proposal = saved["fact_assistance"]["proposal"]
        self.assertEqual(proposal["value"], "Karnataka")
        self.assertEqual(proposal["source"], "local")
        self.assertNotIn("resident_state", saved["facts"])
        self.assertEqual(saved["eligibility"]["status"], "needs_information")
        self.assertNotIn("I live in Karnataka", response.text)

        unauthorized = self.client.post(self.base + "/fact-assistance/decide", json={
            "expected_revision": saved["revision"], "proposal_id": proposal["id"], "decision": "confirm"})
        self.assertEqual(unauthorized.status_code, 404)
        corrected = self.decide(proposal["id"], "correct", value="Maharashtra")
        self.assertEqual(corrected.status_code, 200)
        case = corrected.json()
        self.assertEqual(case["facts"]["resident_state"]["value"], "Maharashtra")
        self.assertTrue(case["facts"]["resident_state"]["confirmed"])
        self.assertEqual(case["facts"]["resident_state"]["collection"], "conversation_corrected")
        self.assertEqual(case["fact_assistance"]["question"]["field"], "category")
        self.assertEqual(self.decide(proposal["id"], "confirm").status_code, 409)

    def test_dismissal_and_manual_overwrite_do_not_leave_a_confirmable_suggestion(self):
        self.case = self.propose("resident_state", "Karnataka").json()["case"]
        proposal = self.case["fact_assistance"]["proposal"]
        dismissed = self.decide(proposal["id"], "dismiss")
        self.assertEqual(dismissed.status_code, 200)
        self.case = dismissed.json()
        self.assertIsNone(self.case["fact_assistance"]["proposal"])
        self.assertEqual(self.case["fact_assistance"]["question"]["field"], "resident_state")
        self.case = self.propose("resident_state", "Karnataka").json()["case"]
        obsolete = self.case["fact_assistance"]["proposal"]["id"]
        self.fact("resident_state", "Maharashtra")
        self.assertIsNone(self.case["fact_assistance"]["proposal"])
        self.assertEqual(self.decide(obsolete, "confirm").status_code, 409)

    def test_confirmation_invalidates_review_while_suggestion_preserves_it(self):
        self.fact("resident_state", "Maharashtra")
        self.fact("category", "SC")
        self.fact("studying_above_class_10", True)
        fields = {name: "Fictional fixture" for name in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=self.case["revision"], fields=fields))
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        self.case = self.propose("parent_guardian_annual_income", "My parent's annual income is ₹2,00,000.").json()["case"]
        self.assertTrue(self.case["preparation"]["review_valid"])
        self.assertEqual(self.case["eligibility"]["status"], "needs_information")
        proposed = self.case["fact_assistance"]["proposal"]
        self.assertEqual(proposed["value"], 200000)
        self.case = self.decide(proposed["id"], "confirm").json()
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.assertEqual(self.case["eligibility"]["status"], "needs_information")
        self.assertEqual(self.case["eligibility"]["comparison_status"], "published_conditions_met")

    def test_model_fallback_is_opt_in_and_ignores_stale_or_sensitive_requests(self):
        model = Mock(return_value="Maharashtra")
        self.service.fact_extractor = model
        reply = "My permanent home is in Maharashtra."
        simple = self.propose("resident_state", reply)
        self.assertEqual(simple.status_code, 200)
        self.assertIsNone(simple.json()["case"]["fact_assistance"]["proposal"])
        self.assertEqual(self.propose("category", reply, use_model=True).status_code, 409)
        self.assertEqual(self.propose("resident_state", reply + " test@example.com", use_model=True).status_code, 422)
        model.assert_not_called()
        result = self.propose("resident_state", reply, use_model=True)
        self.assertEqual(result.status_code, 200)
        model.assert_called_once_with("resident_state", reply)
        self.assertEqual(result.json()["case"]["fact_assistance"]["proposal"]["source"], "model")
        self.assertNotIn("resident_state", result.json()["case"]["facts"])

    def test_model_result_cannot_overwrite_a_case_changed_during_extraction(self):
        def changed(field, reply):
            self.fact("resident_state", "Karnataka")
            return "Maharashtra"

        self.service.fact_extractor = changed
        result = self.propose("resident_state", "My permanent home is in Maharashtra.", use_model=True)
        self.assertEqual(result.status_code, 409)
        saved = self.client.get(self.base, headers=self.headers).json()
        self.assertEqual(saved["facts"]["resident_state"]["value"], "Karnataka")
        self.assertIsNone(saved["fact_assistance"]["proposal"])

    def test_case_access_resume_and_revision_conflict(self):
        self.assertEqual(self.client.get(self.base).status_code, 404)
        self.assertEqual(self.client.get(self.base, headers={"X-Case-Token": "wrong"}).status_code, 404)
        self.fact("resident_state", "Maharashtra")
        restarted = CaseService(CaseStore(self.db), self.corpus).get(self.case["id"], self.token)
        self.assertEqual(restarted["facts"]["resident_state"]["value"], "Maharashtra")
        conflict = self.client.put(self.base + "/facts", headers=self.headers, json={"expected_revision": 1, "field": "category", "value": "SC", "confirmed": True})
        self.assertEqual(conflict.status_code, 409)
        self.assertNotIn("category", self.service.get(self.case["id"], self.token)["facts"])
        self.assertEqual(self.client.get(self.base, headers=self.headers).headers["cache-control"], "no-store")

    def test_fact_validation_and_unknown_removal(self):
        self.assertEqual(self.client.put(self.base + "/facts", headers=self.headers, json={"expected_revision": 1, "field": "applicant_age", "value": True, "confirmed": True}).status_code, 422)
        self.fact("studying_above_class_10", False)
        self.assertIs(self.case["facts"]["studying_above_class_10"]["value"], False)
        self.fact("studying_above_class_10", None)
        self.assertNotIn("studying_above_class_10", self.case["facts"])

    def test_query_evidence_is_attached_and_persists(self):
        hit = next(iter(self.corpus.snapshot().values()))
        # Use a hit for this case, never a different service's evidence.
        hit = next(item for item in self.corpus.snapshot().values() if self.case["service_id"] in item.service_ids)
        result = {"answer": hit.text, "status": "answered", "citations": [hit.model_dump()]}
        self.service.record_query(self.case["id"], self.token, "What are the conditions?", result)
        case = self.service.get(self.case["id"], self.token)
        self.assertEqual(case["queries"][0]["answer"], hit.text)
        self.assertTrue(case["evidence"][0]["current"])
        self.assertEqual(case["events"][-1]["kind"], "query_attached")

    def test_partial_eligibility_boundary_unconfirmed_and_history(self):
        self.fact("resident_state", "Maharashtra")
        self.fact("category", "SC")
        self.fact("studying_above_class_10", True)
        self.fact("parent_guardian_annual_income", 250000, confirmed=False)
        self.assertEqual(self.case["eligibility"]["status"], "needs_information")
        self.fact("parent_guardian_annual_income", 250000)
        self.assertEqual(self.case["eligibility"]["status"], "needs_information")
        self.assertEqual(self.case["eligibility"]["comparison_status"], "published_conditions_met")
        self.fact("academic_year", "2026-27")
        eligibility = self.case["eligibility"]
        self.assertEqual(eligibility["status"], "official_verification_required")
        self.assertEqual(eligibility["applicability"]["academic_year"], "2026-27")
        self.assertEqual(eligibility["applicability"]["handoff_url"], "https://mahadbt2.maharashtra.gov.in/")
        self.assertIsNone(eligibility["applicability"]["evidence"])
        self.assertTrue(all(item["scope"] == "legacy_reference" for item in self.case["readiness"]["requirements"]))
        self.assertTrue(any("complete scholarship checklist" in item for item in self.case["readiness"]["blockers"]))
        saved = self.client.post(self.base + "/eligibility", headers=self.headers, json={"expected_revision": self.case["revision"]})
        self.assertEqual(saved.status_code, 200)
        self.case = saved.json()
        self.fact("parent_guardian_annual_income", 250001)
        self.assertEqual(self.case["eligibility"]["status"], "official_verification_required")
        self.assertEqual(self.case["eligibility"]["comparison_status"], "conditions_not_met")
        self.assertEqual(self.case["assessments"][0]["status"], "official_verification_required")
        self.assertEqual(self.case["assessments"][0]["comparison_status"], "published_conditions_met")
        self.assertTrue(all(item["evidence"] for item in self.case["eligibility"]["checks"]))

    def test_eligibility_withholds_stale_evidence_and_income_is_not_assessed(self):
        self.evidence.record_check("maharashtra-sc-scholarship", error="Source changed")
        case = self.service.get(self.case["id"], self.token)
        self.assertEqual(case["eligibility"]["status"], "official_verification_required")
        self.assertTrue(all(item["status"] == "evidence_unavailable" and item["evidence"] is None for item in case["eligibility"]["checks"]))
        income = self.service.create(CreateCase(service_id="mh-income-certificate", goal="Prepare income evidence"))
        self.assertEqual(income["case"]["eligibility"]["status"], "not_assessed")

    def test_prerequisite_is_atomic_scoped_and_does_not_create_a_document(self):
        stale = self.client.post(self.base + "/prerequisites/income-certificate", headers=self.headers, json={"expected_revision": 99})
        self.assertEqual(stale.status_code, 409)
        with self.db.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM citizen_cases").fetchone()[0], 1)
        result = self.client.post(self.base + "/prerequisites/income-certificate", headers=self.headers, json={"expected_revision": 1})
        self.assertEqual(result.status_code, 200)
        self.case = result.json()["case"]
        child = result.json()["prerequisite"]
        self.assertEqual(child["case"]["service_id"], "mh-income-certificate")
        self.assertEqual(self.case["links"][0]["case_id"], child["case"]["id"])
        self.assertNotIn("tahsildar_income_certificate", self.case["documents"])
        self.assertFalse(self.case["readiness"]["ready_for_submission"])
        self.assertEqual(self.client.get("/cases/" + child["case"]["id"], headers=self.headers).status_code, 404)
        repeat = self.client.post(self.base + "/prerequisites/income-certificate", headers=self.headers, json={"expected_revision": self.case["revision"]})
        self.assertEqual(repeat.status_code, 422)

    def test_district_alternatives_and_conditional_requirements(self):
        created = self.service.create(CreateCase(service_id="mh-income-certificate", goal="Income certificate"))
        self.case, self.token = created["case"], created["access_token"]
        self.fact("district", "Satara")
        self.fact("applicant_age", 22)
        self.fact("minor_applicant", False)
        self.fact("medical_purpose", False)
        groups = {item["id"]: item for item in self.case["readiness"]["requirements"]}
        self.assertEqual(len(groups["income"]["alternatives"]), 5)
        self.assertEqual(groups["minor"]["status"], "not_applicable")
        from app.cases.models import DocumentUpdate
        for document in ("identity_proof", "address_proof", "form_16", "self_declaration"):
            self.case = self.service.update_document(self.case["id"], self.token, DocumentUpdate(expected_revision=self.case["revision"], document_type=document, available=True))
        self.assertEqual(self.case["readiness"]["status"], "listed_items_reported")
        self.assertFalse(self.case["readiness"]["ready_for_submission"])
        self.fact("applicant_age", 17)
        self.fact("minor_applicant", True)
        self.assertEqual(next(item for item in self.case["readiness"]["requirements"] if item["id"] == "minor")["status"], "missing")
        self.fact("district", "Pune")
        self.assertFalse(self.case["readiness"]["requirements"])
        self.assertIn("Pune", self.case["readiness"]["scope"])
        self.assertIn("Aaple Sarkar", self.case["readiness"]["scope"])

    def test_draft_resume_corrections_review_and_export_invalidation(self):
        from app.cases.models import DraftUpdate
        fields = {"applicant_name": "Test Citizen", "correspondence_address": "Fictional test address", "purpose": "Education assistance", "course_name": "Test course", "institution_name": "Test institution"}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=1, fields={"applicant_name": "Initial name"}))
        incomplete = self.client.post(self.base + "/draft/review", headers=self.headers, json={"expected_revision": self.case["revision"], "confirmed": True})
        self.assertEqual(incomplete.status_code, 422)
        self.case = self.service.pause_draft(self.case["id"], self.token, self.case["revision"])
        self.assertEqual(self.service.get(self.case["id"], self.token)["preparation"]["status"], "paused")
        self.case = self.service.pause_draft(self.case["id"], self.token, self.case["revision"], resume=True)
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=self.case["revision"], fields=fields))
        self.assertEqual(self.case["draft"]["history"][0]["fields"]["applicant_name"], "Initial name")
        no_consent = self.client.post(self.base + "/draft/review", headers=self.headers, json={"expected_revision": self.case["revision"], "confirmed": False})
        self.assertEqual(no_consent.status_code, 422)
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        packet = self.client.get(self.base + "/packet", headers=self.headers)
        self.assertEqual(packet.status_code, 200)
        self.assertFalse(packet.json()["submitted_to_government"])
        self.assertFalse(packet.json()["readiness"]["ready_for_submission"])
        self.case = self.service.pause_draft(self.case["id"], self.token, self.case["revision"])
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.assertEqual(self.client.get(self.base + "/packet", headers=self.headers).status_code, 409)
        self.case = self.service.pause_draft(self.case["id"], self.token, self.case["revision"], resume=True)
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        from app.cases.models import ReportStatus
        self.case = self.service.report_status(self.case["id"], self.token, ReportStatus(expected_revision=self.case["revision"], reference="TEST-REF", status="correction_required", observed_at="2026-01-01T12:00:00+00:00", note="Check the institution field"))
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        self.assertTrue(self.case["preparation"]["review_valid"])
        self.fact("academic_year", "2026-27")
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.assertEqual(self.client.get(self.base + "/packet", headers=self.headers).status_code, 409)

    def test_case_tool_progress_is_authorized_and_contains_only_planning_fields(self):
        self.fact("academic_year", "2026-27")
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(
            expected_revision=self.case["revision"], fields={"applicant_name": "Private Test Name"}))
        case_id = self.case["id"]
        deadline = monotonic() + 20
        tools = case_tools(self.service, case_id, self.token, deadline=deadline, max_calls=4)
        progress = tools.execute("inspect_case_progress", {})
        self.assertEqual(progress["revision"], self.case["revision"])
        self.assertEqual(progress["service_id"], "mh-mahadbt-scholarship")
        self.assertNotIn("Private Test Name", repr(progress))
        self.assertNotIn("2026-27", repr(progress))
        self.assertNotIn(self.token, repr(progress))
        for name in ("save_preparation", "read_preparation_packet", "refresh_approved_tracking"):
            with self.subTest(name=name), self.assertRaises(ToolRejected) as rejected:
                tools.execute(name, {"confirmed": True})
            self.assertEqual(rejected.exception.code, "tool_not_allowed")
        self.assertEqual(self.service.get(case_id, self.token)["revision"], self.case["revision"])
        untrusted = case_tools(self.service, case_id, "wrong token", deadline=deadline, max_calls=1)
        with self.assertRaises(CaseNotFound):
            untrusted.execute("inspect_case_progress", {})
        self.assertNotIn("wrong token", repr(untrusted.events))

        citizen = case_tools(self.service, case_id, self.token, deadline=deadline, max_calls=2, citizen_action="advance_tracking_simulation")
        with self.assertRaises(ToolRejected) as different_action:
            citizen.execute("refresh_approved_tracking", {})
        self.assertEqual(different_action.exception.code, "tool_not_allowed")
        with self.assertRaises(ToolRejected) as wrong_mode:
            citizen.execute("advance_tracking_simulation", {"expected_revision": self.case["revision"],
                                                              "confirmed": True, "mode": "approved_api",
                                                              "reference": "Private-Reference"})
        self.assertEqual(wrong_mode.exception.code, "invalid_arguments")
        self.assertNotIn("Private-Reference", repr(citizen.events))

    def test_plan_guides_scholarship_case_through_review_and_official_verification(self):
        target = self.base + "/plan"
        self.assertEqual(self.client.get(target).status_code, 404)

        def assert_step(code, destination):
            response = self.client.get(target, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            plan = response.json()
            self.assertEqual(plan["revision"], self.case["revision"])
            self.assertEqual(plan["step"]["code"], code)
            self.assertEqual(plan["step"]["destination"], destination)
            self.assertEqual([event["phase"] for event in plan["trace"]], ["case_progress", "specialist", "next_step"])
            self.assertEqual(self.service.get(self.case["id"], self.token)["revision"], self.case["revision"])
            return plan

        assert_step("answer_case_question", "guided-facts")
        self.case = self.propose("resident_state", "Maharashtra").json()["case"]
        assert_step("confirm_suggestion", "guided-facts")
        for field, value in {
            "resident_state": "Maharashtra", "category": "SC", "studying_above_class_10": True,
            "parent_guardian_annual_income": 200000, "academic_year": "2026-27",
        }.items():
            self.fact(field, value)
        assert_step("complete_preparation", "preparation")
        fields = {key: "Private field value" for key in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=self.case["revision"], fields=fields))
        assert_step("review_preparation", "preparation")
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        plan = assert_step("verify_academic_year", "preparation")
        self.assertEqual(plan["step"]["status"], "official_verification_required")
        self.assertNotIn("Private field value", repr(plan))
        self.evidence.record_check("mahadbt-year-notice", error="Under review")
        assert_step("review_policy", "policy")

    def test_supervisor_distinguishes_district_verification_and_status_lanes(self):
        created = self.service.create(CreateCase(service_id="mh-income-certificate", goal="Proof of income"))
        case, token = created["case"], created["access_token"]
        case_id = case["id"]
        for district, expected in (("Mumbai", "clarify_district"), ("Pune", "verify_district_documents")):
            case = self.service.update_fact(case_id, token, FactUpdate(expected_revision=case["revision"],
                                             field="district", value=district, confirmed=True))
            self.assertEqual(plan_case(self.service, case_id, token).step.code, expected)

        def observe(origin, status, date):
            entry = {"id": origin, "origin": origin, "status": status, "reference": "PRIVATE-REF",
                     "note": "Private notice", "observed_at": date}
            return self.service.store.mutate(case_id, token, None, "fixture_observation",
                                             lambda saved: saved["tracking"].append(entry))

        observe("simulated", "delivered", "2026-10-01T12:00:00+00:00")
        self.assertEqual(plan_case(self.service, case_id, token).step.code, "verify_district_documents")
        observe("user_reported", "correction_required", "2026-10-02T12:00:00+00:00")
        self.assertEqual(plan_case(self.service, case_id, token).step.code, "review_correction")
        observe("approved_api", "under_review", "2026-10-01T12:00:00+00:00")
        plan = plan_case(self.service, case_id, token)
        self.assertEqual(plan.step.code, "tracking_disagreement")
        self.assertEqual(plan.step.status, "official_verification_required")
        self.assertNotIn("PRIVATE-REF", plan.model_dump_json())
        self.assertNotIn("Private notice", plan.model_dump_json())

    def test_supervisor_returns_safe_retry_on_tool_timeout_or_storage_failure(self):
        case_id = self.case["id"]
        deadline = plan_case(self.service, case_id, self.token, timeout=0)
        self.assertEqual(deadline.step.status, "try_again")
        self.assertEqual(deadline.trace[0].outcome, "deadline_reached")
        with patch.object(self.service, "get", side_effect=OperationalError("Internal database location")):
            response = self.client.get(self.base + "/plan", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["trace"][0]["outcome"], "unavailable")
        self.assertIsNone(response.json()["revision"])
        self.assertNotIn("Internal database location", response.text)

    def test_assisted_plan_dispatches_a_permitted_specialist_without_sending_case_values(self):
        gateway = ScriptedGateway(deque([ModelReply(output=[], text='{"action":"verify_academic_year"}')]))
        factory = Mock(return_value=gateway)
        app = FastAPI()
        app.include_router(create_case_router(self.service, planner_gateway=factory))
        with TestClient(app) as client:
            self.assertTrue(client.get("/cases/meta").json()["model_planning_available"])
            target = self.base + "/plan"
            self.assertEqual(client.post(target, json={"focus": "documents"}).status_code, 404)
            self.assertEqual(client.post(target, headers=self.headers, json={"focus": "documents", "case_id": "other"}).status_code, 422)
            pending = client.post(target, headers=self.headers, json={"focus": "documents"}).json()
            self.assertEqual(pending["step"]["code"], "answer_case_question")
            self.assertEqual(pending["trace"][1]["outcome"], "skipped")
            factory.assert_not_called()
            self.confirm_scholarship_facts()
            local = client.get(target, headers=self.headers).json()
            self.assertEqual(local["step"]["code"], "complete_preparation")
            self.assertEqual(local["trace"][1]["tool"], "preparation")
            factory.assert_not_called()
            plan = client.post(target, headers=self.headers, json={"focus": "documents"}).json()

        self.assertEqual(plan["mode"], "model_assisted")
        self.assertEqual(plan["step"]["status"], "official_verification_required")
        self.assertEqual(plan["trace"][2]["tool"], "documents")
        self.assertEqual(plan["revision"], self.case["revision"])
        factory.assert_called_once()
        request, = gateway.requests
        self.assertEqual(request["tools"], [])
        self.assertEqual(request["schema"]["properties"]["action"]["enum"], ["complete_preparation", "verify_academic_year"])
        sent = json.loads(request["inputs"][0]["content"])
        self.assertEqual(set(sent), {"focus", "default", "actions"})
        self.assertEqual(sent["actions"][1], {
            "code": "verify_academic_year",
            "title": "Check the official scholarship document checklist and requirements for the academic year",
        })
        self.assertNotIn(self.token, repr(request))
        self.assertNotIn("2026-27", repr(request))
        self.assertNotIn("200000", repr(request))

    def confirm_scholarship_facts(self):
        for field, value in {
            "resident_state": "Maharashtra", "category": "SC", "studying_above_class_10": True,
            "parent_guardian_annual_income": 200000, "academic_year": "2026-27",
        }.items():
            self.fact(field, value)

    def test_assisted_plan_falls_back_when_model_output_is_invalid_or_unavailable(self):
        self.confirm_scholarship_facts()
        for reply, outcome in (
            (ModelReply(output=[], text='{"action":"submit_application"}'), "invalid"),
            (ModelReply(output=[{"type": "function_call"}], text='{"action":"verify_academic_year"}'), "invalid"),
            (ModelReply(output=[], text='{"action":"verify_academic_year"}', input_tokens=4000), "budget_reached"),
            (ModelReply(output=[], refused=True), "declined"),
            (ProviderUnavailable("Provider internal detail"), "unavailable"),
        ):
            with self.subTest(outcome=outcome):
                gateway = Mock()
                if isinstance(reply, Exception):
                    gateway.respond.side_effect = reply
                else:
                    gateway.respond.return_value = reply
                plan = plan_case(self.service, self.case["id"], self.token, timeout=10,
                                 focus="documents", gateway_factory=lambda: gateway)
                gateway.respond.assert_called_once()
                self.assertEqual(plan.mode, "local_fallback")
                self.assertEqual(plan.step.code, "complete_preparation")
                self.assertEqual(plan.trace[1].outcome, outcome)
                self.assertNotIn("Provider internal detail", plan.model_dump_json())

    def test_assisted_plan_withholds_a_choice_if_the_case_changes(self):
        self.confirm_scholarship_facts()
        gateway = Mock()

        def respond(**_kwargs):
            self.fact("parent_guardian_annual_income", 260000)
            return ModelReply(output=[], text='{"action":"verify_academic_year"}')

        gateway.respond.side_effect = respond
        plan = plan_case(self.service, self.case["id"], self.token, timeout=10,
                         focus="documents", gateway_factory=lambda: gateway)
        self.assertEqual(plan.step.status, "try_again")
        self.assertEqual(plan.trace[-1].outcome, "case_changed")
        self.assertNotIn("specialist", [entry.phase for entry in plan.trace])

    def test_document_specialist_returns_only_applicable_reviewed_references(self):
        created = self.service.create(CreateCase(service_id="mh-income-certificate", goal="Proof of income"))
        case, token = created["case"], created["access_token"]
        case_id = case["id"]
        for field, value in (("district", "Satara"), ("minor_applicant", False), ("medical_purpose", False)):
            case = self.service.update_fact(case_id, token, FactUpdate(
                expected_revision=case["revision"], field=field, value=value, confirmed=True))
        plan = plan_case(self.service, case_id, token)
        self.assertEqual(plan.step.code, "review_documents")
        expected = {item["evidence"]["id"] for item in case["readiness"]["requirements"] if item["status"] == "missing"}
        self.assertTrue(expected)
        self.assertEqual(set(plan.evidence_ids), expected)
        self.assertEqual(plan.trace[1].tool, "documents")

    def test_draft_does_not_accept_unknown_fields_or_stale_evidence_review(self):
        bad = self.client.put(self.base + "/draft", headers=self.headers, json={"expected_revision": 1, "fields": {"aadhaar": "not accepted"}})
        self.assertEqual(bad.status_code, 422)
        from app.cases.models import DraftUpdate
        fields = {key: "Test value" for key in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=1, fields=fields))
        review_url = self.base + "/draft/review"
        preview = {"expected_revision": self.case["revision"], "confirmed": True,
                   "expected_input_sha256": self.case["preparation"]["input_sha256"]}
        self.evidence.record_check("maharashtra-sc-scholarship", error="Source under review")
        refused = self.client.post(review_url, headers=self.headers, json=preview)
        self.assertEqual(refused.status_code, 409)
        current = self.service.get(self.case["id"], self.token)
        self.assertEqual(current["revision"], self.case["revision"])
        preview["expected_input_sha256"] = current["preparation"]["input_sha256"]
        reviewed = self.client.post(review_url, headers=self.headers, json=preview)
        self.assertEqual(reviewed.status_code, 200)
        self.assertTrue(reviewed.json()["preparation"]["review_valid"])
        self.evidence.record_check("mahadbt-year-notice", error="Notice under review")
        self.assertFalse(self.service.get(self.case["id"], self.token)["preparation"]["review_valid"])

    def test_preparation_fields_keep_their_sources_and_use_a_year_scoped_handoff(self):
        self.fact("academic_year", "2026-27", confirmed=False)
        self.assertIsNone(self.case["preparation"]["case_fields"][0]["value"])
        self.assertNotIn("academic_year", self.case["preparation"]["field_provenance"])
        self.assertEqual(len(self.case["preparation"]["handoff"]["links"]), 2)
        fields = {key: "Test value" for key in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=self.case["revision"], fields=fields))
        self.fact("academic_year", "2026-27")
        sheet = self.case["preparation"]
        self.assertEqual(sheet["case_fields"], [{"id": "academic_year", "label": "Academic year", "value": "2026-27"}])
        self.assertEqual(sheet["field_provenance"]["academic_year"]["origin"], "confirmed_case_fact")
        self.assertEqual(sheet["field_provenance"]["applicant_name"], {"origin": "preparation_entry"})
        self.assertEqual([link["url"] for link in sheet["handoff"]["links"]], ["https://mahadbt2.maharashtra.gov.in/"])
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        packet = self.service.preparation_packet(self.case["id"], self.token)
        self.assertEqual(packet["confirmed_case_fields"], sheet["case_fields"])
        self.assertEqual(packet["field_provenance"], sheet["field_provenance"])
        self.assertEqual(packet["handoff"], self.case["preparation"]["handoff"])
        self.evidence.record_check("mahadbt-year-notice", error="Notice under review")
        refreshed = self.service.get(self.case["id"], self.token)["preparation"]
        self.assertEqual(len(refreshed["handoff"]["links"]), 2)
        self.assertFalse(refreshed["review_valid"])

    def test_income_preparation_reads_only_confirmed_district_from_the_case(self):
        created = self.service.create(CreateCase(service_id="mh-income-certificate", goal="Proof of income"))
        case, token = created["case"], created["access_token"]
        fields = {"applicant_name": "Test Citizen", "correspondence_address": "Test address", "purpose": "Income proof"}
        case = self.service.save_draft(case["id"], token, DraftUpdate(expected_revision=case["revision"], fields=fields))
        case = self.service.update_fact(case["id"], token, FactUpdate(expected_revision=case["revision"],
                                         field="district", value="Satara", confirmed=True))
        sheet = case["preparation"]
        self.assertEqual(sheet["values"], fields)
        self.assertEqual(sheet["case_fields"], [{"id": "district", "label": "Application district", "value": "Satara"}])
        self.assertIn("Satara", sheet["handoff"]["requirements_scope"])
        self.assertEqual(sheet["handoff"]["links"][0]["label"], "View income-certificate service on Aaple Sarkar")
        forged = self.client.put(f"/cases/{case['id']}/draft", headers={"X-Case-Token": token},
                                 json={"expected_revision": case["revision"], "fields": {"district": "Pune"}})
        self.assertEqual(forged.status_code, 422)

    def test_policy_impact_acknowledgement_preserves_unresolved_evidence(self):
        self.assertTrue(self.case["policy_impact"]["baseline_saved"])
        policy = self.service.policy_loader()
        rules = policy.eligibility[self.case["service_id"]]
        revised = [rules[0].model_copy(update={"explanation": "Synthetic rule revision for this test."}), *rules[1:]]
        self.service.policy_loader = lambda: policy.model_copy(update={"version": "test-next-version",
                                                                      "eligibility": {self.case["service_id"]: revised}})
        changed = self.service.get(self.case["id"], self.token)
        self.assertEqual(changed["policy_impact"]["status"], "needs_review")
        self.assertEqual(changed["policy_impact"]["changes"][0]["kind"], "definition_changed")
        self.evidence.record_check("maharashtra-sc-scholarship", error="Revision needs review")
        changed = self.service.get(self.case["id"], self.token)
        self.assertTrue(any(item["kind"] == "evidence_unavailable" for item in changed["policy_impact"]["changes"]))
        self.case = self.service.review_policy(self.case["id"], self.token, self.case["revision"])
        self.assertFalse(self.case["policy_impact"]["changes"])
        self.assertIn("scholarship_conditions", self.case["policy_impact"]["unresolved_bases"])
        self.assertEqual(self.case["policy_impact"]["status"], "evidence_gaps")
        self.assertEqual(len(self.case["impact_reviews"]), 1)

    def test_background_notice_is_private_scoped_and_invalidates_preparation_once(self):
        app, _ = self.account_app()
        with TestClient(app, base_url="http://localhost") as owner, TestClient(app, base_url="http://localhost") as other:
            for client, username in ((owner, "notice-owner"), (other, "other-notice-owner")):
                self.assertEqual(client.post("/auth/register", json={"username": username, "password": "fictional-notice-password"}).status_code, 201)
            claimed = owner.post(self.base + "/claim", headers=self.headers).json()
            income_case = other.post("/cases", json={"service_id": "mh-income-certificate", "goal": "Income proof"}).json()["case"]
            fields = dict.fromkeys(("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name"), "Test value")
            draft = owner.put(self.base + "/draft", json={"expected_revision": claimed["revision"], "fields": fields}).json()
            reviewed = owner.post(self.base + "/draft/review", json={"expected_revision": draft["revision"], "confirmed": True}).json()
            self.assertTrue(reviewed["preparation"]["review_valid"])
            self.evidence.record_check("mahadbt-year-notice", error="Synthetic withdrawal")

            self.service.refresh_notices()
            exported = owner.get(self.base + "/export").json()["case"]
            self.assertEqual(exported["case_notice"]["change_count"], 1)
            self.assertEqual(exported["events"][-1]["kind"], "preparation_review_invalidated")
            self.assertEqual(other.get(self.base).status_code, 404)
            self.assertIsNone(other.get("/cases").json()["cases"][0]["notice"])
            self.assertEqual(other.get("/cases/" + income_case["id"]).json()["revision"], 1)
            self.assertEqual(owner.get(self.base + "/packet").status_code, 409)

            self.service.refresh_notices()
            listed = owner.get("/cases").json()["cases"][0]["notice"]
            self.assertEqual(listed, exported["case_notice"])
            withdrawn = owner.get(self.base).json()
            self.assertEqual(withdrawn["revision"], reviewed["revision"] + 1)
            self.evidence.record_check("mahadbt-year-notice", error=None)
            self.assertIsNone(owner.get("/cases").json()["cases"][0]["notice"])
            self.assertFalse(owner.get(self.base).json()["preparation"]["review_valid"])

    def test_acknowledgement_rejects_a_superseded_notice(self):
        app, _ = self.account_app()
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/auth/register", json={"username": "ack-owner", "password": "fictional-notice-password"})
            client.post(self.base + "/claim", headers=self.headers)
            self.evidence.record_check("mahadbt-year-notice", error="First source withdrawal")
            before = client.get(self.base).json()
            stale = {"expected_revision": before["revision"], "expected_observed_sha256": before["policy_impact"]["observed_sha256"], "confirmed": True}
            self.evidence.record_check("maharashtra-sc-scholarship", error="Second source withdrawal")
            self.assertEqual(client.post(self.base + "/policy/review", json=stale).status_code, 409)
            after = client.get(self.base).json()
            self.assertEqual(after["revision"], before["revision"])
            self.assertEqual(len(after["policy_impact"]["changes"]), 2)
            self.assertEqual(client.get("/cases").json()["cases"][0]["notice"]["change_count"], 2)
            stale["expected_observed_sha256"] = after["policy_impact"]["observed_sha256"]
            acknowledged = client.post(self.base + "/policy/review", json=stale).json()
            self.assertFalse(acknowledged["policy_impact"]["changes"])
            self.assertTrue(acknowledged["policy_impact"]["unresolved_bases"])
            self.assertIsNone(client.get("/cases").json()["cases"][0]["notice"])

    def test_user_status_observation_order_reference_and_unavailable_api(self):
        from app.cases.models import ReportStatus
        for timestamp, status in (("2026-01-02T12:00:00+00:00", "correction_required"), ("2026-01-01T12:00:00+00:00", "submitted")):
            self.case = self.service.report_status(self.case["id"], self.token, ReportStatus(expected_revision=self.case["revision"], reference="TEST-APPLICATION", status=status, observed_at=timestamp, note="Correct the institution field"))
        self.assertEqual(self.case["tracking_view"]["lanes"]["user_reported"]["latest"]["status"], "correction_required")
        self.assertTrue(any("official correction notice" in item for item in self.case["next_actions"]))
        bad = self.client.post(self.base + "/tracking/report", headers=self.headers, json={"expected_revision": self.case["revision"], "reference": "DIFFERENT", "status": "approved", "observed_at": "2026-01-03T12:00:00+00:00"})
        self.assertEqual(bad.status_code, 422)
        unavailable = self.client.post(self.base + "/tracking/refresh", headers=self.headers, json={"expected_revision": self.case["revision"], "mode": "approved_api", "reference": "TEST-APPLICATION", "confirmed": True})
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(self.service.get(self.case["id"], self.token)["revision"], self.case["revision"])
        future = self.client.post(self.base + "/tracking/report", headers=self.headers, json={"expected_revision": self.case["revision"], "reference": "TEST-APPLICATION", "status": "approved", "observed_at": "2099-01-01T12:00:00+00:00"})
        self.assertEqual(future.status_code, 422)

    def test_explicit_simulation_never_changes_eligibility_or_documents(self):
        from app.cases.models import DraftUpdate, RefreshTracking
        request = lambda: RefreshTracking(expected_revision=self.case["revision"], mode="simulated", confirmed=True)
        self.assertEqual(self.client.post(self.base + "/tracking/refresh", headers=self.headers, json=request().model_dump()).status_code, 422)
        fields = {key: "Test value" for key in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=1, fields=fields))
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        for _ in range(6):
            self.case = self.service.refresh_tracking(self.case["id"], self.token, request())
        self.assertEqual(self.case["tracking_view"]["lanes"]["simulated"]["latest"]["status"], "delivered")
        self.assertIsNone(self.case["tracking_view"]["lanes"]["approved_api"]["latest"])
        self.assertEqual(self.case["documents"], {})
        self.assertEqual(self.case["eligibility"]["status"], "needs_information")
        self.assertTrue(self.case["preparation"]["review_valid"])
        self.assertEqual(self.client.post(self.base + "/tracking/refresh", headers=self.headers, json=request().model_dump()).status_code, 422)

    def test_approved_adapter_contract_and_failure_does_not_change_status(self):
        from app.cases.models import RefreshTracking
        from app.cases.tracking import ProviderStatus
        class ApprovedFixture:
            available, provider_name = True, "Approved adapter fixture (test only)"
            def track(adapter, **kwargs):
                self.assertEqual(kwargs, {"service_id": self.case["service_id"], "reference": "TEST-REF", "timeout": 15})
                return ProviderStatus(status="under_review", observed_at=now_utc().isoformat(), note="Test fixture observation")
        self.service.approved_tracking = ApprovedFixture()
        self.case = self.service.refresh_tracking(self.case["id"], self.token, RefreshTracking(expected_revision=1, mode="approved_api", reference="TEST-REF", confirmed=True))
        self.assertEqual(self.case["tracking_view"]["lanes"]["approved_api"]["latest"]["status"], "under_review")
        self.service.approved_tracking.track = lambda **kwargs: {"status": "invented_status", "observed_at": now_utc().isoformat()}
        result = self.client.post(self.base + "/tracking/refresh", headers=self.headers, json={"expected_revision": self.case["revision"], "mode": "approved_api", "reference": "TEST-REF", "confirmed": True})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.service.get(self.case["id"], self.token)["revision"], self.case["revision"])

    def test_case_query_authentication_and_server_bound_session(self):
        from types import SimpleNamespace
        from app.query.api import create_query_router
        seen = []
        def run(request, *, case_district=None):
            seen.append((request, case_district))
            return {"session_id": request.session_id, "answer": "Test clarification", "status": "clarification", "citations": []}
        runtime = SimpleNamespace(corpus=self.corpus, get_workflow=lambda: SimpleNamespace(run=run))
        app = FastAPI()
        app.include_router(create_query_router(runtime, self.service))
        with TestClient(app) as client:
            payload = {"message": "What information is missing?", "case_id": self.case["id"], "session_id": "query-" + "a" * 32}
            self.assertEqual(client.post("/query", json=payload).status_code, 404)
            general_payload = {"message": payload["message"], "session_id": self.case["query_session_id"]}
            self.assertEqual(client.post("/query", json=general_payload).status_code, 404)
            self.assertEqual(client.post("/query", json=general_payload, headers=self.headers).status_code, 404)
            self.assertEqual(seen, [])
            response = client.post("/query", headers=self.headers, json=payload)
            self.assertEqual(response.status_code, 200)
            request, district = seen[0]
            self.assertEqual(request.session_id, self.case["query_session_id"])
            self.assertEqual(request.selected_service_id, self.case["service_id"])
            self.assertIsNone(district)
            self.assertEqual(len(response.json()["case"]["queries"]), 1)

            created = self.client.post("/cases", json={"service_id": "mh-income-certificate", "goal": "Prepare income proof"}).json()
            case, token = created["case"], created["access_token"]
            district_payload = {"message": "Which documents are required?", "case_id": case["id"]}
            for confirmed, expected in ((False, None), (True, "Satara")):
                self.service.update_fact(case["id"], token, FactUpdate(
                    expected_revision=case["revision"], field="district", value="Satara", confirmed=confirmed))
                response = client.post("/query", headers={"X-Case-Token": token}, json=district_payload)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(seen[-1][1], expected)
                case = response.json()["case"]


if __name__ == "__main__":
    unittest.main()
