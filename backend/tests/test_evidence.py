from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import sys
import tempfile
import unittest
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.sqlite import LokSetuStore
from app.core.accounts import Accounts, Credentials, create_account_router
from app.evidence.api import create_evidence_router
from app.evidence.fetch import FetchBlocked, OfficialFetcher
from app.evidence.models import EvidenceReview, ReviewStatus, SourceRegistry, SourceSpec, now_utc
from app.evidence.parsers import ManualReviewRequired, parse_html, parse_pdf
from app.evidence.pipeline import EvidencePipeline
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.storage import LocalSnapshots, S3Snapshots
from app.evidence.store import EvidenceStore, LEASE_DURATION, RefreshLeaseLost
from app.evidence.worker import schedule_due, tick


ROOT = Path(__file__).resolve().parents[2]
HTML = (Path(__file__).parent / "fixtures" / "evidence" / "service.html").read_bytes()


def source(**changes) -> SourceSpec:
    return SourceSpec.model_validate({
        "id": "synthetic-source", "title": "Synthetic service", "url": "https://example.gov.in/service",
        "publisher": "Synthetic test publisher", "service_ids": ["synthetic-service"],
        "jurisdiction": "central", "allowed_hosts": ["example.gov.in"], "access_mode": "fetch",
        "policy_url": "https://example.gov.in/policy", "policy_checked_on": now_utc().date().isoformat(),
        "reuse_allowed": True, "factual_notes_allowed": True, **changes,
    })


def registry(item: SourceSpec) -> SourceRegistry:
    return SourceRegistry(version="test", reviewed_on=now_utc().date(), sources=[item])


