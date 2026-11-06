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


if __name__ == "__main__":
    unittest.main()
