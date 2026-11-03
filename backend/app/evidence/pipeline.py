from __future__ import annotations

import difflib
import hashlib
import logging
from typing import Any
from uuid import uuid4

from app.evidence.fetch import FetchBlocked, OfficialFetcher
from app.evidence.models import EvidenceChunk, NoteSection, SourceDocument, SourceRegistry, SourceSpec, document_matches_source, now_utc
from app.evidence.parsers import ExtractedSection, ManualReviewRequired, PARSER_VERSION, ParsedDocument, parse_document
from app.evidence.storage import SnapshotStore
from app.evidence.store import EvidenceStore


logger = logging.getLogger(__name__)


def make_document(source: SourceSpec, content: bytes, parsed: ParsedDocument, *, raw_uri: str, media_type: str, final_url: str, **metadata: Any) -> tuple[SourceDocument, list[EvidenceChunk]]:
    digest = hashlib.sha256(content).hexdigest()
    document_id = f"{source.id}.{digest}"
    timestamp = now_utc()
    language = metadata.pop("language", source.language)
    document = SourceDocument(
        id=document_id, source_id=source.id, url=source.url, final_url=final_url,
        publisher=source.publisher, jurisdiction=source.jurisdiction, state=source.state,
        service_ids=source.service_ids, language=language,
        fetched_at=timestamp, checked_at=timestamp, content_sha256=digest,
        extracted_sha256=parsed.sha256, raw_object_uri=raw_uri, media_type=media_type,
        parser_version=PARSER_VERSION, warnings=parsed.warnings, **metadata,
    )
    chunks = [
        EvidenceChunk(
            id=f"{document_id}.{number}", document_id=document_id, source_id=source.id,
            service_ids=source.service_ids, section=section.section, page=section.page,
            ordinal=number, language=language, text=section.text,
            text_sha256=hashlib.sha256(section.text.encode("utf-8")).hexdigest(),
        )
        for number, section in enumerate(parsed.sections)
    ]
    return document, chunks


