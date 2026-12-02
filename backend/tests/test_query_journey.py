from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from collections import deque
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cases.fact_assistance import propose_with_model
from app.db.sqlite import LokSetuStore
from app.evidence.models import EvidenceReview, ReviewStatus, now_utc
from app.evidence.pipeline import EvidencePipeline
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.store import EvidenceStore
from app.evidence.storage import LocalSnapshots
from app.llm.gateway import EmbeddingBatch, ModelProtocolError, ModelReply, OpenAIGateway, ProviderUnavailable, QuerySettings, ScriptedGateway, validate_vectors
from app.query.api import QueryRuntime, create_query_router
from app.query.models import AgentAnswer, QueryRequest
from app.query.tools import QueryTools, tool_schemas
from app.query.workflow import QueryWorkflow, redact
from app.retrieval.dense import DenseEvidenceRetriever, RetrievalUnavailable
from app.retrieval.evidence import EvidenceCorpus, load_scope


class SyntheticEmbeddings:
    """Offline test vectors only; production always calls OpenAI embeddings."""
    model = "synthetic-test-embedding"
    dimensions = 4

    def __init__(self):
        self.calls = []

    def embed(self, texts, *, timeout):
        self.calls.append(texts)
        return EmbeddingBatch([[1.0 + float("income" in text.lower()), 1.0 + float("scholarship" in text.lower()), 0.2, 0.3] for text in texts], len(texts) * 5)


def call(name, arguments, call_id="call-1"):
    return ModelReply(output=[{"type": "function_call", "name": name, "arguments": json.dumps(arguments), "call_id": call_id}], input_tokens=10, output_tokens=10)


def final(payload):
    text = json.dumps(payload)
    return ModelReply(output=[{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}], text=text, input_tokens=10, output_tokens=10)


