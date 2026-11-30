from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from app.db.sqlite import LokSetuStore
from app.evidence.models import (
    EvidenceChunk, EvidenceReview, PublishedEvidence, RefreshJob, ReviewStatus,
    SourceDocument, SourceRegistry, document_matches_source, now_utc,
)


class EvidenceStore:
    def __init__(self, database: LokSetuStore):
        self.database = database
        with database.session() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS evidence_documents (
                    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_source ON evidence_documents(source_id);
                CREATE TABLE IF NOT EXISTS evidence_chunks (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_document ON evidence_chunks(document_id);
                CREATE TABLE IF NOT EXISTS evidence_source_state (
                    source_id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_reviews (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_jobs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_host_requests (
                    host TEXT PRIMARY KEY, next_allowed_at REAL NOT NULL, interval_seconds REAL NOT NULL
                );
            """)

    def state(self, source_id: str) -> dict[str, Any]:
        with self.database.session() as connection:
            row = connection.execute(
                "SELECT payload FROM evidence_source_state WHERE source_id = ?", (source_id,),
            ).fetchone()
        return json.loads(row["payload"]) if row else {"source_id": source_id}

    def document(self, document_id: str) -> SourceDocument:
        with self.database.session() as connection:
            row = connection.execute("SELECT payload FROM evidence_documents WHERE id = ?", (document_id,)).fetchone()
        if not row:
            raise KeyError(document_id)
        return SourceDocument.model_validate_json(row["payload"])

    def documents(self) -> list[SourceDocument]:
        with self.database.session() as connection:
            rows = connection.execute("SELECT payload FROM evidence_documents ORDER BY source_id, id").fetchall()
        return [SourceDocument.model_validate_json(row["payload"]) for row in rows]

    def chunks(self, document_id: str) -> list[EvidenceChunk]:
        with self.database.session() as connection:
            rows = connection.execute("SELECT payload FROM evidence_chunks WHERE document_id = ?", (document_id,)).fetchall()
        return sorted((EvidenceChunk.model_validate_json(row["payload"]) for row in rows), key=lambda item: item.ordinal)

    def record_check(self, source_id: str, *, checked_at: datetime | None = None, **values: Any) -> None:
        state = self.state(source_id)
        state.update(values, last_checked_at=(checked_at or now_utc()).isoformat())
        with self.database.session() as connection:
            self._state(connection, source_id, state)

    @staticmethod
    def _state(connection, source_id: str, state: dict[str, Any]) -> None:
        connection.execute(
            "INSERT INTO evidence_source_state(source_id, payload) VALUES (?, ?) "
            "ON CONFLICT(source_id) DO UPDATE SET payload = excluded.payload",
            (source_id, json.dumps(state)),
        )

    def save_document(self, document: SourceDocument, chunks: list[EvidenceChunk]) -> None:
        if any(chunk.document_id != document.id or chunk.source_id != document.source_id for chunk in chunks):
            raise ValueError("Chunk provenance must match its document")
        state = self.state(document.source_id)
        state.update(
            latest_document_id=document.id, last_checked_at=document.checked_at.isoformat(),
            last_success_at=document.checked_at.isoformat(),
            last_status="fetched" if document.capture_method == "http" else "manual_note", error=None,
        )
        with self.database.session() as connection:
            self._insert_document(connection, document, chunks)
            self._state(connection, document.source_id, state)

    @staticmethod
    def _insert_document(connection, document: SourceDocument, chunks: list[EvidenceChunk]) -> None:
        connection.execute(
            "INSERT INTO evidence_documents(id, source_id, payload) VALUES (?, ?, ?)",
            (document.id, document.source_id, document.model_dump_json()),
        )
        connection.executemany(
            "INSERT INTO evidence_chunks(id, document_id, payload) VALUES (?, ?, ?)",
            [(chunk.id, document.id, chunk.model_dump_json()) for chunk in chunks],
        )

    def seed_reviewed_document(self, document: SourceDocument, chunks: list[EvidenceChunk],
                               review: EvidenceReview, checked_at: datetime) -> bool:
        """Import a validated bundle record, or advance an unchanged assisted note."""
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT payload FROM evidence_source_state WHERE source_id = ?",
                                     (document.source_id,)).fetchone()
            state = json.loads(row["payload"]) if row else {"source_id": document.source_id}
            latest = state.get("latest_document_id")
            if latest:
                if (latest == document.id or latest != state.get("active_document_id")
                        or state.get("error") or document.capture_method != "manual_note"
                        or checked_at <= datetime.fromisoformat(state["last_checked_at"])):
                    return False
                previous = SourceDocument.model_validate_json(connection.execute(
                    "SELECT payload FROM evidence_documents WHERE id = ?", (latest,),
                ).fetchone()["payload"])
                if (previous.capture_method != "manual_note" or previous.extracted_sha256 != document.extracted_sha256
                        or previous.language != document.language or review.review_method != "assisted"):
                    return False
                approvals = connection.execute("SELECT payload FROM evidence_reviews WHERE document_id = ?", (latest,))
                old_reviews = [EvidenceReview.model_validate_json(item["payload"]) for item in approvals]
                if not any(item.review_method == "assisted" and item.reviewer == review.reviewer
                           and item.decision == ReviewStatus.APPROVED for item in old_reviews):
                    return False
                if connection.execute("SELECT 1 FROM evidence_documents WHERE id = ?", (document.id,)).fetchone():
                    return False
            self._insert_document(connection, document, chunks)
            connection.execute("INSERT INTO evidence_reviews(id, document_id, payload) VALUES (?, ?, ?)",
                               (review.id, document.id, review.model_dump_json()))
            state.update(latest_document_id=document.id, active_document_id=document.id,
                         last_checked_at=checked_at.isoformat(), last_success_at=checked_at.isoformat(),
                         last_status="manual_note" if document.capture_method == "manual_note" else "fetched", error=None)
            self._state(connection, document.source_id, state)
            return True

    def review(self, review: EvidenceReview) -> None:
        if review.decision == ReviewStatus.PENDING:
            raise ValueError("A review must approve or reject")
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT payload FROM evidence_documents WHERE id = ?", (review.document_id,)).fetchone()
            if not row:
                raise KeyError(review.document_id)
            document = SourceDocument.model_validate_json(row["payload"])
            state_row = connection.execute("SELECT payload FROM evidence_source_state WHERE source_id = ?", (document.source_id,)).fetchone()
            state = json.loads(state_row["payload"]) if state_row else {}
            if document.content_sha256 != review.content_sha256:
                raise ValueError("Review hash does not match document")
            if review.reviewed_at < document.checked_at:
                raise ValueError("Review cannot predate verification of its evidence")
            if state.get("latest_document_id") != document.id:
                raise ValueError("Only the latest source revision can be reviewed")
            if document.review_status != ReviewStatus.PENDING:
                raise ValueError("This revision already has a final review decision")
            document.review_status = review.decision
            connection.execute("UPDATE evidence_documents SET payload = ? WHERE id = ?", (document.model_dump_json(), document.id))
            rows = connection.execute("SELECT payload FROM evidence_chunks WHERE document_id = ?", (document.id,)).fetchall()
            for row in rows:
                chunk = EvidenceChunk.model_validate_json(row["payload"])
                chunk.review_status = review.decision
                connection.execute("UPDATE evidence_chunks SET payload = ? WHERE id = ?", (chunk.model_dump_json(), chunk.id))
            connection.execute(
                "INSERT INTO evidence_reviews(id, document_id, payload) VALUES (?, ?, ?)",
                (review.id, document.id, review.model_dump_json()),
            )
            if review.decision == ReviewStatus.APPROVED:
                state["active_document_id"] = document.id
            self._state(connection, document.source_id, state)

    def published(self, registry: SourceRegistry, *, include_stale: bool = False) -> list[SourceDocument]:
        documents = []
        for source in registry.sources:
            state = self.state(source.id)
            active = state.get("active_document_id")
            if not active:
                continue
            document = self.document(active)
            last_success = state.get("last_success_at")
            fresh = last_success and now_utc() - datetime.fromisoformat(last_success) <= timedelta(hours=source.refresh_hours)
            # A detected unreviewed change invalidates the old revision for current answers.
            current = active == state.get("latest_document_id") and not state.get("error")
            permitted = source.reuse_allowed if document.capture_method == "http" else source.factual_notes_allowed
            identity_matches = document_matches_source(document, source)
            if identity_matches and permitted and document.review_status == ReviewStatus.APPROVED and (include_stale or (fresh and current)):
                documents.append(document)
        return documents

    def export(self, registry: SourceRegistry, registry_bytes: bytes) -> PublishedEvidence:
        documents = self.published(registry)
        ids = {document.id for document in documents}
        with self.database.session() as connection:
            rows = connection.execute("SELECT payload FROM evidence_reviews ORDER BY id").fetchall()
        return PublishedEvidence(
            version="1.0.0", exported_at=now_utc(),
            registry_sha256=hashlib.sha256(registry_bytes).hexdigest(), documents=documents,
            chunks=[chunk for document in documents for chunk in self.chunks(document.id)],
            reviews=[review for row in rows if (review := EvidenceReview.model_validate_json(row["payload"])).document_id in ids],
            source_checks={document.source_id: self.state(document.source_id)["last_success_at"] for document in documents},
        )

    def reserve_request(self, host: str, interval: float) -> float:
        timestamp = time.time()
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT next_allowed_at, interval_seconds FROM evidence_host_requests WHERE host = ?", (host,)).fetchone()
            interval = max(interval, row["interval_seconds"] if row else 0)
            previous_deadline = row["next_allowed_at"] + max(0, interval - row["interval_seconds"]) if row else timestamp
            scheduled = max(timestamp, previous_deadline)
            if scheduled - timestamp > 60:
                raise ValueError("Host rate-limit reservation exceeds refresh budget")
            connection.execute(
                "INSERT INTO evidence_host_requests(host, next_allowed_at, interval_seconds) VALUES (?, ?, ?) "
                "ON CONFLICT(host) DO UPDATE SET next_allowed_at = excluded.next_allowed_at, interval_seconds = excluded.interval_seconds",
                (host, scheduled + interval, interval),
            )
        return scheduled - timestamp

    def create_job(self, source_ids: list[str]) -> RefreshJob:
        job = RefreshJob(id=uuid4().hex, source_ids=source_ids, status="queued", created_at=now_utc())
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT id FROM evidence_jobs WHERE status IN ('queued', 'running')").fetchone():
                raise ValueError("A refresh job is already active")
            connection.execute("INSERT INTO evidence_jobs(id, status, payload) VALUES (?, ?, ?)", (job.id, job.status, job.model_dump_json()))
        return job

    def save_job(self, job: RefreshJob) -> None:
        with self.database.session() as connection:
            connection.execute("UPDATE evidence_jobs SET status = ?, payload = ? WHERE id = ?", (job.status, job.model_dump_json(), job.id))

    def job(self, job_id: str) -> RefreshJob:
        with self.database.session() as connection:
            row = connection.execute("SELECT payload FROM evidence_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        return RefreshJob.model_validate_json(row["payload"])

    def recover_job(self, job_id: str) -> RefreshJob:
        job = self.job(job_id)
        if job.status not in ("queued", "running"):
            raise ValueError("Only an interrupted active job can be recovered")
        job.status = "failed"
        job.finished_at = now_utc()
        job.results.append({"status": "failed", "error": "Operator marked interrupted job failed"})
        self.save_job(job)
        return job
