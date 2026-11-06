from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cases.api import create_case_router
from app.cases.models import CreateCase, FactUpdate
from app.cases.service import CaseService
from app.cases.store import CaseStore
from app.db.sqlite import LokSetuStore
from app.evidence.models import now_utc
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.store import EvidenceStore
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
        self.assertEqual(self.case["eligibility"]["status"], "published_conditions_met")
        saved = self.client.post(self.base + "/eligibility", headers=self.headers, json={"expected_revision": self.case["revision"]})
        self.assertEqual(saved.status_code, 200)
        self.case = saved.json()
        self.fact("parent_guardian_annual_income", 250001)
        self.assertEqual(self.case["eligibility"]["status"], "conditions_not_met")
        self.assertEqual(self.case["assessments"][0]["status"], "published_conditions_met")
        self.assertTrue(all(item["evidence"] for item in self.case["eligibility"]["checks"]))

    def test_eligibility_withholds_stale_evidence_and_income_is_not_assessed(self):
        self.evidence.record_check("maharashtra-sc-scholarship", error="Source changed")
        case = self.service.get(self.case["id"], self.token)
        self.assertTrue(all(item["status"] == "unknown" and item["evidence"] is None for item in case["eligibility"]["checks"]))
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
        self.assertEqual(next(item for item in self.case["readiness"]["requirements"] if item["id"] == "minor")["status"], "missing")
        self.fact("district", "Pune")
        self.assertFalse(self.case["readiness"]["requirements"])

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
        self.fact("academic_year", "2026-27")
        self.assertFalse(self.case["preparation"]["review_valid"])
        self.assertEqual(self.client.get(self.base + "/packet", headers=self.headers).status_code, 409)

    def test_draft_does_not_accept_unknown_fields_or_stale_evidence_review(self):
        bad = self.client.put(self.base + "/draft", headers=self.headers, json={"expected_revision": 1, "fields": {"aadhaar": "not accepted"}})
        self.assertEqual(bad.status_code, 422)
        from app.cases.models import DraftUpdate
        fields = {key: "Test value" for key in ("applicant_name", "correspondence_address", "purpose", "course_name", "institution_name")}
        self.case = self.service.save_draft(self.case["id"], self.token, DraftUpdate(expected_revision=1, fields=fields))
        self.case = self.service.review_draft(self.case["id"], self.token, self.case["revision"])
        self.evidence.record_check("maharashtra-sc-scholarship", error="Source under review")
        self.assertFalse(self.service.get(self.case["id"], self.token)["preparation"]["review_valid"])


if __name__ == "__main__":
    unittest.main()
