from __future__ import annotations

import math
import time
from collections import Counter
from statistics import mean, median
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Literal

from pydantic import Field
from qdrant_client import QdrantClient, models

from app.core.text import tokenize
from app.evaluation.io import sha256_file
from app.evaluation.journey_models import Digest, StrictModel
from app.llm.gateway import validate_vectors
from app.retrieval.evidence import embedding_text


class VectorFixture(StrictModel):
    version: Literal["1.0"]
    kind: Literal["synthetic", "provider"]
    model: str
    dimensions: int = Field(ge=1, le=3072)
    corpus_sha256: Digest
    dataset_sha256: Digest
    documents: dict[str, list[float]]
    queries: dict[str, list[float]]


def lexical_rank(query, ids, term_counts, document_frequency):
    terms = set(tokenize(query))
    scores = {key: sum((1 + math.log(term_counts[key][term])) * math.log1p(len(term_counts) / document_frequency[term])
                       for term in terms & term_counts[key].keys()) for key in ids}
    return sorted((key for key in ids if scores[key] > 0), key=lambda key: (-scores[key], key))


def fuse(left, right):
    scores = Counter()
    for ranking in (left, right):
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))


class QdrantTrial:
    def __init__(self, hits, vectors, *, client=None):
        self.client = client if client is not None else QdrantClient(":memory:")
        self.remote = client is not None
        self.ids = sorted(hits)
        try:
            self.client.create_collection("trial", vectors_config=models.VectorParams(size=vectors.dimensions, distance=models.Distance.COSINE))
            self.client.upsert("trial", [models.PointStruct(id=index, vector=vectors.documents[key], payload={"services": hits[key].service_ids})
                                         for index, key in enumerate(self.ids)])
        except Exception:
            self.close()
            raise

    def search(self, vector, service_id, limit):
        result = self.client.query_points("trial", query=vector, limit=limit,
                                          search_params=models.SearchParams(exact=True) if self.remote else None,
                                          query_filter=models.Filter(must=[models.FieldCondition(key="services", match=models.MatchValue(value=service_id))]))
        return [self.ids[point.id] for point in sorted(result.points, key=lambda point: (-point.score, self.ids[point.id]))]

    def update_services(self, key, services):
        self.client.set_payload("trial", {"services": services}, points=[self.ids.index(key)], wait=True)

    def close(self):
        self.client.close()


class PgvectorTrial:
    def __init__(self, hits, vectors, dsn):
        import psycopg

        self.connection = psycopg.connect(dsn, connect_timeout=5, options="-c statement_timeout=15000")
        try:
            # Dimensions are bounded by VectorFixture. Values and query arguments are parameters.
            self.connection.execute(f"CREATE TEMP TABLE loksetu_trial (id text, services text[], embedding vector({vectors.dimensions})) ON COMMIT DROP")
            with self.connection.cursor() as cursor:
                cursor.executemany("INSERT INTO pg_temp.loksetu_trial VALUES (%s, %s, %s::vector)",
                                   [(key, hit.service_ids, str(vectors.documents[key])) for key, hit in sorted(hits.items())])
        except Exception:
            self.close()
            raise

    def search(self, vector, service_id, limit):
        rows = self.connection.execute("SELECT id FROM pg_temp.loksetu_trial WHERE %s = ANY(services) "
                                       "ORDER BY embedding <=> %s::vector, id COLLATE \"C\" LIMIT %s",
                                       (service_id, str(vector), limit))
        return [row[0] for row in rows]

    def update_services(self, key, services):
        self.connection.execute("UPDATE pg_temp.loksetu_trial SET services = %s WHERE id = %s", (services, key))

    def close(self):
        self.connection.close()


def vector_inputs(fixture, *, splits, model, dimensions):
    probes = [probe for probe in fixture.dataset.retrieval if probe.split in splits]
    if not probes or not model or not 1 <= dimensions <= 3072:
        raise ValueError("Select probes and valid embedding settings")
    with TemporaryDirectory(prefix="loksetu-vector-inputs-") as temporary:
        corpus = fixture.corpus(Path(temporary) / "evidence.sqlite3")
        hits = corpus.snapshot()
    return {"version": "1.0", "model": model, "dimensions": dimensions, "dataset_sha256": fixture.dataset_sha256,
            "corpus_sha256": corpus.fingerprint(hits, model, dimensions),
            "documents": {key: embedding_text(hit) for key, hit in sorted(hits.items())},
            "queries": {probe.id: probe.query for probe in probes}}


