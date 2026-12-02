from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from app.db.sqlite import LokSetuStore
from app.evidence.models import (
    EvidenceChunk, EvidenceReview, EvidenceReviewTask, PublishedEvidence, RefreshAttempt, RefreshJob, ReviewStatus,
    SourceDocument, SourceRegistry, document_matches_source, now_utc,
)


@dataclass(frozen=True)
class RefreshLease:
    job_id: str
    token: str


class RefreshLeaseLost(RuntimeError):
    pass


LEASE_DURATION = timedelta(minutes=10)
MAX_SOURCE_ATTEMPTS = 3


class EvidenceStore:
    def __init__(self, database: LokSetuStore, *, clock=now_utc):
        self.database = database
        self.clock = clock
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
                CREATE TABLE IF NOT EXISTS evidence_job_leases (
                    job_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_review_tasks (
                    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_tasks_source ON evidence_review_tasks(source_id, status);
                CREATE TABLE IF NOT EXISTS evidence_host_requests (
                    host TEXT PRIMARY KEY, next_allowed_at REAL NOT NULL, interval_seconds REAL NOT NULL
                );
                -- Bumped by triggers on every evidence write so readers can cache published snapshots.
                CREATE TABLE IF NOT EXISTS evidence_data_version (
                    id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO evidence_data_version VALUES (1, 0);
                CREATE TRIGGER IF NOT EXISTS evidence_documents_version_i AFTER INSERT ON evidence_documents
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_documents_version_u AFTER UPDATE ON evidence_documents
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_documents_version_d AFTER DELETE ON evidence_documents
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_chunks_version_i AFTER INSERT ON evidence_chunks
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_chunks_version_u AFTER UPDATE ON evidence_chunks
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_chunks_version_d AFTER DELETE ON evidence_chunks
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_source_state_version_i AFTER INSERT ON evidence_source_state
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_source_state_version_u AFTER UPDATE ON evidence_source_state
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
                CREATE TRIGGER IF NOT EXISTS evidence_source_state_version_d AFTER DELETE ON evidence_source_state
                BEGIN UPDATE evidence_data_version SET version = version + 1 WHERE id = 1; END;
            """)

    @staticmethod
    def data_version(connection) -> int:
        row = connection.execute("SELECT version FROM evidence_data_version WHERE id = 1").fetchone()
        return row[0] if row else -1

    def state(self, source_id: str) -> dict[str, Any]:
        with self.database.session() as connection:
            return self._source_state(connection, source_id)

    @staticmethod
    def _source_state(connection, source_id):
        row = connection.execute("SELECT payload FROM evidence_source_state WHERE source_id = ?", (source_id,)).fetchone()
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

    def record_check(self, source_id: str, *, checked_at: datetime | None = None,
                     lease: RefreshLease | None = None, **values: Any) -> None:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            state = self._source_state(connection, source_id)
            state.update(values, last_checked_at=(checked_at or self.clock()).isoformat())
            self._state(connection, source_id, state)

    @staticmethod
    def _state(connection, source_id: str, state: dict[str, Any]) -> None:
        connection.execute(
            "INSERT INTO evidence_source_state(source_id, payload) VALUES (?, ?) "
            "ON CONFLICT(source_id) DO UPDATE SET payload = excluded.payload",
            (source_id, json.dumps(state)),
        )

    def save_document(self, document: SourceDocument, chunks: list[EvidenceChunk], *, lease: RefreshLease | None = None) -> None:
        if any(chunk.document_id != document.id or chunk.source_id != document.source_id for chunk in chunks):
            raise ValueError("Chunk provenance must match its document")
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            state = self._source_state(connection, document.source_id)
            state.update(latest_document_id=document.id, last_checked_at=document.checked_at.isoformat(),
                         last_success_at=document.checked_at.isoformat(),
                         last_status="fetched" if document.capture_method == "http" else "manual_note", error=None)
            self._insert_document(connection, document, chunks)
            self._state(connection, document.source_id, state)
            for task in self._tasks(connection, document.source_id, kind="document_review"):
                self._close_task(connection, task, "superseded", "new_revision")
            self._queue_task(connection, document.source_id, "document_review", document_id=document.id)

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
            self._resolve_review_tasks(connection, document, review.decision)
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
            self._resolve_review_tasks(connection, document, review.decision)

    def _resolve_review_tasks(self, connection, document, decision):
        for task in self._tasks(connection, document.source_id):
            if task.kind == "document_review" and task.document_id == document.id:
                self._close_task(connection, task, "completed", decision.value)
            elif (task.kind == "source_recheck" and decision == ReviewStatus.APPROVED
                  and (task.checked_after is None or document.checked_at > task.checked_after)):
                self._close_task(connection, task, "completed", decision.value, document_id=document.id)

    @staticmethod
    def _tasks(connection, source_id, *, kind=None):
        rows = connection.execute(
            """SELECT payload FROM evidence_review_tasks WHERE source_id = ? AND status = 'open'
               AND (? IS NULL OR kind = ?) ORDER BY rowid""", (source_id, kind, kind),
        )
        return [EvidenceReviewTask.model_validate_json(row["payload"]) for row in rows]

    def _close_task(self, connection, task, status, decision, *, document_id=None):
        task.status, task.decision, task.finished_at = status, decision, self.clock()
        if document_id:
            task.document_id = document_id
        connection.execute("UPDATE evidence_review_tasks SET status = ?, payload = ? WHERE id = ?",
                           (task.status, task.model_dump_json(), task.id))

    def _queue_task(self, connection, source_id, kind, *, document_id=None, checked_after=None):
        existing = self._tasks(connection, source_id, kind=kind)
        if existing:
            return existing[0]
        task = EvidenceReviewTask(id=uuid4().hex, source_id=source_id, kind=kind, document_id=document_id,
                                  created_at=self.clock(), checked_after=checked_after)
        connection.execute("INSERT INTO evidence_review_tasks VALUES (?, ?, ?, ?, ?)",
                           (task.id, task.source_id, task.kind, task.status, task.model_dump_json()))
        return task

    def queue_review_task(self, source_id, kind, *, lease: RefreshLease | None = None, due_before: datetime | None = None):
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            success = self._source_state(connection, source_id).get("last_success_at")
            checked = datetime.fromisoformat(success) if success else None
            if due_before and checked and checked > due_before:
                return None
            return self._queue_task(connection, source_id, kind, checked_after=checked)

    def ensure_document_task(self, document: SourceDocument) -> EvidenceReviewTask | None:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            state = self._source_state(connection, document.source_id)
            row = connection.execute("SELECT payload FROM evidence_documents WHERE id = ?", (document.id,)).fetchone()
            if (state.get("latest_document_id") == document.id and row
                    and SourceDocument.model_validate_json(row["payload"]).review_status == ReviewStatus.PENDING):
                return self._queue_task(connection, document.source_id, "document_review", document_id=document.id)
        return None

    def close_access_task(self, source_id):
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            for task in self._tasks(connection, source_id, kind="access_review"):
                self._close_task(connection, task, "completed", "registry_access_reviewed")

    def review_tasks(self, *, status: str = "open", limit: int = 100) -> list[EvidenceReviewTask]:
        with self.database.session() as connection:
            rows = connection.execute(
                "SELECT payload FROM evidence_review_tasks WHERE status = ? ORDER BY rowid DESC LIMIT ?", (status, limit),
            ).fetchall()
        return [EvidenceReviewTask.model_validate_json(row["payload"]) for row in rows]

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

    def export(self, registry: SourceRegistry, registry_bytes: bytes, *, include_stale: bool = False) -> PublishedEvidence:
        documents = self.published(registry, include_stale=include_stale)
        states = {document.source_id: self.state(document.source_id) for document in documents}
        documents = [document for document in documents if states[document.source_id].get("latest_document_id") == document.id
                     and not states[document.source_id].get("error") and states[document.source_id].get("last_success_at")]
        ids = {document.id for document in documents}
        with self.database.session() as connection:
            rows = connection.execute("SELECT payload FROM evidence_reviews ORDER BY id").fetchall()
        return PublishedEvidence(
            version="1.0.0", exported_at=now_utc(),
            registry_sha256=hashlib.sha256(registry_bytes).hexdigest(), documents=documents,
            chunks=[chunk for document in documents for chunk in self.chunks(document.id)],
            reviews=[review for row in rows if (review := EvidenceReview.model_validate_json(row["payload"])).document_id in ids],
            source_checks={document.source_id: states[document.source_id]["last_success_at"] for document in documents},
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
        job = RefreshJob(id=uuid4().hex, source_ids=list(dict.fromkeys(source_ids)), status="queued", created_at=self.clock())
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT id FROM evidence_jobs WHERE status IN ('queued', 'running')").fetchone():
                raise ValueError("A refresh job is already active")
            connection.execute("INSERT INTO evidence_jobs(id, status, payload) VALUES (?, ?, ?)", (job.id, job.status, job.model_dump_json()))
        return job

    @staticmethod
    def _save_job(connection, job: RefreshJob):
        connection.execute("UPDATE evidence_jobs SET status = ?, payload = ? WHERE id = ?", (job.status, job.model_dump_json(), job.id))

    def job(self, job_id: str) -> RefreshJob:
        with self.database.session() as connection:
            return self._job(connection, job_id)

    @staticmethod
    def _job(connection, job_id):
        row = connection.execute("SELECT payload FROM evidence_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        return RefreshJob.model_validate_json(row["payload"])

    def active_job_id(self) -> str | None:
        with self.database.session() as connection:
            row = connection.execute("SELECT id FROM evidence_jobs WHERE status IN ('queued', 'running') ORDER BY rowid LIMIT 1").fetchone()
        return row["id"] if row else None

    def _require_lease(self, connection, lease: RefreshLease | None):
        if lease and not connection.execute(
            "SELECT 1 FROM evidence_job_leases WHERE job_id = ? AND token = ? AND expires_at > ?",
            (lease.job_id, lease.token, self.clock().timestamp()),
        ).fetchone():
            raise RefreshLeaseLost("Refresh job lease expired or was superseded")

    def claim_job(self, job_id: str) -> RefreshLease | None:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = self._job(connection, job_id)
            now = self.clock()
            if job.status == "queued":
                if job.run_after and job.run_after > now:
                    return None
            elif job.status == "running":
                existing = connection.execute("SELECT expires_at FROM evidence_job_leases WHERE job_id = ?", (job.id,)).fetchone()
                if existing is None or existing["expires_at"] > now.timestamp():
                    return None
                for attempt in job.attempts:
                    if attempt.finished_at is None:
                        attempt.finished_at = now
                        attempt.result = {"status": "interrupted"}
            else:
                return None
            job.status, job.run_after = "running", None
            self._save_job(connection, job)
            token = uuid4().hex
            connection.execute("""INSERT INTO evidence_job_leases VALUES (?, ?, ?)
                                  ON CONFLICT(job_id) DO UPDATE SET token = excluded.token, expires_at = excluded.expires_at""",
                               (job.id, token, (now + LEASE_DURATION).timestamp()))
            return RefreshLease(job.id, token)

    def start_attempt(self, lease: RefreshLease, source_id: str) -> bool:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            job = self._job(connection, lease.job_id)
            if source_id not in job.source_ids:
                raise ValueError("Source does not belong to this refresh job")
            if any(item.get("source_id") == source_id for item in job.results):
                return False
            previous = [item for item in job.attempts if item.source_id == source_id]
            now = self.clock()
            if previous and previous[-1].retry_at and previous[-1].retry_at > now:
                return False
            if len(previous) >= MAX_SOURCE_ATTEMPTS:
                job.results.append({"source_id": source_id, "status": "failed", "error": "Refresh attempts exhausted after interruption"})
                self._save_job(connection, job)
                return False
            job.attempts.append(RefreshAttempt(source_id=source_id, started_at=now))
            connection.execute("UPDATE evidence_job_leases SET expires_at = ? WHERE job_id = ?",
                               ((now + LEASE_DURATION).timestamp(), job.id))
            self._save_job(connection, job)
            return True

    def finish_attempt(self, lease: RefreshLease, source_id: str, result: dict):
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            job = self._job(connection, lease.job_id)
            attempt = job.attempts[-1]
            if attempt.source_id != source_id or attempt.finished_at is not None:
                raise ValueError("No matching refresh attempt is active")
            count = sum(item.source_id == source_id for item in job.attempts)
            attempt.finished_at, attempt.result = self.clock(), result
            if result.get("retryable") and count < MAX_SOURCE_ATTEMPTS:
                attempt.retry_at = attempt.finished_at + timedelta(seconds=60 * (2 ** (count - 1)))
                if result.get("retry_not_before"):
                    attempt.retry_at = max(attempt.retry_at, datetime.fromisoformat(result["retry_not_before"]))
            else:
                job.results.append(result)
            self._save_job(connection, job)

    def finish_job(self, lease: RefreshLease):
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_lease(connection, lease)
            job = self._job(connection, lease.job_id)
            complete = {item.get("source_id") for item in job.results}
            if complete == set(job.source_ids):
                job.status = "failed" if any(item["status"] in {"failed", "unavailable"} for item in job.results) else "completed"
                job.finished_at = self.clock()
            else:
                future = [item.retry_at for item in job.attempts if item.source_id not in complete and item.retry_at and item.retry_at > self.clock()]
                job.status, job.run_after = "queued", min(future) if future else None
            self._save_job(connection, job)
            connection.execute("DELETE FROM evidence_job_leases WHERE job_id = ?", (job.id,))
            return job

    def recover_job(self, job_id: str) -> RefreshJob:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = self._job(connection, job_id)
            if job.status not in ("queued", "running"):
                raise ValueError("Only an interrupted active job can be recovered")
            job.status, job.finished_at, job.run_after = "failed", self.clock(), None
            for attempt in job.attempts:
                if attempt.finished_at is None:
                    attempt.finished_at, attempt.result = job.finished_at, {"status": "interrupted"}
            job.results.append({"status": "failed", "error": "Operator marked interrupted job failed"})
            self._save_job(connection, job)
            connection.execute("DELETE FROM evidence_job_leases WHERE job_id = ?", (job.id,))
            return job