def resolver(host, port, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


class FakeTime:
    value = 100.0

    def clock(self):
        return self.value

    def sleep(self, duration):
        self.value += duration


def fetcher(handler, *, resolve=resolver):
    timer = FakeTime()
    return OfficialFetcher(client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=timer.sleep, clock=timer.clock, resolver=resolve)


def pdf_bytes(*texts: str, encrypt: bool = False) -> bytes:
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        if text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypt:
        writer.encrypt("synthetic-test-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class EvidenceParserTests(unittest.TestCase):
    def test_html_preserves_provenance_and_unicode_without_boilerplate(self):
        parsed = parse_html(HTML)
        texts = " ".join(item.text for item in parsed.sections)
        self.assertIn("Identity evidence", texts)
        self.assertIn("ಆದಾಯ", texts)
        self.assertTrue(any(item.section.endswith("/ table") and "Field | Value" in item.text for item in parsed.sections))
        self.assertTrue(any(item.section == "Documents" for item in parsed.sections))
        self.assertNotIn("Navigation", texts)
        self.assertNotIn("SECRET_SCRIPT_VALUE", texts)
        self.assertNotIn("PRIVATE_FORM_VALUE", texts)
        self.assertNotIn("Footer", texts)
        self.assertEqual(parsed.sha256, parse_html(HTML).sha256)

    def test_challenge_or_empty_html_requires_manual_handling(self):
        for content in (b"<html><title>Access Denied</title></html>", b"<html><body><div id='app'></div></body></html>"):
            with self.subTest(content=content), self.assertRaises(ManualReviewRequired):
                parse_html(content)

    def test_pdf_preserves_page_numbers(self):
        parsed = parse_pdf(pdf_bytes("First synthetic page", "Second synthetic page"))
        self.assertEqual([item.page for item in parsed.sections], [1, 2])
        self.assertIn("First synthetic page", parsed.sections[0].text)

    def test_scanned_encrypted_and_corrupt_pdf_require_review(self):
        for content in (pdf_bytes(""), pdf_bytes("Secret", encrypt=True), b"%PDF-invalid"):
            with self.subTest(size=len(content)), self.assertRaises(ManualReviewRequired):
                parse_pdf(content)


class EvidenceFetchTests(unittest.TestCase):
    def test_policy_denial_performs_no_requests(self):
        calls = []
        engine = fetcher(lambda request: calls.append(request))
        with self.assertRaises(FetchBlocked):
            engine.fetch(source(access_mode="permission_required", reuse_allowed=False))
        self.assertEqual(calls, [])
        engine.client.close()

    def test_policy_and_registry_validation(self):
        with self.assertRaises(ValidationError):
            source(reuse_allowed=False)
        with self.assertRaises(ValidationError):
            source(url="https://localhost/service", allowed_hosts=["localhost"])
        with self.assertRaises(ValidationError):
            SourceRegistry(version="test", reviewed_on=now_utc().date(), sources=[source(), source()])

    def test_expired_policy_is_blocked_before_network(self):
        engine = fetcher(lambda request: self.fail("Expired policies must not perform requests"))
        with self.assertRaisesRegex(FetchBlocked, "older than"):
            engine.fetch(source(policy_checked_on=(now_utc().date() - timedelta(days=181)).isoformat()))
        engine.client.close()

    def test_robots_failure_and_disallow_block_source(self):
        for status, body in ((403, b""), (200, b"User-agent: *\nDisallow: /service"), (200, b"<html>Challenge</html>")):
            calls = []
            def handler(request):
                calls.append(str(request.url))
                return httpx.Response(status, content=body)
            engine = fetcher(handler)
            with self.subTest(status=status, body=body), self.assertRaises(FetchBlocked):
                engine.fetch(source())
            self.assertEqual(calls, ["https://93.184.216.34/robots.txt"])
            engine.client.close()

    def test_conditional_requests_and_crawl_delay(self):
        seen = []
        def handler(request):
            seen.append(request)
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nCrawl-delay: 5\nAllow: /")
            return httpx.Response(304, headers={"etag": '"revision-1"'})
        engine = fetcher(handler)
        result = engine.fetch(source(), etag='"revision-1"')
        self.assertEqual(result.status_code, 304)
        self.assertEqual(seen[-1].headers["if-none-match"], '"revision-1"')
        self.assertEqual(seen[-1].url.host, "93.184.216.34")
        self.assertEqual(seen[-1].headers["host"], "example.gov.in")
        self.assertEqual(seen[-1].extensions["sni_hostname"], "example.gov.in")
        self.assertEqual(engine.clock(), 105)
        engine.client.close()

    def test_redirect_rechecks_robots_target_path(self):
        calls = []
        def handler(request):
            calls.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /private")
            return httpx.Response(302, headers={"location": "/private"})
        engine = fetcher(handler)
        with self.assertRaisesRegex(FetchBlocked, "disallows"):
            engine.fetch(source())
        self.assertNotIn("/private", calls)
        engine.client.close()

    def test_external_redirect_and_private_dns_are_blocked(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(302, headers={"location": "https://unregistered.gov.in/private"})
        engine = fetcher(handler)
        with self.assertRaisesRegex(FetchBlocked, "approved HTTPS hosts"):
            engine.fetch(source())
        engine.client.close()
        private = fetcher(handler, resolve=lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
        with self.assertRaisesRegex(FetchBlocked, "public IP"):
            private.fetch(source())
        private.client.close()

    def test_retries_are_bounded_and_retry_after_is_honored(self):
        requests = []
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            requests.append(request)
            return httpx.Response(503, headers={"Retry-After": "3"})
        engine = fetcher(handler)
        with self.assertRaisesRegex(FetchBlocked, "unavailable"):
            engine.fetch(source())
        self.assertEqual(len(requests), 3)
        engine.client.close()

    def test_pinned_connection_can_retry_an_alternate_public_address(self):
        seen = []
        def handler(request):
            seen.append(request.url.host)
            if ":" in request.url.host:
                raise httpx.ConnectError("Synthetic IPv6 unavailable", request=request)
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(200, headers={"content-type": "text/html"}, content=HTML)
        def multiple_addresses(host, port, **kwargs):
            return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700:4700::1111", port, 0, 0)), *resolver(host, port)]
        engine = fetcher(handler, resolve=multiple_addresses)
        self.assertEqual(engine.fetch(source()).status_code, 200)
        self.assertIn("2606:4700:4700::1111", seen)
        self.assertIn("93.184.216.34", seen)
        engine.client.close()

    def test_oversized_or_unsupported_body_is_blocked(self):
        for media_type, content in (("application/json", b"{}"), ("text/html", b"x" * (20 * 1024 * 1024 + 1))):
            def handler(request):
                return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, headers={"content-type": media_type}, content=content)
            engine = fetcher(handler)
            with self.subTest(media_type=media_type), self.assertRaises(FetchBlocked):
                engine.fetch(source())
            engine.client.close()


class EvidenceFixture(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = EvidenceStore(LokSetuStore(self.root / "test.sqlite3"))
        self.source = source()
        self.registry = registry(self.source)
        self.body = HTML
        self.status = 200
        self.headers = {"content-type": "text/html", "etag": '"test"'}
        self.requests = []
        def handler(request):
            self.requests.append(request)
            return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(self.status, headers=self.headers, content=self.body if self.status == 200 else b"")
        self.fetcher = fetcher(handler)
        self.pipeline = EvidencePipeline(self.store, LocalSnapshots(self.root / "snapshots"), self.fetcher)

    def tearDown(self):
        self.fetcher.client.close()
        self.temporary.cleanup()

    def approve(self, document_id, *, digest=None, decision=ReviewStatus.APPROVED):
        document = self.store.document(document_id)
        self.store.review(EvidenceReview(
            id="review-" + os.urandom(8).hex(), document_id=document_id,
            content_sha256=digest or document.content_sha256, decision=decision,
            reviewer="synthetic-test-reviewer", review_method="assisted",
            notes="Synthetic fixture reviewed for pipeline tests only.", reviewed_at=now_utc(),
        ))


class EvidenceWorkflowTests(EvidenceFixture):
    def test_refresh_review_change_rejection_and_reversion(self):
        first = self.pipeline.refresh(self.source)
        self.assertEqual(first["status"], "pending_review")
        self.assertEqual(self.store.published(self.registry), [])
        self.approve(first["document_id"])
        self.assertEqual(len(self.store.published(self.registry)), 1)

        self.status = 304
        self.assertEqual(self.pipeline.refresh(self.source)["status"], "unchanged")
        self.assertEqual(len(self.store.documents()), 1)
        self.status = 200
        self.body = HTML.replace(b"Income statement", b"Changed income statement")
        changed = self.pipeline.refresh(self.source)
        self.assertEqual(self.store.published(self.registry), [])
        self.assertIn("Changed income statement", self.pipeline.diff(changed["document_id"])["diff"])
        self.approve(changed["document_id"], decision=ReviewStatus.REJECTED)
        self.assertEqual(self.store.published(self.registry), [])

        self.body = HTML
        reverted = self.pipeline.refresh(self.source)
        self.assertEqual(reverted["status"], "pending_review")
        self.assertNotEqual(reverted["document_id"], first["document_id"])
        self.assertEqual(self.store.published(self.registry), [])

    def test_hash_mismatch_stale_review_and_repeated_decision_are_rejected(self):
        first = self.pipeline.refresh(self.source)
        with self.assertRaisesRegex(ValueError, "hash"):
            self.approve(first["document_id"], digest="f" * 64)
        self.body = HTML.replace(b"Income statement", b"Updated income statement")
        changed = self.pipeline.refresh(self.source)
        with self.assertRaisesRegex(ValueError, "latest"):
            self.approve(first["document_id"])
        self.approve(changed["document_id"])
        with self.assertRaisesRegex(ValueError, "final review"):
            self.approve(changed["document_id"])

    def test_expired_or_failed_source_is_not_published(self):
        first = self.pipeline.refresh(self.source)
        self.approve(first["document_id"])
        self.store.record_check(self.source.id, last_success_at=(now_utc() - timedelta(days=8)).isoformat())
        self.assertEqual(self.store.published(self.registry), [])
        self.store.record_check(self.source.id, last_success_at=now_utc().isoformat(), error="Temporary failure")
        self.assertEqual(self.store.published(self.registry), [])
        self.assertEqual(len(self.store.published(self.registry, include_stale=True)), 1)

    def test_manual_notes_are_pending_and_have_distinct_capture_method(self):
        document = self.pipeline.import_note(
            self.source, [{"section": "Fact", "text": "Synthetic note, not an original source snapshot."}],
            verified_at=now_utc(), scope="Synthetic test scope.",
        )
        self.assertEqual(document.capture_method, "manual_note")
        self.assertEqual(document.media_type, "text/plain")
        self.assertEqual(self.store.published(self.registry), [])
        content = self.pipeline.snapshots.read(document.raw_object_uri)
        self.assertEqual(hashlib.sha256(content).hexdigest(), document.content_sha256)

    def test_jobs_prevent_overlap_and_persist_source_failures(self):
        first = self.store.create_job([self.source.id])
        with self.assertRaisesRegex(ValueError, "already active"):
            self.store.create_job([self.source.id])
        self.pipeline.run_job(first.id, self.registry)
        finished = self.store.job(first.id)
        self.assertEqual(finished.status, "completed")
        self.assertEqual(finished.results[0]["status"], "pending_review")
        self.assertIsNotNone(finished.finished_at)
        second = self.store.create_job([self.source.id])
        self.assertEqual(self.store.recover_job(second.id).status, "failed")

    def test_scheduler_triages_policies_and_manual_tasks_do_not_refresh_evidence(self):
        clock = now_utc()
        self.store.clock = lambda: clock
        manual = source(id="manual-source", access_mode="manual_review", reuse_allowed=False, refresh_hours=24)
        expired = source(id="review-policy", policy_checked_on=(clock.date() - timedelta(days=181)).isoformat())
        permission = source(id="permission-source", access_mode="permission_required", reuse_allowed=False)
        handoff = source(id="handoff-source", access_mode="official_handoff", reuse_allowed=False)
        registered = SourceRegistry(version="test", reviewed_on=clock.date(), sources=[manual, expired, permission, handoff, self.source])
        old = (clock - timedelta(days=2)).isoformat()
        self.store.record_check(manual.id, last_success_at=old)
        queued = tick(self.pipeline, registered, schedule_only=True)
        self.assertEqual(self.store.job(queued["queued_job_id"]).source_ids, [self.source.id])
        tasks = self.store.review_tasks()
        self.assertEqual({(task.source_id, task.kind) for task in tasks},
                         {(manual.id, "source_recheck"), (expired.id, "access_review")})
        self.assertEqual(self.store.state(manual.id)["last_success_at"], old)
        self.assertEqual(self.requests, [])
        restarted = EvidenceStore(self.store.database, clock=self.store.clock)
        repeated = schedule_due(restarted, registered)
        self.assertIsNone(repeated["queued_job_id"])
        self.assertEqual(set(repeated["review_task_ids"]), set(queued["review_task_ids"]))

        note = self.pipeline.import_note(manual, [{"section": "Synthetic guidance", "text": "Reviewed factual note for the fixture."}],
                                         verified_at=clock, scope="Synthetic manually verified note")
        self.assertEqual(len([task for task in self.store.review_tasks() if task.source_id == manual.id]), 2)
        self.approve(note.id)
        completed = self.store.review_tasks(status="completed")
        self.assertEqual({task.kind for task in completed if task.source_id == manual.id}, {"source_recheck", "document_review"})
        self.assertTrue(all(task.document_id == note.id for task in completed))

    def test_durable_worker_retries_with_server_delay_and_preserves_attempts_on_restart(self):
        clock = now_utc()
        self.store.clock = lambda: clock
        self.status, self.headers = 503, {"Retry-After": "120"}
        result = tick(self.pipeline, self.registry)["processed_job"]
        job = self.store.job(result["id"])
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.run_after, clock + timedelta(seconds=120))
        self.assertEqual(job.attempts[0].result["status"], "unavailable")
        first_request_count = len(self.requests)
        clock += timedelta(seconds=60)
        self.assertNotIn("processed_job", tick(self.pipeline, self.registry))
        self.assertEqual(len(self.requests), first_request_count)

        clock += timedelta(seconds=61)
        self.status, self.headers = 200, {"content-type": "text/html"}
        restarted = EvidenceStore(self.store.database, clock=self.store.clock)
        pipeline = EvidencePipeline(restarted, self.pipeline.snapshots, self.fetcher)
        result = tick(pipeline, self.registry)["processed_job"]
        self.assertEqual(result["id"], job.id)
        self.assertEqual(result["status"], "completed")
        self.assertEqual([attempt["result"]["status"] for attempt in result["attempts"]], ["unavailable", "pending_review"])
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(restarted.review_tasks()[0].document_id, result["results"][0]["document_id"])

    def test_worker_honors_server_delay_past_the_next_regular_refresh(self):
        clock = now_utc()
        self.store.clock = lambda: clock
        self.source = self.source.model_copy(update={"refresh_hours": 1})
        self.registry = registry(self.source)
        self.status, self.headers = 503, {"Retry-After": "7200"}
        result = tick(self.pipeline, self.registry)["processed_job"]
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(self.store.active_job_id())
        request_count = len(self.requests)

        clock += timedelta(hours=1, minutes=1)
        self.assertIsNone(schedule_due(self.store, self.registry)["queued_job_id"])
        manual_job = self.store.create_job([self.source.id])
        self.pipeline.run_job(manual_job.id, self.registry)
        self.assertEqual(len(self.requests), request_count)

        clock += timedelta(hours=1)
        self.status, self.headers = 200, {"content-type": "text/html"}
        result = tick(self.pipeline, self.registry)["processed_job"]
        self.assertEqual(result["results"][0]["status"], "pending_review")

    def test_expired_worker_is_fenced_after_another_worker_claims_job(self):
        clock = now_utc()
        self.store.clock = lambda: clock
        job = self.store.create_job([self.source.id])
        first = self.store.claim_job(job.id)
        self.assertTrue(self.store.start_attempt(first, self.source.id))
        restarted = EvidenceStore(self.store.database, clock=self.store.clock)
        self.assertIsNone(restarted.claim_job(job.id))
        clock += LEASE_DURATION
        second = restarted.claim_job(job.id)
        self.assertIsNotNone(second)
        self.assertEqual(restarted.job(job.id).attempts[0].result["status"], "interrupted")
        with self.assertRaises(RefreshLeaseLost):
            self.store.record_check(self.source.id, lease=first, last_status="stale_write")
        self.assertNotIn("last_status", self.store.state(self.source.id))
        self.assertTrue(restarted.start_attempt(second, self.source.id))
        restarted.finish_attempt(second, self.source.id, {"source_id": self.source.id, "status": "unchanged"})
        self.assertEqual(restarted.finish_job(second).status, "completed")

    def test_registry_identity_changes_withhold_old_evidence_and_validators(self):
        first = self.pipeline.refresh(self.source)
        self.approve(first["document_id"])
        changed_source = source(url="https://example.gov.in/different-service", publisher="Different synthetic publisher")
        self.assertEqual(self.store.published(registry(changed_source)), [])
        changed = self.pipeline.refresh(changed_source)
        self.assertEqual(changed["status"], "pending_review")
        self.assertNotEqual(first["document_id"], changed["document_id"])
        self.assertNotIn("if-none-match", self.requests[-1].headers)

    def test_unsolicited_304_cannot_refresh_manual_notes(self):
        document = self.pipeline.import_note(
            self.source, [{"section": "Fact", "text": "A synthetic fact checked manually."}],
            verified_at=now_utc() - timedelta(hours=1), scope="Synthetic manual review only.",
        )
        self.approve(document.id)
        previous_check = self.store.state(self.source.id)["last_success_at"]
        self.status = 304
        result = self.pipeline.refresh(self.source)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(self.store.state(self.source.id)["last_success_at"], previous_check)

    def test_export_reseed_preserves_unchanged_response_freshness(self):
        with patch("app.evidence.pipeline.now_utc", return_value=now_utc() - timedelta(days=8)):
            first = self.pipeline.refresh(self.source)
        self.approve(first["document_id"])
        self.assertEqual(self.store.published(self.registry), [])
        self.status = 304
        self.assertEqual(self.pipeline.refresh(self.source)["status"], "unchanged")
        exported = self.store.export(self.registry, self.registry.model_dump_json().encode())
        fresh_store = EvidenceStore(LokSetuStore(self.root / "reseed.sqlite3"))
        seed_publication(fresh_store, exported)
        self.assertEqual(len(fresh_store.published(self.registry)), 1)
        self.assertEqual(self.store.state(self.source.id)["last_success_at"], fresh_store.state(self.source.id)["last_success_at"])

    def test_rate_limit_reservations_survive_new_store_instances(self):
        with patch("app.evidence.store.time.time", return_value=1000):
            self.assertEqual(self.store.reserve_request("example.gov.in", 5), 0)
            another = EvidenceStore(LokSetuStore(self.root / "test.sqlite3"))
            self.assertEqual(another.reserve_request("example.gov.in", 2), 5)
            self.assertEqual(another.reserve_request("example.gov.in", 2), 10)

    def test_new_crawl_delay_applies_to_the_next_request(self):
        with patch("app.evidence.store.time.time", return_value=1000):
            self.assertEqual(self.store.reserve_request("example.gov.in", 2), 0)
            self.assertEqual(self.store.reserve_request("example.gov.in", 10), 10)

    def test_optional_null_pages_reproduce_the_same_note_hash(self):
        verified = now_utc()
        fields = {"section": "Fact", "text": "Synthetic factual note."}
        first = self.pipeline.import_note(self.source, [fields], verified_at=verified, scope="Synthetic scope.")
        second = self.pipeline.import_note(self.source, [{**fields, "page": None}], verified_at=verified, scope="Synthetic scope.")
        self.assertEqual(first.content_sha256, second.content_sha256)

    def test_manual_note_source_identity_change_creates_an_unreviewed_revision(self):
        verified = now_utc()
        sections = [{"section": "Fact", "text": "Synthetic factual note."}]
        original = self.pipeline.import_note(self.source, sections, verified_at=verified, scope="Synthetic scope.")
        self.approve(original.id)
        changed_source = source(url="https://example.gov.in/changed-source")
        changed = self.pipeline.import_note(changed_source, sections, verified_at=verified, scope="Synthetic scope.")
        self.assertNotEqual(original.id, changed.id)
        self.assertEqual(changed.review_status, ReviewStatus.PENDING)
        self.assertEqual(self.store.published(registry(changed_source)), [])


class EvidenceStorageAndPublicationTests(unittest.TestCase):
    def test_local_snapshot_paths_are_confined(self):
        with tempfile.TemporaryDirectory() as temporary:
            storage = LocalSnapshots(Path(temporary))
            uri = storage.put(b"synthetic", "text/html")
            self.assertEqual(uri, storage.put(b"synthetic", "text/html"))
            self.assertEqual(storage.read(uri), b"synthetic")
            for invalid in ("snapshot://../private", "snapshot://..\\private", "file:///etc/passwd"):
                with self.subTest(uri=invalid), self.assertRaises(ValueError):
                    storage.read(invalid)

    def test_s3_snapshots_are_encrypted_and_prefix_bound(self):
        class FakeS3:
            def put_object(self, **kwargs):
                self.saved = kwargs
            def get_object(self, **kwargs):
                return {"Body": BytesIO(self.saved["Body"])}
        client = FakeS3()
        storage = S3Snapshots("test-bucket", "sources", client)
        uri = storage.put(b"synthetic", "text/html")
        self.assertEqual(client.saved["ServerSideEncryption"], "AES256")
        self.assertEqual(storage.read(uri), b"synthetic")
        with self.assertRaises(ValueError):
            storage.read("s3://other-bucket/sources/file")

    def test_committed_publication_covers_ten_services_and_seeds_idempotently(self):
        registered = load_registry()
        bundle = load_publication(DEFAULT_PUBLICATION, registered, DEFAULT_REGISTRY.read_bytes())
        services = {service for document in bundle.documents for service in document.service_ids}
        self.assertEqual(len(services), 10)
        self.assertEqual(len(bundle.documents), 17)
        self.assertTrue(all(document.capture_method == "manual_note" for document in bundle.documents))
        self.assertTrue(all(review.review_method == "assisted" for review in bundle.reviews))
        with tempfile.TemporaryDirectory() as temporary:
            store = EvidenceStore(LokSetuStore(Path(temporary) / "seed.sqlite3"))
            self.assertEqual(seed_publication(store, bundle), 17)
            self.assertEqual(seed_publication(store, bundle), 0)
            # Archived publication should remain inspectable after its freshness window.
            self.assertEqual(len(store.published(registered, include_stale=True)), 17)
            store.record_check("pib-pm-kisan-verification", error="Synthetic withdrawal")
            exported = store.export(registered, DEFAULT_REGISTRY.read_bytes(), include_stale=True)
            self.assertEqual(len(exported.documents), 16)
            self.assertNotIn("pib-pm-kisan-verification", exported.source_checks)

    def test_publication_refresh_preserves_a_local_human_review(self):
        registered = load_registry()
        bundle = load_publication(DEFAULT_PUBLICATION, registered, DEFAULT_REGISTRY.read_bytes())
        sources = {source.id: source for source in registered.sources}
        with tempfile.TemporaryDirectory() as temporary:
            store = EvidenceStore(LokSetuStore(Path(temporary) / "seed.sqlite3"))
            pipeline = EvidencePipeline(store, LocalSnapshots(Path(temporary) / "snapshots"), None)
            previous_ids = {}
            updated_ids = {}
            for source_id, method in (("satara-income-checklist", "assisted"), ("mahadbt-year-notice", "human")):
                current = next(document for document in bundle.documents if document.source_id == source_id)
                approval = next(review for review in bundle.reviews if review.document_id == current.id)
                checked_at = current.checked_at - timedelta(days=1)
                chunks = sorted((chunk for chunk in bundle.chunks if chunk.document_id == current.id), key=lambda chunk: chunk.ordinal)
                previous = pipeline.import_note(sources[source_id], [{"section": chunk.section, "text": chunk.text} for chunk in chunks],
                                                verified_at=checked_at, scope="Previous reviewed scope", language=current.language)
                store.review(EvidenceReview(id=f"previous-{source_id}", document_id=previous.id, content_sha256=previous.content_sha256,
                                            decision=ReviewStatus.APPROVED, reviewer=approval.reviewer, review_method=method,
                                            notes="Approved previous factual capture", reviewed_at=checked_at))
                previous_ids[source_id] = previous.id
                updated_ids[source_id] = current.id
            self.assertEqual(seed_publication(store, bundle), len(bundle.documents) - 1)
            self.assertEqual(store.state("satara-income-checklist")["active_document_id"], updated_ids["satara-income-checklist"])
            self.assertEqual(store.state("mahadbt-year-notice")["active_document_id"], previous_ids["mahadbt-year-notice"])
            self.assertEqual(store.document(previous_ids["satara-income-checklist"]).review_status, ReviewStatus.APPROVED)
            self.assertEqual(seed_publication(store, bundle), 0)

    def test_publication_rejects_tampered_manifest_or_chunk(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "publication.json"
            content = DEFAULT_PUBLICATION.read_bytes()
            path.write_bytes(content + b" ")
            manifest = json.loads(DEFAULT_PUBLICATION.with_suffix(".manifest.json").read_text())
            path.with_suffix(".manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "digest"):
                load_publication(path, load_registry(), DEFAULT_REGISTRY.read_bytes())
            payload = json.loads(content)
            payload["chunks"][0]["text"] = "Tampered source fact"
            modified = json.dumps(payload).encode()
            path.write_bytes(modified)
            manifest["sha256"] = hashlib.sha256(modified).hexdigest()
            path.with_suffix(".manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "digest"):
                load_publication(path, load_registry(), DEFAULT_REGISTRY.read_bytes())

    def test_publication_rejects_false_review_methods_or_citation_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "publication.json"
            original_content = DEFAULT_PUBLICATION.read_bytes()
            original_manifest = json.loads(DEFAULT_PUBLICATION.with_suffix(".manifest.json").read_text())
            path.write_bytes(original_content)
            manifest = dict(original_manifest, review_methods=["human"])
            path.with_suffix(".manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "manifest metadata"):
                load_publication(path, load_registry(), DEFAULT_REGISTRY.read_bytes())
            payload = json.loads(original_content)
            payload["documents"][0]["final_url"] = "https://not-official.example/claim"
            modified = json.dumps(payload).encode()
            path.write_bytes(modified)
            manifest = dict(original_manifest, sha256=hashlib.sha256(modified).hexdigest())
            path.with_suffix(".manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "provenance"):
                load_publication(path, load_registry(), DEFAULT_REGISTRY.read_bytes())


class EvidenceApiTests(EvidenceFixture):
    def test_admin_authentication_and_publication_contract(self):
        application = FastAPI()
        application.include_router(create_evidence_router(self.store, registry=self.registry))
        with TestClient(application) as client:
            with patch.dict(os.environ, {"LOKSETU_ADMIN_TOKEN": ""}):
                self.assertEqual(client.get("/admin/evidence/sources").status_code, 503)
            with patch.dict(os.environ, {"LOKSETU_ADMIN_TOKEN": "synthetic-admin-token"}):
                self.assertEqual(client.get("/admin/evidence/sources").status_code, 401)
                auth = {"Authorization": "Bearer synthetic-admin-token"}
                self.assertEqual(client.get("/admin/evidence/sources", headers=auth).status_code, 200)
                first = self.pipeline.refresh(self.source)
                self.assertEqual(client.get("/evidence").json()["documents"], [])
                document = self.store.document(first["document_id"])
                payload = {"content_sha256": document.content_sha256, "decision": "approved", "reviewer": "test-admin", "review_method": "assisted", "notes": "Synthetic fixture reviewed for API contract."}
                response = client.post(f"/admin/evidence/documents/{document.id}/reviews", headers=auth, json=payload)
                self.assertEqual(response.status_code, 201, response.text)
                published = client.get("/evidence?service_id=synthetic-service").json()
                self.assertEqual(len(published["documents"]), 1)
                self.assertNotIn("raw_object_uri", published["documents"][0])
                self.assertEqual(client.get("/evidence?service_id=unknown").status_code, 404)
                self.assertEqual(client.post("/admin/evidence/refresh-jobs", headers=auth, json={"source_ids": ["unregistered"]}).status_code, 422)
                self.assertEqual(client.post("/admin/evidence/refresh-jobs", headers=auth, json={"source_ids": [self.source.id], "url": "https://localhost"}).status_code, 422)
                with patch("app.evidence.api.OfficialFetcher", side_effect=AssertionError("The API only queues work")):
                    queued = client.post("/admin/evidence/refresh-jobs", headers=auth, json={"source_ids": [self.source.id]})
                self.assertEqual(queued.status_code, 202)
                self.assertEqual(self.store.job(queued.json()["id"]).status, "queued")
                self.assertEqual(client.get("/admin/evidence/review-tasks?status=completed", headers=auth).json()["tasks"][0]["decision"], "approved")

    def test_evidence_administration_uses_account_role_and_review_identity(self):
        accounts = Accounts(self.store.database)
        accounts.register(Credentials(username="evidence-operator", password="fictional-admin-secret"), role="admin")
        app = FastAPI()
        app.include_router(create_account_router(accounts))
        app.include_router(create_evidence_router(self.store, registry=self.registry, accounts=accounts))
        candidate = self.pipeline.refresh(self.source)
        document = self.store.document(candidate["document_id"])
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/auth/register", json={"username": "evidence-citizen", "password": "fictional-citizen-secret"})
            self.assertEqual(client.get("/admin/evidence/review-tasks").status_code, 403)
            client.post("/auth/login", json={"username": "evidence-operator", "password": "fictional-admin-secret"})
            pending = client.get("/admin/evidence/review-tasks").json()["tasks"]
            self.assertEqual(pending[0]["document_id"], document.id)
            reviewed = client.post(f"/admin/evidence/documents/{document.id}/reviews", json={
                "content_sha256": document.content_sha256, "decision": "approved", "reviewer": "other-person",
                "review_method": "human", "notes": "Reviewed the fictional policy fixture for this test.",
            })
            self.assertEqual(reviewed.status_code, 201)
            self.assertEqual(reviewed.json()["reviewer"], "evidence-operator")

    def test_real_application_starts_with_publication_and_excludes_research_routes(self):
        with patch.dict(os.environ, {"LOKSETU_DB_PATH": str(self.root / "application.sqlite3"), "LOKSETU_EVIDENCE_REGISTRY": str(DEFAULT_REGISTRY)}):
            specification = importlib.util.spec_from_file_location("loksetu_main_contract", ROOT / "backend" / "app" / "main.py")
            module = importlib.util.module_from_spec(specification)
            specification.loader.exec_module(module)
            with TestClient(module.app) as client:
                health = client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["runtime_mode"], "deterministic")
                self.assertEqual(client.get("/evidence").status_code, 200)
                self.assertEqual(client.get("/services/mh-income-certificate").status_code, 200)
                self.assertEqual(client.post("/chat", json={}).status_code, 404)
                self.assertEqual(client.post("/applications/fake/submit", json={}).status_code, 404)
                self.assertEqual(client.get("/applications/fake").status_code, 404)
                self.assertEqual(client.get("/audit/fake").status_code, 404)
                origin = {"Origin": "http://127.0.0.1:5173"}
                oversized = client.post("/query", content=b" " * (256 * 1024 + 1), headers=origin)
                self.assertEqual(oversized.status_code, 413)
                self.assertEqual(oversized.headers["access-control-allow-origin"], origin["Origin"])
                self.assertEqual(oversized.headers["cache-control"], "private, no-store")
                self.assertIn("app;dur=", health.headers["server-timing"])


if __name__ == "__main__":
    unittest.main()
