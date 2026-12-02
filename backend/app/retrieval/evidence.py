from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.core.text import normalize_text
from app.evidence.models import EvidenceChunk, ReviewStatus, SourceDocument, SourceRegistry, document_matches_source, now_utc
from app.evidence.store import EvidenceStore


SCOPE_PATH = Path(__file__).resolve().parents[3] / "data" / "sources" / "query_scope.json"


class ServiceDiscovery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    department: str
    phrases: list[str] = Field(min_length=1)
    reason: str
    source_id: str
    section: str
    exclude_phrases: list[str] = Field(default_factory=list)

    def excludes(self, normalized_goal: str) -> bool:
        return any(f" {normalize_text(phrase)} " in normalized_goal for phrase in self.exclude_phrases)


class ServiceScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str
    state: str
    aliases: list[str]
    source_ids: list[str]
    supported_topics: list[str]
    limitations: list[str]
    handoff_urls: list[str]
    discovery: ServiceDiscovery | None = Field(default=None, exclude=True)


class EvidenceHit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    source_chunk_id: str
    document_id: str
    source_id: str
    service_ids: list[str]
    title: str
    url: str
    publisher: str
    section: str
    page: int | None
    text: str
    text_sha256: str
    content_sha256: str
    verified_at: str
    capture_method: str
    verification_scope: str
    language: str
    state: str | None
    jurisdiction: str
    score: float | None = None


class EvidenceRetriever(Protocol):
    def search(self, query: str, *, service_id: str, limit: int, timeout: float) -> "RetrievalBatch": ...


def embedding_text(hit: EvidenceHit) -> str:
    return f"{hit.title[:300]}\n{(hit.state or hit.jurisdiction)[:100]}\n{hit.section[:200]}\n{hit.text}"


@dataclass(frozen=True)
class RetrievalBatch:
    hits: list[EvidenceHit]
    embedding_tokens: int = 0


def load_scope(path: Path = SCOPE_PATH) -> list[ServiceScope]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "1.0":
        raise ValueError("Unsupported query scope version")
    services = [ServiceScope.model_validate(item) for item in payload["services"]]
    if len({service.id for service in services}) != len(services):
        raise ValueError("Duplicate query service IDs")
    return services


class EvidenceCorpus:
    def __init__(self, store: EvidenceStore, registry: SourceRegistry, services: list[ServiceScope], *, registry_loader=None, clock=now_utc):
        self.store, self.registry = store, registry
        self.services = {service.id: service for service in services}
        self.sources = {source.id: source for source in registry.sources}
        self.registry_loader = registry_loader
        self.clock = clock
        # (key, hits, valid_until, registry, computed_at); see snapshot().
        self._snapshot_cache = None
        for service in services:
            if any(source_id not in self.sources or service.id not in self.sources[source_id].service_ids for source_id in service.source_ids):
                raise ValueError("Query scope references an unregistered service/source relationship")
            if service.discovery and service.discovery.source_id not in service.source_ids:
                raise ValueError("Discovery evidence must belong to the service scope")

    def snapshot(self) -> dict[str, EvidenceHit]:
        hits = {}
        allowed = {source_id for service in self.services.values() for source_id in service.source_ids}
        registry = self.registry_loader() if self.registry_loader else self.registry
        sources = {source.id: source for source in registry.sources}
        timestamp = self.clock()
        services_key = tuple((service.id, tuple(service.source_ids)) for service in self.services.values())
        valid_until = datetime.max.replace(tzinfo=timestamp.tzinfo)
        # Read publication state, documents and chunks from one consistent SQLite snapshot.
        with self.store.database.session() as connection:
            connection.execute("BEGIN")
            # Reuse the previous result while evidence rows, registry and scope are unchanged and no
            # included passage has aged out (or a future-dated one become current) since it was built.
            key = (self.store.data_version(connection), id(registry), services_key)
            cached = self._snapshot_cache
            if cached and cached[0] == key and cached[3] is registry and cached[4] <= timestamp < cached[2]:
                return dict(cached[1])
            rows = connection.execute("""
                SELECT d.payload AS document_payload, s.payload AS state_payload, c.payload AS chunk_payload
                FROM evidence_source_state s
                JOIN evidence_documents d ON d.id = json_extract(s.payload, '$.active_document_id')
                JOIN evidence_chunks c ON c.document_id = d.id
                ORDER BY d.id, c.id
            """).fetchall()
            for row in rows:
                document = SourceDocument.model_validate_json(row["document_payload"])
                chunk = EvidenceChunk.model_validate_json(row["chunk_payload"])
                state = json.loads(row["state_payload"])
                source = sources.get(document.source_id)
                if source is None or source.id not in allowed or not document_matches_source(document, source):
                    continue
                verified = datetime.fromisoformat(state["last_success_at"])
                if verified.tzinfo is None:
                    continue
                if timestamp < verified:
                    valid_until = min(valid_until, verified)
                    continue
                if timestamp - verified > timedelta(hours=source.refresh_hours):
                    continue
                valid_until = min(valid_until, verified + timedelta(hours=source.refresh_hours))
                if state.get("error") or state.get("active_document_id") != state.get("latest_document_id"):
                    continue
                if document.review_status != ReviewStatus.APPROVED or not (source.reuse_allowed if document.capture_method == "http" else source.factual_notes_allowed):
                    continue
                if chunk.review_status != ReviewStatus.APPROVED or hashlib.sha256(chunk.text.encode("utf-8")).hexdigest() != chunk.text_sha256:
                    continue
                if chunk.source_id != document.source_id or chunk.document_id != document.id or chunk.service_ids != document.service_ids:
                    continue
                services = [service_id for service_id in chunk.service_ids if service_id in self.services and document.source_id in self.services[service_id].source_ids]
                if not services:
                    continue
                passages = [chunk.text[offset:offset + 600] for offset in range(0, len(chunk.text), 600)]
                for number, passage in enumerate(passages):
                    evidence_id = chunk.id if len(passages) == 1 else f"{chunk.id}.p{number}"
                    hits[evidence_id] = EvidenceHit(
                        id=evidence_id, source_chunk_id=chunk.id, document_id=document.id, source_id=source.id, service_ids=services,
                        title=source.title, url=document.final_url, publisher=document.publisher,
                        section=chunk.section, page=chunk.page, text=passage,
                        text_sha256=hashlib.sha256(passage.encode("utf-8")).hexdigest(), content_sha256=document.content_sha256,
                        verified_at=state["last_success_at"], capture_method=document.capture_method,
                        verification_scope=document.verification_scope, language=chunk.language,
                        state=document.state, jurisdiction=document.jurisdiction,
                    )
        if key[0] >= 0:
            self._snapshot_cache = (key, hits, valid_until, registry, timestamp)
        return dict(hits)

    @staticmethod
    def fingerprint(hits: dict[str, EvidenceHit], model: str, dimensions: int) -> str:
        payload = {"format": "query-evidence-1", "model": model, "dimensions": dimensions,
                   "chunks": [(key, hit.text_sha256, hit.content_sha256, hit.service_ids, hit.title, hit.section, hit.state, hit.language) for key, hit in sorted(hits.items())]}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
