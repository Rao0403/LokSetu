from __future__ import annotations

import json
import math
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.llm.gateway import EmbeddingGateway, QuerySettings, validate_vectors
from app.retrieval.evidence import EvidenceCorpus, EvidenceHit, RetrievalBatch


class RetrievalUnavailable(RuntimeError):
    pass


class DenseEvidenceRetriever:
    def __init__(self, corpus: EvidenceCorpus, embeddings: EmbeddingGateway, settings: QuerySettings, *, client=None):
        from qdrant_client import QdrantClient

        self.corpus, self.embeddings, self.settings = corpus, embeddings, settings
        self.remote_url = None
        if client is None:
            url = os.getenv("LOKSETU_EVIDENCE_QDRANT_URL")
            if url:
                self.remote_url = url
                client = QdrantClient(url=url, api_key=os.getenv("LOKSETU_QDRANT_API_KEY") or None, timeout=15, check_compatibility=False)
            else:
                path = Path(os.getenv("LOKSETU_EVIDENCE_QDRANT_PATH", str(Path(__file__).resolve().parents[2] / ".data" / "evidence-qdrant")))
                path.parent.mkdir(parents=True, exist_ok=True)
                client = QdrantClient(path=str(path), force_disable_check_same_thread=True)
        self.client = client
        self.lock = threading.RLock()
        self.embedding_tokens = 0
        with corpus.store.database.session() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS query_evidence_indexes (name TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def close(self) -> None:
        self.client.close()

    def _manifest(self):
        with self.corpus.store.database.session() as connection:
            row = connection.execute("SELECT payload FROM query_evidence_indexes WHERE name = ?", (self.settings.collection_prefix,)).fetchone()
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def _remaining(deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RetrievalUnavailable("Retrieval exceeded the request time budget.")
        return remaining

    @contextmanager
    def _locked(self, deadline: float):
        if not self.lock.acquire(timeout=self._remaining(deadline)):
            raise RetrievalUnavailable("Retrieval is busy; the request time budget expired.")
        try:
            self._remaining(deadline)
            yield
        finally:
            self.lock.release()

    def _call(self, method: str, deadline: float, **kwargs):
        remaining = self._remaining(deadline)
        kwargs["timeout"] = max(1, math.ceil(remaining))
        client = self.client
        if self.remote_url:
            from qdrant_client import QdrantClient

            client = QdrantClient(url=self.remote_url, api_key=os.getenv("LOKSETU_QDRANT_API_KEY") or None,
                                  timeout=min(15, remaining), check_compatibility=False)
        try:
            result = getattr(client, method)(**kwargs)
            self._remaining(deadline)
            return result
        finally:
            if client is not self.client:
                client.close()

    def ensure_index(self, *, timeout: float, force: bool = False) -> dict:
        deadline = time.monotonic() + timeout
        with self._locked(deadline):
            return self._ensure_index(deadline, force=force)

    def _ensure_index(self, deadline: float, *, force: bool = False) -> dict:
        from qdrant_client import models

        with self._locked(deadline):
            hits = self.corpus.snapshot()
            if not hits:
                raise RetrievalUnavailable("No current, approved evidence is available for the selected services.")
            fingerprint = self.corpus.fingerprint(hits, self.embeddings.model, self.embeddings.dimensions)
            manifest = self._manifest()
            if not force and manifest and manifest["fingerprint"] == fingerprint:
                return manifest
            ordered = sorted(hits.values(), key=lambda item: item.id)
            vectors = []
            tokens = 0
            for offset in range(0, len(ordered), 32):
                remaining = self._remaining(deadline)
                batch = ordered[offset:offset + 32]
                encoded = self.embeddings.embed([self._embedding_text(hit) for hit in batch], timeout=remaining)
                validate_vectors(encoded.vectors, len(batch), self.embeddings.dimensions)
                vectors.extend(encoded.vectors)
                tokens += encoded.tokens
            collection = f"{self.settings.collection_prefix}_{fingerprint[:16]}_{uuid4().hex[:8]}"
            try:
                self._call("create_collection", deadline, collection_name=collection, vectors_config=models.VectorParams(size=self.embeddings.dimensions, distance=models.Distance.COSINE))
                points = [models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, hit.id)), vector=vector,
                    payload={"chunk_id": hit.id, "text_sha256": hit.text_sha256,
                             "content_sha256": hit.content_sha256, "document_id": hit.document_id,
                             "source_id": hit.source_id, "service_ids": hit.service_ids,
                             "state": hit.state, "language": hit.language},
                ) for hit, vector in zip(ordered, vectors)]
                self._call("upsert", deadline, collection_name=collection, points=points, wait=True)
                if self._call("count", deadline, collection_name=collection, exact=True).count != len(points):
                    raise RetrievalUnavailable("Evidence index build did not persist every chunk.")
                # Promote only after the complete new generation is present. Old generations remain intact.
                manifest = {"collection": collection, "fingerprint": fingerprint,
                            "model": self.embeddings.model, "dimensions": self.embeddings.dimensions,
                            "chunks": len(points), "format": "query-evidence-1"}
                with self.corpus.store.database.session() as connection:
                    connection.execute("INSERT INTO query_evidence_indexes(name, payload) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET payload = excluded.payload", (self.settings.collection_prefix, json.dumps(manifest)))
            except RetrievalUnavailable:
                raise
            except Exception as exc:
                raise RetrievalUnavailable("Qdrant could not build the evidence index.") from exc
            self.embedding_tokens += tokens
            return manifest

    @staticmethod
    def _embedding_text(hit: EvidenceHit) -> str:
        return f"{hit.title[:300]}\n{(hit.state or hit.jurisdiction)[:100]}\n{hit.section[:200]}\n{hit.text}"

    def search(self, query: str, *, service_id: str, limit: int = 4, timeout: float = 30) -> RetrievalBatch:
        from qdrant_client import models

        if service_id not in self.corpus.services:
            raise ValueError("Service is outside the query journey scope")
        if not 1 <= limit <= 6:
            raise ValueError("Evidence limit must be 1-6")
        deadline = time.monotonic() + timeout
        with self._locked(deadline):
            previous_tokens = self.embedding_tokens
            manifest = self._ensure_index(deadline)
            remaining = self._remaining(deadline)
            encoded = self.embeddings.embed([query], timeout=remaining)
            validate_vectors(encoded.vectors, 1, self.embeddings.dimensions)
            self.embedding_tokens += encoded.tokens
            try:
                results = self._call("query_points", deadline,
                    collection_name=manifest["collection"], query=encoded.vectors[0],
                    query_filter=models.Filter(must=[models.FieldCondition(key="service_ids", match=models.MatchValue(value=service_id))]),
                    limit=min(limit * 3, 18), with_payload=True, with_vectors=False,
                ).points
            except Exception as exc:
                raise RetrievalUnavailable("Qdrant evidence search is unavailable.") from exc
            # Never return Qdrant's copied text or approval state as authoritative evidence.
            current = self.corpus.snapshot()
            hits = []
            for result in results:
                payload = result.payload or {}
                hit = current.get(payload.get("chunk_id"))
                if hit and service_id in hit.service_ids and payload.get("text_sha256") == hit.text_sha256 and payload.get("content_sha256") == hit.content_sha256 and payload.get("document_id") == hit.document_id and payload.get("source_id") == hit.source_id:
                    hits.append(hit.model_copy(update={"score": result.score}))
                if len(hits) == limit:
                    break
            return RetrievalBatch(hits, self.embedding_tokens - previous_tokens)
