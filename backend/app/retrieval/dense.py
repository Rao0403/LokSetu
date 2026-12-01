from __future__ import annotations

import math
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.llm.gateway import EmbeddingGateway, QuerySettings, validate_vectors
from app.retrieval.evidence import EvidenceCorpus, RetrievalBatch, embedding_text
from app.retrieval.index_state import IndexState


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
        self.index = IndexState(corpus.store.database, settings.collection_prefix)

    def close(self) -> None:
        self.client.close()

    def _manifest(self):
        return self.index.manifest()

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
        if method != "collection_exists":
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
        return self.build_index(timeout=timeout, force=force, scheduled=False)

    def build_index(self, *, timeout: float, force: bool = False, scheduled: bool = True) -> dict | None:
        hits = self.corpus.snapshot()
        if not hits:
            if scheduled:
                return None
            raise RetrievalUnavailable("No current, approved evidence is available for the selected services.")
        deadline = time.monotonic() + timeout
        fingerprint = self.corpus.fingerprint(hits, self.embeddings.model, self.embeddings.dimensions)
        manifest = self._manifest()
        if not force and manifest and manifest["fingerprint"] == fingerprint:
            with self._locked(deadline):
                try:
                    exists = self._call("collection_exists", deadline, collection_name=manifest["collection"])
                except Exception as exc:
                    raise RetrievalUnavailable("Qdrant could not check the active index.") from exc
                if exists:
                    return manifest
        token = self.index.claim(fingerprint, timeout=self._remaining(deadline), ignore_backoff=force or not scheduled,
                                 previous=manifest)
        if not token:
            if scheduled:
                return None
            raise RetrievalUnavailable("An evidence index build is already running.")
        collection = f"{self.settings.collection_prefix}_{fingerprint[:16]}_{uuid4().hex[:8]}"
        try:
            return self._build(deadline, hits, fingerprint, token, collection)
        except Exception:
            self.index.fail(token)
            try:
                with self._locked(deadline):
                    self._call("delete_collection", deadline, collection_name=collection)
            except Exception:
                pass
            raise

    def _build(self, deadline, hits, fingerprint, token, collection) -> dict:
        from qdrant_client import models

        ordered = sorted(hits.values(), key=lambda item: item.id)
        vectors = []
        tokens = 0
        for offset in range(0, len(ordered), 32):
            remaining = self._remaining(deadline)
            batch = ordered[offset:offset + 32]
            encoded = self.embeddings.embed([embedding_text(hit) for hit in batch], timeout=remaining)
            validate_vectors(encoded.vectors, len(batch), self.embeddings.dimensions)
            vectors.extend(encoded.vectors)
            tokens += encoded.tokens
        points = [models.PointStruct(
            id=str(uuid5(NAMESPACE_URL, hit.id)), vector=vector,
            payload={"chunk_id": hit.id, "text_sha256": hit.text_sha256,
                     "content_sha256": hit.content_sha256, "document_id": hit.document_id,
                     "source_id": hit.source_id, "service_ids": hit.service_ids,
                     "state": hit.state, "language": hit.language},
        ) for hit, vector in zip(ordered, vectors)]
        manifest = {"collection": collection, "fingerprint": fingerprint,
                    "model": self.embeddings.model, "dimensions": self.embeddings.dimensions,
                    "chunks": len(points), "format": "query-evidence-1"}
        with self._locked(deadline):
            try:
                self._call("create_collection", deadline, collection_name=collection, vectors_config=models.VectorParams(size=self.embeddings.dimensions, distance=models.Distance.COSINE))
                self._call("upsert", deadline, collection_name=collection, points=points, wait=True)
                if self._call("count", deadline, collection_name=collection, exact=True).count != len(points):
                    raise RetrievalUnavailable("Evidence index build did not persist every chunk.")
            except RetrievalUnavailable:
                raise
            except Exception as exc:
                raise RetrievalUnavailable("Qdrant could not build the evidence index.") from exc
            self._remaining(deadline)
            if not self.index.promote(token, manifest, is_current=lambda: fingerprint == self.corpus.fingerprint(
                self.corpus.snapshot(), self.embeddings.model, self.embeddings.dimensions
            )):
                raise RetrievalUnavailable("The evidence changed or the build lease expired before promotion.")
            self.embedding_tokens += tokens
            return manifest

    def search(self, query: str, *, service_id: str, limit: int = 4, timeout: float = 30) -> RetrievalBatch:
        from qdrant_client import models

        if service_id not in self.corpus.services:
            raise ValueError("Service is outside the query journey scope")
        if not 1 <= limit <= 6:
            raise ValueError("Evidence limit must be 1-6")
        deadline = time.monotonic() + timeout
        with self._locked(deadline):
            manifest = self._manifest()
            fingerprint = self.corpus.fingerprint(self.corpus.snapshot(), self.embeddings.model, self.embeddings.dimensions)
            if not manifest or manifest["fingerprint"] != fingerprint:
                raise RetrievalUnavailable("The reviewed evidence index is being prepared. Try again shortly.")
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
            if self.corpus.fingerprint(current, self.embeddings.model, self.embeddings.dimensions) != fingerprint:
                return RetrievalBatch([], encoded.tokens)
            hits = []
            for result in results:
                payload = result.payload or {}
                hit = current.get(payload.get("chunk_id"))
                if hit and service_id in hit.service_ids and payload.get("text_sha256") == hit.text_sha256 and payload.get("content_sha256") == hit.content_sha256 and payload.get("document_id") == hit.document_id and payload.get("source_id") == hit.source_id:
                    hits.append(hit.model_copy(update={"score": result.score}))
                if len(hits) == limit:
                    break
            return RetrievalBatch(hits, encoded.tokens)