class QueryFixture(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.database = LokSetuStore(self.root / "test.sqlite3")
        self.store = EvidenceStore(self.database)
        self.registry = load_registry()
        bundle = load_publication(DEFAULT_PUBLICATION, self.registry, DEFAULT_REGISTRY.read_bytes())
        seed_publication(self.store, bundle)
        # Fake verification in an isolated test DB keeps freshness tests independent of fixture age.
        for document in bundle.documents:
            self.store.record_check(document.source_id, last_success_at=now_utc().isoformat())
        self.corpus = EvidenceCorpus(self.store, self.registry, load_scope())
        self.settings = QuerySettings(embedding_model="synthetic-test-embedding", embedding_dimensions=4)
        self.embeddings = SyntheticEmbeddings()
        self.client = QdrantClient(":memory:")
        self.retriever = DenseEvidenceRetriever(self.corpus, self.embeddings, self.settings, client=self.client)

    def tearDown(self):
        self.retriever.close()
        self.temporary.cleanup()

    def claim(self):
        hit = next(hit for hit in self.corpus.snapshot().values() if hit.source_id == "mumbai-income" and hit.section == "Purpose and application routes")
        return {"text": hit.text, "evidence_id": hit.id, "supporting_quote": hit.text}

    def workflow(self, replies):
        self.retriever.ensure_index(timeout=20)
        gateway = ScriptedGateway(deque(replies))
        return QueryWorkflow(self.database, self.corpus, self.retriever, gateway, self.settings), gateway


class DenseRetrievalTests(QueryFixture):
    def test_real_qdrant_index_and_service_filter(self):
        self.retriever.ensure_index(timeout=20)
        batch = self.retriever.search("income documents", service_id="mh-income-certificate", limit=6, timeout=20)
        self.assertTrue(batch.hits)
        self.assertTrue(all("mh-income-certificate" in hit.service_ids for hit in batch.hits))
        self.assertTrue(all("mh-mahadbt-scholarship" not in hit.service_ids for hit in batch.hits))
        self.assertGreater(batch.embedding_tokens, 0)
        self.assertEqual(self.client.count(self.retriever._manifest()["collection"], exact=True).count, len(self.corpus.snapshot()))

    def test_national_scheme_retrieves_only_its_current_sources(self):
        self.retriever.ensure_index(timeout=20)
        service_id = "central-pm-kisan"
        hits = self.retriever.search("PM-KISAN land records and e-KYC", service_id=service_id, limit=6, timeout=20).hits
        self.assertEqual({hit.source_id for hit in hits}, {"pib-pm-kisan", "pib-pm-kisan-verification"})
        self.assertTrue(all(hit.service_ids == [service_id] for hit in hits))
        self.store.record_check("pib-pm-kisan-verification", error="Synthetic withdrawal")
        self.retriever.build_index(timeout=20)
        hits = self.retriever.search("PM-KISAN", service_id=service_id, limit=6, timeout=20).hits
        self.assertEqual({hit.source_id for hit in hits}, {"pib-pm-kisan"})

    def test_cold_query_does_not_build_or_call_openai(self):
        runtime = QueryRuntime(self.database, self.store, corpus=self.corpus, settings=self.settings)
        runtime.retriever = self.retriever
        runtime.gateway = ScriptedGateway(deque())
        app = FastAPI()
        app.include_router(create_query_router(runtime))
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic", "LOKSETU_BACKGROUND_INDEX": "1"}), TestClient(app) as client:
            self.assertEqual(client.get("/query/status").json()["index_status"], "pending")
            reply = client.post("/query", json={"message": "Where do I apply for an income certificate?"})
            self.assertEqual(reply.status_code, 503)
            self.assertEqual(reply.json()["detail"]["code"], "index_pending")
            self.assertEqual(self.embeddings.calls, [])
            self.assertEqual(runtime.gateway.requests, [])
            runtime.refresh_index()
            self.assertEqual(client.get("/query/status").json()["index_status"], "ready")

    def test_unchanged_index_is_reused(self):
        first = self.retriever.ensure_index(timeout=20)
        count = len(self.embeddings.calls)
        self.assertEqual(first, self.retriever.ensure_index(timeout=20))
        self.assertEqual(len(self.embeddings.calls), count)

    def test_embedding_model_change_builds_a_new_generation(self):
        first = self.retriever.ensure_index(timeout=20)
        self.embeddings.model = "synthetic-test-embedding-v2"
        second = self.retriever.ensure_index(timeout=20)
        self.assertNotEqual(first["collection"], second["collection"])
        self.assertTrue(self.client.collection_exists(first["collection"]))

    def test_failed_build_does_not_promote_partial_collection(self):
        first = self.retriever.ensure_index(timeout=20)
        self.store.record_check("mumbai-income", error="withdrawn in test")
        before = set(item.name for item in self.client.get_collections().collections)
        with patch.object(self.client, "upsert", side_effect=RuntimeError("Synthetic storage failure")):
            with self.assertRaises(RetrievalUnavailable):
                self.retriever.build_index(timeout=20)
        self.assertEqual(self.retriever._manifest(), first)
        self.assertEqual(set(item.name for item in self.client.get_collections().collections), before)
        with self.assertRaisesRegex(RetrievalUnavailable, "being prepared"):
            self.retriever.search("income", service_id="mh-income-certificate", timeout=20)
        restarted = DenseEvidenceRetriever(self.corpus, self.embeddings, self.settings, client=self.client)
        count = len(self.embeddings.calls)
        self.assertIsNone(restarted.build_index(timeout=20))
        self.assertEqual(len(self.embeddings.calls), count)
        with self.database.session() as connection:
            connection.execute("UPDATE query_index_builds SET available_at = 0")
        second = restarted.build_index(timeout=20)
        self.assertNotEqual(first["collection"], second["collection"])
        self.assertFalse(any(hit.source_id == "mumbai-income" for hit in restarted.search(
            "income", service_id="mh-income-certificate", timeout=20
        ).hits))

    def test_publication_change_during_a_build_prevents_promotion(self):
        first = self.retriever.ensure_index(timeout=20)
        upsert = self.client.upsert

        def upsert_then_withdraw(**kwargs):
            result = upsert(**kwargs)
            self.store.record_check("mumbai-income", error="withdrawn during test build")
            return result

        with patch.object(self.client, "upsert", side_effect=upsert_then_withdraw):
            with self.assertRaisesRegex(RetrievalUnavailable, "evidence changed"):
                self.retriever.ensure_index(timeout=20, force=True)
        self.assertEqual(self.retriever._manifest(), first)
        second = self.retriever.build_index(timeout=20)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])

    def test_reviewed_note_becomes_searchable_after_the_background_build(self):
        source = next(source for source in self.registry.sources if source.id == "mumbai-income")
        pipeline = EvidencePipeline(self.store, LocalSnapshots(self.root / "snapshots"), None)
        self.retriever.ensure_index(timeout=20)
        candidate = pipeline.import_note(source, [{"section": "Synthetic change", "text": "Income certificate test revision."}],
                                         verified_at=now_utc(), scope="Synthetic ingestion and index fixture only.")
        self.retriever.build_index(timeout=20)
        self.assertFalse(any(hit.source_id == source.id for hit in self.retriever.search(
            "income", service_id="mh-income-certificate", timeout=20
        ).hits))
        self.store.review(EvidenceReview(id="index-test-review", document_id=candidate.id,
                                         content_sha256=candidate.content_sha256, decision=ReviewStatus.APPROVED,
                                         reviewer="synthetic-index-test", review_method="human",
                                         notes="Approved synthetic test revision for index coverage.", reviewed_at=now_utc()))
        with self.assertRaises(RetrievalUnavailable):
            self.retriever.search("income", service_id="mh-income-certificate", timeout=20)
        self.retriever.build_index(timeout=20)
        hits = self.retriever.search("income", service_id="mh-income-certificate", limit=6, timeout=20).hits
        self.assertEqual([hit.document_id for hit in hits if hit.source_id == source.id], [candidate.id])

    def test_freshness_is_rechecked_after_vector_search(self):
        self.retriever.ensure_index(timeout=20)
        original = self.client.query_points
        def query_and_expire(**kwargs):
            result = original(**kwargs)
            for source_id in self.corpus.services["mh-income-certificate"].source_ids:
                self.store.record_check(source_id, last_success_at=(now_utc() - timedelta(days=30)).isoformat())
            return result
        with patch.object(self.client, "query_points", side_effect=query_and_expire):
            self.assertEqual(self.retriever.search("income", service_id="mh-income-certificate", limit=6, timeout=20).hits, [])

    def test_registry_changes_and_unreviewed_revisions_are_withheld(self):
        self.store.record_check("mumbai-income", latest_document_id="unreviewed-revision")
        self.assertFalse(any(hit.source_id == "mumbai-income" for hit in self.corpus.snapshot().values()))
        changed = self.registry.model_copy(deep=True)
        next(source for source in changed.sources if source.id == "satara-income-checklist").publisher = "Different publisher"
        corpus = EvidenceCorpus(self.store, changed, load_scope())
        self.assertFalse(any(hit.source_id == "satara-income-checklist" for hit in corpus.snapshot().values()))

    def test_invalid_vectors_are_rejected_before_upsert(self):
        for vectors in ([[float("nan"), 1, 1, 1]], [[0, 0, 0, 0]], [[1, 2]]):
            with self.subTest(vectors=vectors), self.assertRaises(ModelProtocolError):
                validate_vectors(vectors, 1, 4)

    def test_contention_respects_the_original_request_deadline(self):
        held, release = threading.Event(), threading.Event()
        def hold_lock():
            with self.retriever.lock:
                held.set()
                release.wait(2)
        worker = threading.Thread(target=hold_lock)
        worker.start()
        self.assertTrue(held.wait(1))
        try:
            with self.assertRaises(RetrievalUnavailable):
                self.retriever.search("income", service_id="mh-income-certificate", limit=2, timeout=0.01)
            self.assertEqual(self.embeddings.calls, [])
        finally:
            release.set()
            worker.join(1)