class EvidencePipeline:
    def __init__(self, store: EvidenceStore, snapshots: SnapshotStore, fetcher: OfficialFetcher):
        self.store, self.snapshots, self.fetcher = store, snapshots, fetcher

    def refresh(self, source: SourceSpec) -> dict[str, Any]:
        state = self.store.state(source.id)
        previous = self.store.document(state["latest_document_id"]) if state.get("latest_document_id") else None
        same_resource = previous is not None and document_matches_source(previous, source) and previous.capture_method == "http"
        conditional_baseline = same_resource and previous.final_url == source.url and bool(previous.etag or previous.last_modified)
        try:
            result = self.fetcher.fetch(
                source, etag=previous.etag if conditional_baseline else None,
                last_modified=previous.last_modified if conditional_baseline else None,
            )
            if result.status_code == 304:
                if not conditional_baseline or result.url != source.url:
                    raise FetchBlocked("Received 304 without a matching conditional HTTP source snapshot")
                self.store.record_check(source.id, last_success_at=now_utc().isoformat(), last_status="unchanged", error=None)
                return {"source_id": source.id, "status": "unchanged", "document_id": previous.id}
            digest = hashlib.sha256(result.content).hexdigest()
            if same_resource and digest == previous.content_sha256:
                self.store.record_check(source.id, last_success_at=now_utc().isoformat(), last_status="unchanged", error=None)
                return {"source_id": source.id, "status": "unchanged", "document_id": previous.id}
            raw_uri = self.snapshots.put(result.content, result.media_type)
            parsed = parse_document(result.content, result.media_type)
            document, chunks = make_document(
                source, result.content, parsed, raw_uri=raw_uri, media_type=result.media_type,
                final_url=result.url, etag=result.etag, last_modified=result.last_modified,
            )
            # A return to an older byte-identical revision still requires a new review.
            if any(item.id == document.id for item in self.store.documents()):
                document.id += ".r" + uuid4().hex
                for chunk in chunks:
                    chunk.document_id = document.id
                    chunk.id = f"{document.id}.{chunk.ordinal}"
            self.store.save_document(document, chunks)
            return {"source_id": source.id, "status": "pending_review", "document_id": document.id, "chunks": len(chunks)}
        except (FetchBlocked, ManualReviewRequired) as exc:
            status = "manual_review" if isinstance(exc, ManualReviewRequired) else "blocked"
            self.store.record_check(source.id, last_status=status, error=str(exc), last_fetch_status=status, last_fetch_error=str(exc))
            return {"source_id": source.id, "status": status, "error": str(exc)}
        except Exception:
            logger.exception("Evidence refresh failed for registered source %s", source.id)
            self.store.record_check(source.id, last_status="failed", error="Source refresh failed; inspect server logs", last_fetch_status="failed")
            return {"source_id": source.id, "status": "failed", "error": "Source refresh failed"}

    def import_note(self, source: SourceSpec, sections: list[dict[str, Any]], *, verified_at, scope: str, language: str = "en") -> SourceDocument:
        if not source.factual_notes_allowed:
            raise ValueError("This source does not permit factual-note imports")
        if verified_at.tzinfo is None or verified_at > now_utc():
            raise ValueError("Verification time must be timezone-aware and not in the future")
        sections = [NoteSection.model_validate(item).model_dump(exclude_none=True) for item in sections]
        parsed = ParsedDocument(
            [ExtractedSection(section=item["section"], text=item["text"], page=item.get("page")) for item in sections],
            ["Manual factual note: hashes identify the research note, not original government response bytes."],
        )
        if not parsed.sections or any(not section.text.strip() for section in parsed.sections):
            raise ValueError("A factual note must contain evidence")
        import json

        content = json.dumps({"verified_at": verified_at.isoformat(), "sections": sections, "scope": scope, "language": language}, ensure_ascii=False, sort_keys=True).encode("utf-8")
        document, chunks = make_document(
            source, content, parsed, raw_uri=self.snapshots.put(content, "text/plain"),
            media_type="text/plain", final_url=source.url, capture_method="manual_note", verification_scope=scope, language=language,
        )
        document.fetched_at = verified_at
        document.checked_at = verified_at
        existing = next((item for item in self.store.documents() if item.id == document.id), None)
        if existing:
            if self.store.state(source.id).get("latest_document_id") == existing.id and document_matches_source(existing, source):
                return existing
            document.id += ".r" + uuid4().hex
            for chunk in chunks:
                chunk.document_id = document.id
                chunk.id = f"{document.id}.{chunk.ordinal}"
        self.store.save_document(document, chunks)
        return document

    def run_job(self, job_id: str, registry: SourceRegistry) -> None:
        job = self.store.job(job_id)
        job.status = "running"
        self.store.save_job(job)
        try:
            sources = {source.id: source for source in registry.sources}
            for source_id in job.source_ids:
                job.results.append(self.refresh(sources[source_id]))
                self.store.save_job(job)
            job.status = "failed" if any(result["status"] == "failed" for result in job.results) else "completed"
        except Exception:
            job.status = "failed"
            job.results.append({"status": "failed", "error": "Refresh job failed"})
        finally:
            job.finished_at = now_utc()
            self.store.save_job(job)

    def diff(self, document_id: str) -> dict[str, Any]:
        document = self.store.document(document_id)
        state = self.store.state(document.source_id)
        active_id = state.get("active_document_id")
        old_chunks = self.store.chunks(active_id) if active_id and active_id != document_id else []
        new_chunks = self.store.chunks(document_id)
        old = [chunk.text for chunk in old_chunks]
        new = [chunk.text for chunk in new_chunks]
        return {
            "document_id": document_id, "previous_document_id": active_id,
            "content_sha256": document.content_sha256,
            "review_required": document.review_status.value == "pending_review",
            "material_change_policy": "Every changed revision requires review, including eligibility, documents, deadlines, and procedures.",
            "diff": "\n".join(difflib.unified_diff(old, new, fromfile="published", tofile="candidate", lineterm="")),
        }