def retrieval_trial(fixture, *, splits, top_k, vector_path=None, pgvector_dsn=None):
    probes = [probe for probe in fixture.dataset.retrieval if probe.split in splits]
    if not probes or top_k < 1:
        raise ValueError("Select probes and a positive top-k")
    with TemporaryDirectory(prefix="loksetu-retrieval-trial-") as temporary:
        corpus = fixture.corpus(Path(temporary) / "evidence.sqlite3")
        hits = corpus.snapshot()
    keys = {(hit.source_id, hit.section, hit.text_sha256): hit.id for hit in hits.values()}
    token_counts = {key: Counter(tokenize(f"{hit.title} {hit.section} {hit.text}")) for key, hit in hits.items()}
    document_frequency = Counter(term for terms in token_counts.values() for term in terms)
    vectors = VectorFixture.model_validate_json(vector_path.read_bytes()) if vector_path else None
    if pgvector_dsn and vectors is None:
        raise ValueError("pgvector requires the same vector file as Qdrant")
    if vectors:
        if (vectors.dataset_sha256 != fixture.dataset_sha256
                or vectors.corpus_sha256 != corpus.fingerprint(hits, vectors.model, vectors.dimensions)
                or set(vectors.documents) != set(hits) or any(probe.id not in vectors.queries for probe in probes)):
            raise ValueError("Vector file does not match the dataset, corpus and selected probes")
        validate_vectors(list(vectors.documents.values()) + list(vectors.queries.values()),
                         len(vectors.documents) + len(vectors.queries), vectors.dimensions)

    stores, build_ms, rows = {}, {}, []
    try:
        if vectors:
            candidates = {"qdrant-embedded-exact": lambda: QdrantTrial(hits, vectors)}
            if pgvector_dsn:
                candidates["pgvector-exact"] = lambda: PgvectorTrial(hits, vectors, pgvector_dsn)
            for name, factory in candidates.items():
                started = time.perf_counter()
                stores[name] = factory()
                build_ms[name] = round((time.perf_counter() - started) * 1000, 3)
        for probe in probes:
            scope = [key for key, hit in hits.items() if probe.service_id in hit.service_ids]
            relevant = {keys[label.key] for label in probe.relevant}
            started = time.perf_counter()
            lexical = lexical_rank(probe.query, scope, token_counts, document_frequency)
            lexical_ms = (time.perf_counter() - started) * 1000
            rows.append(score(probe, "lexical", lexical, relevant, top_k, lexical_ms))
            for name, store in stores.items():
                started = time.perf_counter()
                ranking = store.search(vectors.queries[probe.id], probe.service_id, len(scope))
                dense_ms = (time.perf_counter() - started) * 1000
                rows.append(score(probe, name, ranking, relevant, top_k, dense_ms))
                started = time.perf_counter()
                ranking = fuse(lexical, ranking)
                hybrid_ms = (time.perf_counter() - started) * 1000
                rows.append(score(probe, f"hybrid-{name}", ranking, relevant, top_k, lexical_ms + dense_ms + hybrid_ms))
    finally:
        for store in stores.values():
            store.close()
    return {"version": "1.0", "git_commit": fixture.git_commit, "dataset_sha256": fixture.dataset_sha256, "top_k": top_k,
            "publication_sha256": fixture.dataset.publication_sha256, "configuration": "scoped-exact-passages",
            "vector_kind": vectors.kind if vectors else None, "model": vectors.model if vectors else None,
            "vectors_sha256": sha256_file(vector_path) if vector_path else None, "build_ms": build_ms,
            "summary": summarize(rows), "slices": {
                feature: {value: summarize([row for row in rows if row[feature] == value])
                          for value in sorted({row[feature] for row in rows})}
                for feature in ("split", "language", "service_id")}, "probes": rows}


def score(probe, candidate, ranking, relevant, top_k, elapsed_ms):
    returned = ranking[:top_k]
    count = len(relevant.intersection(returned))
    ranks = [rank for rank, key in enumerate(returned, 1) if key in relevant]
    return {"probe_id": probe.id, "candidate": candidate, "split": probe.split.value, "language": probe.language.value,
            "service_id": probe.service_id, "hits": returned, "relevant_count": len(relevant),
            "recall": count / len(relevant), "precision": count / top_k, "reciprocal_rank": 1 / ranks[0] if ranks else 0,
            "latency_ms": round(elapsed_ms, 3)}


def summarize(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row["candidate"], []).append(row)
    return {name: {"probes": len(items), "recall": mean(item["recall"] for item in items),
                   "precision": mean(item["precision"] for item in items), "mrr": mean(item["reciprocal_rank"] for item in items),
                   "p50_latency_ms": median(item["latency_ms"] for item in items)} for name, items in groups.items()}
