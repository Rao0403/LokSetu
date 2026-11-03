from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.evidence.models import PublishedEvidence, ReviewStatus, SourceRegistry
from app.evidence.parsers import ExtractedSection, ParsedDocument
from app.evidence.store import EvidenceStore


DEFAULT_PUBLICATION = Path(__file__).resolve().parents[3] / "data" / "sources" / "published_evidence.json"


def load_publication(path: Path, registry: SourceRegistry, registry_bytes: bytes) -> PublishedEvidence:
    content = path.read_bytes()
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(content).hexdigest() != manifest["sha256"]:
        raise ValueError("Published evidence digest does not match manifest")
    bundle = PublishedEvidence.model_validate_json(content)
    if bundle.registry_sha256 != hashlib.sha256(registry_bytes).hexdigest():
        raise ValueError("Published evidence registry digest mismatch")
    sources = {source.id: source for source in registry.sources}
    documents = {document.id: document for document in bundle.documents}
    if len(documents) != len(bundle.documents):
        raise ValueError("Duplicate published document IDs")
    chunks = {chunk.id: chunk for chunk in bundle.chunks}
    if len(chunks) != len(bundle.chunks):
        raise ValueError("Duplicate published chunk IDs")
    for chunk in bundle.chunks:
        document = documents.get(chunk.document_id)
        if document is None or chunk.source_id != document.source_id or chunk.service_ids != document.service_ids:
            raise ValueError("Published chunk has invalid source/document provenance")
        if chunk.review_status != ReviewStatus.APPROVED or hashlib.sha256(chunk.text.encode("utf-8")).hexdigest() != chunk.text_sha256:
            raise ValueError("Published chunk is unreviewed or has an invalid digest")
    for document in bundle.documents:
        source = sources.get(document.source_id)
        if source is None or document.url != source.url or document.service_ids != source.service_ids:
            raise ValueError("Published source is not registered with matching provenance")
        selected = sorted((chunk for chunk in bundle.chunks if chunk.document_id == document.id), key=lambda item: item.ordinal)
        if not selected or [chunk.ordinal for chunk in selected] != list(range(len(selected))):
            raise ValueError("Published document has missing or unordered chunks")
        parsed = ParsedDocument([ExtractedSection(chunk.section, chunk.text, chunk.page) for chunk in selected], [])
        if parsed.sha256 != document.extracted_sha256:
            raise ValueError("Published extraction digest mismatch")
        if document.review_status != ReviewStatus.APPROVED or not any(
            review.document_id == document.id and review.content_sha256 == document.content_sha256
            and review.decision == ReviewStatus.APPROVED for review in bundle.reviews
        ):
            raise ValueError("Published document requires a matching approval")
    return bundle


def seed_publication(store: EvidenceStore, bundle: PublishedEvidence) -> int:
    count = 0
    for document in bundle.documents:
        if store.state(document.source_id).get("latest_document_id"):
            continue
        candidate = document.model_copy(update={"review_status": ReviewStatus.PENDING})
        chunks = [chunk.model_copy(update={"review_status": ReviewStatus.PENDING}) for chunk in bundle.chunks if chunk.document_id == document.id]
        store.save_document(candidate, chunks)
        review = next(item for item in bundle.reviews if item.document_id == document.id and item.decision == ReviewStatus.APPROVED)
        store.review(review)
        count += 1
    return count