class QueryWorkflowTests(QueryFixture):
    def test_karnataka_checklist_withheld_outside_tumakuru(self):
        for kind in ("income", "caste"):
            with self.subTest(kind=kind):
                service = f"ka-{kind}-certificate"
                hit = next(hit for hit in self.corpus.snapshot().values() if hit.source_id == f"tumakuru-{kind}")
                claim = {"text": hit.text, "evidence_id": hit.id, "supporting_quote": hit.text}
                replies = [call("search_evidence", {"query": f"{kind} certificate documents", "service_id": service, "limit": 6}),
                           final({"status": "answered", "service_id": service, "claims": [claim], "question": None})]
                for district, expected in (("Tumkur", "answered"), ("Udupi", "abstained"), (None, "clarification")):
                    workflow, _ = self.workflow(replies)
                    where = f" in {district}" if district else ""
                    answer = workflow.run(QueryRequest(message=f"Which documents do I need for a {kind} certificate{where}?",
                                                       selected_service_id=service))
                    self.assertEqual(answer["status"], expected)
                    self.assertEqual(len(answer["citations"]), int(expected == "answered"))

    def test_caste_validity_request_never_returns_the_caste_certificate_handoff(self):
        hit = next(hit for hit in self.corpus.snapshot().values() if hit.source_id == "maharashtra-caste-portal"
                   and hit.section == "Service and application route")
        service_id = "mh-caste-certificate"
        claim = {"text": hit.text, "evidence_id": hit.id, "supporting_quote": hit.text}
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "caste certificate", "service_id": service_id, "limit": 6}),
            final({"status": "answered", "service_id": service_id, "claims": [claim], "question": None}),
        ])
        result = workflow.run(QueryRequest(message="How do I apply for caste certificate validity?", selected_service_id=service_id))
        self.assertEqual(result["status"], "abstained")
        self.assertFalse(result["citations"])
        self.assertFalse(result["handoff_urls"])
        self.assertIn("scrutiny committee", result["answer"])

    def test_model_calls_tools_then_returns_validated_citations(self):
        workflow, gateway = self.workflow([
            call("search_services", {"query": "Maharashtra income certificate"}),
            call("search_evidence", {"query": "income certificate application route", "service_id": "mh-income-certificate", "limit": 6}, "call-2"),
            final({"status": "answered", "service_id": "mh-income-certificate", "claims": [self.claim()], "question": None}),
        ])
        result = workflow.run(QueryRequest(message="Where do I apply for an income certificate?"))
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["runtime_mode"], "openai_tools")
        self.assertEqual(result["usage"]["tool_calls"], 2)
        self.assertEqual(len(result["citations"]), 1)
        self.assertTrue(gateway.requests[0]["require_tool"])
        self.assertTrue(any(item.get("type") == "function_call_output" for item in gateway.requests[-1]["inputs"]))
        self.assertGreater(result["usage"]["embedding_tokens"], 0)

    def test_unseen_citation_is_withheld(self):
        workflow, _ = self.workflow([final({"status": "answered", "service_id": "mh-income-certificate", "claims": [self.claim()], "question": None})])
        result = workflow.run(QueryRequest(message="Where can I apply?"))
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(result["citations"], [])

    def test_mismatching_quote_is_withheld(self):
        claim = {**self.claim(), "supporting_quote": "A fabricated quote that does not appear in official evidence."}
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "income", "service_id": "mh-income-certificate", "limit": 6}),
            final({"status": "answered", "service_id": "mh-income-certificate", "claims": [claim], "question": None}),
        ])
        self.assertEqual(workflow.run(QueryRequest(message="Where can I apply?"))["status"], "abstained")

    def test_invented_claim_with_a_real_quote_is_withheld(self):
        claim = {**self.claim(), "text": "The government guarantees approval by an invented deadline."}
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "income", "service_id": "mh-income-certificate", "limit": 6}),
            final({"status": "answered", "service_id": "mh-income-certificate", "claims": [claim], "question": None}),
        ])
        self.assertEqual(workflow.run(QueryRequest(message="When is approval guaranteed?"))["status"], "abstained")

    def test_scholarship_document_questions_require_an_academic_year(self):
        hit = next(hit for hit in self.corpus.snapshot().values() if hit.source_id == "mahadbt-sc-legacy")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "scholarship documents", "service_id": "mh-mahadbt-scholarship", "limit": 6}),
            final({"status": "answered", "service_id": "mh-mahadbt-scholarship", "claims": [claim], "question": None}),
        ])
        result = workflow.run(QueryRequest(message="What documents are needed for the scholarship?"))
        self.assertEqual(result["status"], "clarification")
        self.assertIn("academic year", result["answer"])
        self.assertEqual(result["citations"], [])

    def test_historical_checklist_question_does_not_require_an_academic_year(self):
        hit = next(hit for hit in self.corpus.snapshot().values()
                   if hit.source_id == "mahadbt-sc-legacy" and hit.section == "Legacy scholarship document guidance")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}
        replies = [
            call("search_evidence", {"query": "legacy scholarship checklist", "service_id": "mh-mahadbt-scholarship", "limit": 6}),
            final({"status": "answered", "service_id": "mh-mahadbt-scholarship", "claims": [claim], "question": None}),
        ]
        workflow, _ = self.workflow(replies)
        result = workflow.run(QueryRequest(message="On the legacy checklist for an older scholarship case, does everyone need a hostel certificate and a gap declaration?"))
        self.assertEqual(result["status"], "answered")
        self.assertEqual([item["source_id"] for item in result["citations"]], ["mahadbt-sc-legacy"])
        workflow, _ = self.workflow(replies)
        result = workflow.run(QueryRequest(message="Can I use the documents listed on the legacy scholarship checklist for my current application?"))
        self.assertEqual(result["status"], "clarification")
        self.assertIn("academic year", result["answer"])
        self.assertEqual(result["citations"], [])

    def test_district_checklist_cannot_be_applied_to_another_district(self):
        hit = next(hit for hit in self.corpus.snapshot().values()
                   if hit.source_id == "satara-income-checklist" and hit.section == "Satara document alternatives")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}
        replies = [
            call("search_evidence", {"query": "income certificate documents", "service_id": "mh-income-certificate", "limit": 6}),
            final({"status": "answered", "service_id": "mh-income-certificate", "claims": [claim], "question": None}),
        ]
        workflow, _ = self.workflow(replies)
        result = workflow.run(QueryRequest(message="I’m in Pune. Can I use Satara’s list as the official checklist for my application?"))
        self.assertEqual(result["status"], "abstained")
        self.assertIn("Pune", result["answer"])
        self.assertIn("Aaple Sarkar", result["answer"])
        self.assertTrue(result["handoff_urls"])
        self.assertEqual(result["citations"], [])

        workflow, _ = self.workflow(replies)
        result = workflow.run(QueryRequest(message="I'm applying in Mumbai City. What documents do I need for an income certificate?"))
        self.assertEqual(result["status"], "abstained")
        self.assertIn("Mumbai City", result["answer"])
        self.assertEqual(result["citations"], [])

        request = QueryRequest(message="What documents do I need for an income certificate?")
        workflow, _ = self.workflow(replies)
        result = workflow.run(request)
        self.assertEqual(result["status"], "clarification")
        self.assertIn("Which district", result["answer"])
        self.assertEqual(result["citations"], [])

        workflow, gateway = self.workflow(replies)
        result = workflow.run(request, case_district="Satara")
        self.assertEqual(result["status"], "answered")
        self.assertEqual([item["source_id"] for item in result["citations"]], ["satara-income-checklist"])
        payload = json.loads(gateway.requests[0]["inputs"][0]["content"])
        self.assertEqual(payload, {"citizen_message": request.message, "selected_service_id": None, "academic_year": None})

    def test_token_budget_is_reserved_before_dispatch(self):
        workflow, gateway = self.workflow([final({"status": "abstained", "service_id": None, "claims": [], "question": None})])
        workflow.settings = QuerySettings(embedding_dimensions=4, max_total_tokens=1000)
        result = workflow.run(QueryRequest(message="Income certificate"))
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(gateway.requests, [])

    def test_portal_followup_stays_within_budget_after_overlapping_searches(self):
        service_id = "mh-mahadbt-scholarship"
        hit = next(hit for hit in self.corpus.snapshot().values() if hit.source_id == "mahadbt-year-notice")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}

        def search(query, call_id):
            reply = call("search_evidence", {"query": query, "service_id": service_id, "limit": 6}, call_id)
            # The live request budget includes both measured usage and replayed reasoning items.
            return replace(reply, input_tokens=1850, output_tokens=75,
                           output=[{"type": "reasoning", "encrypted_content": "x" * 1250}, *reply.output])

        workflow, gateway = self.workflow([
            call("search_services", {"query": "scholarship"}),
            final({"status": "clarification", "service_id": service_id, "claims": [], "question": "Which academic year are you applying for?"}),
            search("scholarship 2026-27 application", "route-1"),
            search("MahaDBT portal for 2026-27", "route-2"),
            final({"status": "answered", "service_id": service_id, "claims": [claim], "question": None}),
        ])
        first = workflow.run(QueryRequest(message="What documents do I need to apply for this scholarship?", selected_service_id=service_id))
        self.assertEqual(first["status"], "clarification")
        result = workflow.run(QueryRequest(message="2026-27. Which portal should I use to apply?", selected_service_id=service_id,
                                           session_id=first["session_id"]))
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["citations"][0]["url"], hit.url)
        self.assertEqual(result["citations"][0]["text_sha256"], hit.text_sha256)
        self.assertEqual(result["usage"]["model_calls"], 3)
        outputs = [json.loads(item["output"]) for item in gateway.requests[-1]["inputs"] if item.get("type") == "function_call_output"]
        self.assertTrue(outputs[0]["evidence"])
        self.assertTrue(outputs[1]["evidence"])
        passages = {item["id"]: item for item in outputs[0]["evidence"]}
        self.assertEqual(passages[hit.id]["text"], hit.text)
        self.assertNotIn("content_sha256", passages[hit.id])
        self.assertIn({"id": hit.id, "already_returned": True}, outputs[1]["evidence"])

    def test_published_conditions_that_apply_to_scholarship_do_not_require_year(self):
        service_id = "mh-mahadbt-scholarship"
        hit = next(hit for hit in self.corpus.snapshot().values() if hit.section == "Specific scholarship conditions")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "scholarship published conditions and income", "service_id": service_id, "limit": 6}),
            final({"status": "answered", "service_id": service_id, "claims": [claim], "question": None}),
        ])
        request = QueryRequest(message="What published residence, category, study level and income conditions apply to this scholarship?",
                               selected_service_id=service_id)
        result = workflow.run(request)
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["citations"][0]["source_id"], "maharashtra-sc-scholarship")

    def test_year_only_reply_explains_the_unverified_checklist_and_prefers_current_portal(self):
        service_id = "mh-mahadbt-scholarship"
        legacy = next(hit for hit in self.corpus.snapshot().values() if hit.section == "Legacy scholarship document guidance")
        claim = {"text": legacy.text, "supporting_quote": legacy.text, "evidence_id": legacy.id}
        workflow, _ = self.workflow([
            call("search_services", {"query": "scholarship"}),
            final({"status": "clarification", "service_id": service_id, "claims": [], "question": "Which academic year are you applying for?"}),
            call("search_evidence", {"query": "scholarship documents", "service_id": service_id, "limit": 6}),
            final({"status": "answered", "service_id": service_id, "claims": [claim], "question": None}),
        ])
        first = workflow.run(QueryRequest(message="What documents do I need to apply for this scholarship?", selected_service_id=service_id))
        result = workflow.run(QueryRequest(message="2026-27", selected_service_id=service_id, session_id=first["session_id"]))
        self.assertEqual(result["status"], "abstained")
        self.assertIn("full scholarship document checklist for 2026–27", result["answer"])
        self.assertEqual(result["preferred_handoff_url"], "https://mahadbt2.maharashtra.gov.in/")
        self.assertEqual(result["citations"], [])

    def test_expired_notice_does_not_receive_the_year_specific_handoff(self):
        service_id = "mh-mahadbt-scholarship"
        self.store.record_check("mahadbt-year-notice", error="Synthetic source withdrawal")
        workflow, _ = self.workflow([
            final({"status": "abstained", "service_id": service_id, "claims": [], "question": None}),
        ])
        result = workflow.run(QueryRequest(message="What is the complete 2026-27 document checklist?", selected_service_id=service_id))
        self.assertIn("Confirm the current requirements with your institution", result["answer"])
        self.assertIsNone(result["preferred_handoff_url"])

    def test_past_year_does_not_authorize_a_new_document_question(self):
        hit = next(hit for hit in self.corpus.snapshot().values()
                   if hit.source_id == "mahadbt-sc-legacy" and hit.section == "Legacy scholarship document guidance")
        claim = {"text": hit.text, "supporting_quote": hit.text, "evidence_id": hit.id}
        replies = [
            call("search_evidence", {"query": "scholarship documents", "service_id": "mh-mahadbt-scholarship", "limit": 6}),
            final({"status": "answered", "service_id": "mh-mahadbt-scholarship", "claims": [claim], "question": None}),
        ]
        workflow, _ = self.workflow(replies * 3)
        first = workflow.run(QueryRequest(message="What documents were listed for 2025-26?"))
        self.assertEqual(first["status"], "answered")
        follow_up = workflow.run(QueryRequest(message="Which documents do I need now?", session_id=first["session_id"]))
        self.assertEqual(follow_up["status"], "clarification")
        current = workflow.run(QueryRequest(message="2026-27", session_id=first["session_id"]))
        self.assertEqual(current["status"], "abstained")
        self.assertEqual(current["citations"], [])

    def test_selected_service_bounds_tools_and_final_answer(self):
        workflow, _ = self.workflow([
            call("search_evidence", {"query": "scholarship", "service_id": "mh-mahadbt-scholarship", "limit": 6}),
            final({"status": "clarification", "service_id": "mh-mahadbt-scholarship", "claims": [], "question": "Which year?"}),
        ])
        result = workflow.run(QueryRequest(message="What do I need?", selected_service_id="mh-income-certificate"))
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(result["selected_service"]["id"], "mh-income-certificate")
        finished = next(event for event in result["audit_events"] if event["event_type"] == "tool_completed")
        self.assertEqual(finished["payload"]["error"], "unsupported_service")

    def test_warm_qdrant_failure_is_an_audited_abstention(self):
        self.retriever.ensure_index(timeout=20)
        workflow, _ = self.workflow([call("search_evidence", {"query": "income", "service_id": "mh-income-certificate", "limit": 2})])
        with patch.object(self.client, "query_points", side_effect=RuntimeError("Synthetic Qdrant outage")):
            result = workflow.run(QueryRequest(message="Income certificate"))
        self.assertEqual(result["status"], "abstained")
        self.assertTrue(any(event["event_type"] == "dependency_unavailable" for event in result["audit_events"]))

    def test_clarification_history_is_available_without_profile_data(self):
        workflow, gateway = self.workflow([
            call("search_services", {"query": "scholarship"}),
            final({"status": "clarification", "service_id": "mh-mahadbt-scholarship", "claims": [], "question": "Which academic year are you asking about?"}),
            call("search_services", {"query": "scholarship"}, "call-3"),
            final({"status": "abstained", "service_id": "mh-mahadbt-scholarship", "claims": [], "question": None}),
        ])
        first = workflow.run(QueryRequest(message="What documents do I need for the scholarship?"))
        self.assertEqual(first["status"], "clarification")
        workflow.run(QueryRequest(message="2026-27", session_id=first["session_id"]))
        history = gateway.requests[2]["inputs"]
        self.assertTrue(any("Which academic year" in str(item) for item in history))

    def test_unknown_tool_cannot_execute_an_external_write(self):
        tools = QueryTools(self.corpus, self.retriever)
        self.assertEqual(tools.execute("submit_application", "{}", timeout=20)["error"], "tool_not_allowed")
        self.assertEqual(tools.execute("search_services", '{"query":"income","extra":true}', timeout=20)["error"], "invalid_arguments")
        workflow, _ = self.workflow([
            call("private-name@example.com", {"secret": "private-argument"}, "private-call-id"),
            final({"status": "abstained", "service_id": None, "claims": [], "question": None}),
        ])
        result = workflow.run(QueryRequest(message="What is available?"))
        self.assertNotIn("private-", json.dumps(result["audit_events"]))
        completed = next(event for event in result["audit_events"] if event["event_type"] == "tool_completed")
        self.assertEqual(completed["payload"]["error"], "tool_not_allowed")

    def test_loop_is_bounded_and_duplicate_calls_are_rejected(self):
        workflow, _ = self.workflow([call("search_services", {"query": "income"}, f"call-{index}") for index in range(8)])
        result = workflow.run(QueryRequest(message="Find an income certificate"))
        self.assertEqual(result["status"], "abstained")
        self.assertLessEqual(result["usage"]["tool_calls"], 6)
        workflow, _ = self.workflow([call("search_services", {"query": "income"}), call("search_services", {"query": "income"})])
        self.assertEqual(workflow.run(QueryRequest(message="Find income certificate"))["status"], "abstained")

    def test_provider_failure_returns_audited_abstention(self):
        workflow, gateway = self.workflow([])
        with patch.object(gateway, "respond", side_effect=ProviderUnavailable("Synthetic outage")):
            result = workflow.run(QueryRequest(message="Income certificate"))
        self.assertEqual(result["status"], "abstained")
        self.assertTrue(any(event["event_type"] == "dependency_unavailable" for event in result["audit_events"]))

    def test_identifiers_are_redacted_before_model_and_storage(self):
        workflow, gateway = self.workflow([final({"status": "abstained", "service_id": None, "claims": [], "question": None})])
        result = workflow.run(QueryRequest(message="My Aadhaar is 1234 5678 9012 and email test@example.com, PAN ABCDE1234F, passport A1234567"))
        serialized = json.dumps(gateway.requests)
        self.assertNotIn("1234 5678 9012", serialized)
        self.assertNotIn("test@example.com", serialized)
        self.assertNotIn("ABCDE1234F", serialized)
        self.assertNotIn("A1234567", serialized)
        with self.database.session() as connection:
            row = connection.execute("SELECT user_text FROM query_turns WHERE session_id = ?", (result["session_id"],)).fetchone()
        self.assertNotIn("1234", row["user_text"])

    def test_schema_exposes_only_read_only_functions(self):
        names = {schema["name"] for schema in tool_schemas()}
        self.assertEqual(names, {"search_services", "search_evidence", "read_evidence"})
        self.assertTrue(all(schema["strict"] and schema["parameters"]["additionalProperties"] is False for schema in tool_schemas()))


class DiscoveryTests(QueryFixture):
    def setUp(self):
        super().setUp()
        runtime = QueryRuntime(self.database, self.store, corpus=self.corpus)
        app = FastAPI()
        app.include_router(create_query_router(runtime))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        guard = patch.object(runtime, "get_workflow", side_effect=AssertionError("Discovery must not use OpenAI"))
        guard.start()
        self.addCleanup(guard.stop)

    def test_ranks_matches_with_department_and_applicable_current_evidence(self):
        response = self.client.post("/query/discovery", json={"goal": "I need help with college fees and proof of income in Maharashtra"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        candidates = response.json()["candidates"]
        self.assertEqual([item["id"] for item in candidates], ["mh-mahadbt-scholarship", "mh-income-certificate"])
        scholarship, income = candidates
        self.assertIn("Social Justice", scholarship["department"])
        self.assertIn("Specific scholarship conditions", scholarship["evidence"]["section"])
        self.assertIn("Revenue and Forest", income["department"])
        self.assertIn("District checklists", income["limitations"][0])

    def test_expired_discovery_evidence_is_withheld_but_portal_remains(self):
        self.store.record_check("maharashtra-income-notified", last_success_at=(now_utc() - timedelta(days=30)).isoformat())
        result = self.client.post("/query/discovery", json={"goal": "I need an income certificate in Maharashtra"}).json()
        candidate, = result["candidates"]
        self.assertIsNone(candidate["evidence"])
        self.assertTrue(candidate["portal_urls"])

    def test_national_scheme_can_be_discovered_with_a_state_in_the_goal(self):
        for goal in ("Can I get PM-KISAN in Karnataka?", "I need farmer income support in Maharashtra", "Is PM-KISAN in Maharashtra and Karnataka?"):
            with self.subTest(goal=goal):
                candidate, = self.client.post("/query/discovery", json={"goal": goal}).json()["candidates"]
                self.assertEqual(candidate["id"], "central-pm-kisan")
                self.assertEqual(candidate["state"], "India")
                self.assertEqual(candidate["portal_urls"], ["https://pmkisan.gov.in/"])
                self.assertEqual(candidate["evidence"]["section"], "Benefit and scope")

    def test_caste_certificate_discovery_respects_jurisdiction_and_validity_boundary(self):
        candidate, = self.client.post("/query/discovery", json={"goal": "I need a caste certificate in Maharashtra"}).json()["candidates"]
        self.assertEqual(candidate["id"], "mh-caste-certificate")
        self.assertEqual(candidate["evidence"]["section"], "Service and application route")
        for goal in ("I need a caste certificate in Gujarat", "How do I apply for caste certificate validity?"):
            self.assertEqual(self.client.post("/query/discovery", json={"goal": goal}).json()["candidates"], [])

    def test_certificate_discovery_uses_state_and_tumakuru_alias(self):
        for kind in ("income", "caste"):
            for location, prefix in (("Karnataka", "ka"), ("Tumkur", "ka"), ("Maharashtra", "mh")):
                with self.subTest(kind=kind, location=location):
                    candidate, = self.client.post("/query/discovery", json={"goal": f"I need a {kind} certificate in {location}"}).json()["candidates"]
                    self.assertEqual(candidate["id"], f"{prefix}-{kind}-certificate")
            candidates = self.client.post("/query/discovery", json={"goal": f"I need a {kind} certificate"}).json()["candidates"]
            self.assertEqual({item["state"] for item in candidates}, {"Karnataka", "Maharashtra"})
        combined = self.client.post("/query/discovery", json={"goal": "I need a caste and income certificate in Karnataka"}).json()
        self.assertFalse(combined["candidates"])

    def test_outside_ambiguous_and_unmatched_goals_get_clear_boundaries(self):
        cases = (("I need an income certificate in Gujarat", "official portal for the state"),
                 ("I need an income certificate in Gujarat outside Maharashtra", "official portal for the state"),
                 ("Can I apply for a scholarship in Maharashtra or Karnataka?", "Which state"),
                 ("I need a pension", "No supported service"))
        for goal, expected in cases:
            with self.subTest(goal=goal):
                response = self.client.post("/query/discovery", json={"goal": goal})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["candidates"], [])
                self.assertIn(expected, response.json()["message"])
        self.assertEqual(self.client.post("/query/discovery", json={"goal": "  "}).status_code, 422)


class OpenAIContractTests(unittest.TestCase):
    def test_responses_adapter_uses_strict_tools_and_does_not_store_provider_state(self):
        captured = {}
        payload = {"status": "clarification", "service_id": None, "claims": [], "question": "Which service?"}
        response = SimpleNamespace(status="completed", output=[], output_text=json.dumps(payload), usage=SimpleNamespace(input_tokens=12, output_tokens=8), _request_id="synthetic-request")
        class FakeSDK:
            def with_options(self, **kwargs):
                captured["options"] = kwargs
                return self
            def create(self, **kwargs):
                captured.update(kwargs)
                return response
        sdk = FakeSDK()
        sdk.responses = sdk
        gateway = OpenAIGateway(QuerySettings(), client=sdk)
        reply = gateway.respond(instructions="Test", inputs=[{"role": "user", "content": "Test"}], tools=tool_schemas(), schema=AgentAnswer.model_json_schema(), require_tool=True, timeout=10, max_output_tokens=500)
        self.assertFalse(captured["store"])
        self.assertEqual(captured["tool_choice"], "required")
        self.assertFalse(captured["parallel_tool_calls"])
        self.assertTrue(captured["text"]["format"]["strict"])
        self.assertEqual(captured["reasoning"]["effort"], "low")
        self.assertIn("reasoning.encrypted_content", captured["include"])
        self.assertEqual(reply.input_tokens, 12)

    def test_fact_extraction_is_one_bounded_tool_free_call_with_an_exact_excerpt(self):
        requests = []
        response = SimpleNamespace(status="completed", output=[], output_text=json.dumps({"value": 200000, "quote": "two lakh"}), usage=None)

        class FakeSDK:
            def with_options(self, **kwargs):
                self.options = kwargs
                return self

            def create(self, **kwargs):
                requests.append(kwargs)
                return response

        sdk = FakeSDK()
        sdk.responses = sdk
        gateway = OpenAIGateway(QuerySettings(), client=sdk)
        reply = "Our annual income is two lakh rupees."
        self.assertEqual(propose_with_model(gateway, "parent_guardian_annual_income", reply), 200000)
        self.assertEqual(len(requests), 1)
        arguments = requests[0]
        self.assertFalse(arguments["store"])
        self.assertNotIn("tools", arguments)
        self.assertNotIn("tool_choice", arguments)
        self.assertEqual(arguments["max_output_tokens"], 400)
        self.assertEqual(sdk.options, {"timeout": 15, "max_retries": 0})
        self.assertEqual(set(json.loads(arguments["input"][0]["content"])), {"field", "question", "expected_type", "reply"})
        response.output_text = json.dumps({"value": 250000, "quote": "two and a half lakh"})
        self.assertIsNone(propose_with_model(gateway, "parent_guardian_annual_income", reply))

    def test_embedding_adapter_orders_vectors_and_checks_dimensions(self):
        captured = {}
        class FakeSDK:
            def with_options(self, **kwargs):
                return self
            def create(self, **kwargs):
                captured.update(kwargs)
                return SimpleNamespace(data=[SimpleNamespace(index=1, embedding=[0, 1]), SimpleNamespace(index=0, embedding=[1, 0])], usage=SimpleNamespace(total_tokens=7))
        sdk = FakeSDK()
        sdk.embeddings = sdk
        gateway = OpenAIGateway(QuerySettings(embedding_dimensions=2), client=sdk)
        result = gateway.embed(["one", "two"], timeout=10)
        self.assertEqual(result.vectors, [[1, 0], [0, 1]])
        self.assertEqual(captured["dimensions"], 2)
        self.assertEqual(captured["encoding_format"], "float")

    def test_no_key_is_an_explicit_setup_error(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with self.assertRaises(ProviderUnavailable):
                OpenAIGateway(QuerySettings())


class QueryApiTests(QueryFixture):
    def test_status_and_missing_credentials_do_not_use_a_fake_provider(self):
        runtime = QueryRuntime(self.database, self.store)
        application = FastAPI()
        application.include_router(create_query_router(runtime))
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}), TestClient(application) as client:
            status = client.get("/query/status")
            self.assertEqual(status.status_code, 200)
            self.assertFalse(status.json()["configured"])
            self.assertEqual({service["id"] for service in status.json()["services"]},
                             {"mh-income-certificate", "mh-mahadbt-scholarship", "central-pm-kisan", "mh-caste-certificate",
                              "ka-income-certificate", "ka-caste-certificate", "central-pmjay", "central-pmayg",
                              "central-national-scholarship-portal", "ka-gruha-lakshmi"})
            response = client.post("/query", json={"message": "Income certificate"})
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["detail"]["code"], "setup_required")
            self.assertEqual(client.post("/query", json={"message": "Test", "submit": True}).status_code, 422)
            self.assertEqual(client.post("/query", json={"message": "Test", "selected_service_id": "unknown"}).status_code, 422)
        runtime.close()


if __name__ == "__main__":
    unittest.main()
