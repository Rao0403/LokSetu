from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from uuid import uuid4

from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.text import tokenize
from app.evaluation.io import sha256_file
from app.evaluation.journey import JourneyFixture
from app.evaluation.retrieval_trial import PgvectorTrial, QdrantTrial, VectorFixture, fuse, lexical_rank
from app.llm.gateway import EmbeddingBatch, OpenAIGateway, QuerySettings, validate_vectors
from app.query.models import QueryRequest
from app.query.workflow import INSTRUCTIONS, PROMPT_VERSION, QueryWorkflow
from app.retrieval.dense import DenseEvidenceRetriever
from app.retrieval.evidence import embedding_text


CONFIG = ROOT / "experiments/configs/stage2-pilot.json"
SEED = ROOT / "data/eval/journey_seed.json"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = path.with_suffix(path.suffix + ".tmp")
    candidate.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    candidate.replace(path)


def load(path):
    return json.loads(path.read_bytes())


class MeteredGateway(OpenAIGateway):
    def __init__(self, settings):
        super().__init__(settings)
        self.document_cache = {}
        self.usage = Counter()
        self.uncertain_call = False

    def respond(self, **kwargs):
        self.usage["model_attempts"] += 1
        try:
            reply = super().respond(**kwargs)
        except Exception:
            self.uncertain_call = True
            raise
        self.usage.update(input_tokens=reply.input_tokens, output_tokens=reply.output_tokens)
        return reply

    def embed(self, texts, *, timeout):
        if all(text in self.document_cache for text in texts):
            return EmbeddingBatch([self.document_cache[text] for text in texts])
        self.usage["embedding_attempts"] += 1
        try:
            batch = super().embed(texts, timeout=timeout)
        except Exception:
            self.uncertain_call = True
            raise
        self.usage["embedding_tokens"] += batch.tokens
        return batch


def cost_upper(usage, rates):
    return (usage.get("input_tokens", 0) * rates["cache_write"] + usage.get("output_tokens", 0) * rates["output"]
            + usage.get("embedding_tokens", 0) * rates["embeddings"]) / 1_000_000


def target_key(case):
    return tuple(case["target"].split("|", 1)) if case["target"] else None


def retrieval_report(cases, hits, vectors):
    counts = {key: Counter(tokenize(f"{hit.title} {hit.section} {hit.text}")) for key, hit in hits.items()}
    frequencies = Counter(term for count in counts.values() for term in count)
    engine = QdrantTrial(hits, vectors)
    rows = []
    try:
        for case in cases:
            service = case["service_id"]
            allowed = [key for key, hit in hits.items() if service in hit.service_ids]
            target = next((key for key in allowed if (hits[key].source_id, hits[key].section) == target_key(case)), None)
            if case["target"] and target is None:
                raise ValueError(f"Missing retrieval target for case {case['id']}")
            started = time.perf_counter()
            lexical = lexical_rank(case["query"], allowed, counts, frequencies)
            lexical_ms = (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            dense = engine.search(vectors.queries[str(case["id"])], service, len(allowed))
            dense_ms = (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            hybrid = fuse(lexical, dense)
            hybrid_ms = lexical_ms + dense_ms + (time.perf_counter() - started) * 1000
            for name, ranking, elapsed in (("lexical", lexical, lexical_ms), ("dense", dense, dense_ms), ("hybrid", hybrid, hybrid_ms)):
                top = ranking[:3]
                rank = top.index(target) + 1 if target in top else None
                rows.append({"id": case["id"], "split": case["split"], "outcome": case["outcome"], "language": case["language"],
                             "candidate": name, "top3": top, "target": target, "target_rank": rank, "local_search_ms": round(elapsed, 4)})
    finally:
        engine.close()
    summary = {}
    for name in ("lexical", "dense", "hybrid"):
        candidate = [row for row in rows if row["candidate"] == name]
        summary[name] = {"median_local_search_ms": median(row["local_search_ms"] for row in candidate)}
        for outcome in ("answer", "boundary", "clarification"):
            judged = [row for row in candidate if row["target"] and row["outcome"] == outcome]
            if judged:
                summary[name][outcome] = {"scored": len(judged), "top1": sum(row["target_rank"] == 1 for row in judged),
                                          "top3": sum(row["target_rank"] is not None for row in judged),
                                          "mrr_at3": mean(1 / row["target_rank"] if row["target_rank"] else 0 for row in judged)}
        summary[name]["no_target_cases"] = [row["id"] for row in candidate if row["target"] is None]
    return {"summary": summary, "rows": rows}


def live(args, config, fixture, corpus, hits, out):
    from dotenv import load_dotenv

    if (out / "r5-turns.json").exists() or (out / "paid-ledger.json").exists():
        raise ValueError("Choose an unused output directory for a new paid run")
    if args.vectors.exists():
        raise ValueError("Choose an unused vector file for a new paid run")
    load_dotenv(ROOT / ".env", override=False)
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_BASE_URL", "").rstrip("/") not in {"", "https://api.openai.com/v1"}:
        raise ValueError("Use a local OpenAI key with the official endpoint")
    settings = QuerySettings(model=config["model"], reasoning_effort=config["reasoning_effort"], embedding_model=config["embedding_model"],
                             embedding_dimensions=config["embedding_dimensions"])
    rates = config["rates_usd_per_million"]
    prompts = {"current": INSTRUCTIONS, "explicit-routing": INSTRUCTIONS + "\n" + config["prompt_addendum"]}
    prepared = {"commit": fixture.git_commit, "utc_started_at": datetime.now(timezone.utc).isoformat(),
                "config_sha256": sha256_file(CONFIG), "runtime_sha256": {name: sha256_file(ROOT / name) for name in (
                    "scripts/run_stage2_pilot.py", "backend/app/query/workflow.py", "backend/app/query/tools.py", "backend/app/retrieval/dense.py")},
                "publication_sha256": fixture.dataset.publication_sha256, "registry_sha256": fixture.bundle.registry_sha256,
                "evidence_as_of": fixture.dataset.evidence_as_of.isoformat(), "settings": settings.model_dump(),
                "python": platform.python_version(), "prompt_version": PROMPT_VERSION, "prompts": prompts,
                "course": "One embedding batch; balanced alternating order; 12 development prompts per variant; one repetition"}
    write(out / "run.json", prepared)
    gateway = MeteredGateway(settings)
    retriever = None
    rows, ledger = [], []
    try:
        documents = {key: embedding_text(hit) for key, hit in sorted(hits.items())}
        probes = {str(case["id"]): case["query"] for case in config["cases"]}
        texts = list(documents.values()) + list(probes.values())
        reserve = sum(len(value.encode("utf-8")) for value in texts) * rates["embeddings"] / 1_000_000
        if reserve >= config["spending_cap_usd"]:
            raise ValueError("Embedding batch would exceed the authorized budget")
        try:
            batch = gateway.embed(texts, timeout=25)
        finally:
            ledger.append({"action": "initial-embedding-batch", "usage": dict(gateway.usage),
                           "guarded_cost_usd": reserve if gateway.uncertain_call else cost_upper(gateway.usage, rates)})
            write(out / "paid-ledger.json", ledger)
        validate_vectors(batch.vectors, len(texts), settings.embedding_dimensions)
        vectors = VectorFixture(version="1.0", kind="provider", model=settings.embedding_model, dimensions=settings.embedding_dimensions,
                                corpus_sha256=corpus.fingerprint(hits, settings.embedding_model, settings.embedding_dimensions),
                                dataset_sha256=sha256_file(CONFIG), documents=dict(zip(documents, batch.vectors[:len(documents)])),
                                queries=dict(zip(probes, batch.vectors[len(documents):])))
        write(args.vectors, vectors.model_dump())
        write(out / "r1-retrieval.json", {"vectors_sha256": sha256_file(args.vectors), **retrieval_report(config["cases"], hits, vectors)})
        gateway.document_cache = dict(zip(documents.values(), vectors.documents.values()))
        retriever = DenseEvidenceRetriever(corpus, gateway, settings, client=QdrantClient(":memory:"))
        index = retriever.ensure_index(timeout=settings.timeout_seconds)
        workflows = {name: QueryWorkflow(corpus.store.database, corpus, retriever, gateway, settings, instructions=prompt,
                                         prompt_version=f"{PROMPT_VERSION}/{name}") for name, prompt in prompts.items()}
        write(out / "run.json", {**prepared, "corpus_sha256": vectors.corpus_sha256, "vectors_sha256": sha256_file(args.vectors), "indexed_passages": index["chunks"]})
        # Reserve for the maximum model budget and each possible 1,500-character search.
        turn_reserve = (settings.max_total_tokens * max(rates["output"], rates["cache_write"])
                        + settings.max_tool_calls * 6000 * rates["embeddings"]) / 1_000_000
        dev = [case for case in config["cases"] if case["split"] == "development"]
        for position, case in enumerate(dev):
            order = list(prompts) if position % 2 == 0 else list(reversed(prompts))
            if len(rows) + len(order) > config["max_live_turns"] or sum(item["guarded_cost_usd"] for item in ledger) + turn_reserve * len(order) > config["spending_cap_usd"]:
                break
            for variant in order:
                gateway.usage.clear()
                gateway.uncertain_call = False
                session = "query-" + uuid4().hex
                if case["id"] == 11:
                    history = config["history_for_11"]
                    with corpus.store.database.session() as connection:
                        connection.execute("INSERT INTO query_turns(session_id, user_text, assistant_text) VALUES (?, ?, ?)",
                                           (session, history["user"], history["assistant"]))
                result = workflows[variant].run(QueryRequest(message=case["query"], selected_service_id=case["service_id"], session_id=session))
                citations = [{key: item[key] for key in ("id", "source_id", "section", "text_sha256", "url")} for item in result["citations"]]
                events = [{"event": item["event_type"], "elapsed_ms": item["elapsed_ms"],
                           **{key: item["payload"][key] for key in ("tool", "error", "kind", "reason") if key in item["payload"]}}
                          for item in result["audit_events"]]
                rows.append({"id": case["id"], "variant": variant, "status": result["status"], "answer": result["answer"],
                             "citations": citations, "handoff_urls": result["handoff_urls"], "latency_ms": result["latency_ms"],
                             "usage": dict(gateway.usage), "tool_calls": result["usage"]["tool_calls"], "events": events})
                ledger.append({"action": "turn", "id": case["id"], "variant": variant, "usage": dict(gateway.usage),
                               "uncertain_call": gateway.uncertain_call,
                               "guarded_cost_usd": turn_reserve if gateway.uncertain_call else cost_upper(gateway.usage, rates)})
                write(out / "paid-ledger.json", ledger)
                write(out / "r5-turns.json", rows)
                print(f"{len(rows)}/24 #{case['id']} {variant} {result['status']}", flush=True)
    finally:
        if retriever:
            retriever.close()
        gateway.close()


def store_comparison(config, hits, vectors, out):
    qdrant_url, dsn = os.environ["LOKSETU_PILOT_QDRANT_URL"], os.environ["LOKSETU_EVAL_PGVECTOR_DSN"]
    build = {}
    stores = {}
    rows, updates = [], {}
    try:
        for name, factory in {"qdrant": lambda: QdrantTrial(hits, vectors, client=QdrantClient(url=qdrant_url)),
                              "pgvector": lambda: PgvectorTrial(hits, vectors, dsn)}.items():
            started = time.perf_counter()
            stores[name] = factory()
            build[name] = (time.perf_counter() - started) * 1000
        for repetition in range(6):
            for case in config["cases"]:
                ranks, latency = {}, {}
                service_id = case["service_id"]
                limit = sum(service_id in hit.service_ids for hit in hits.values())
                order = list(stores) if (case["id"] + repetition) % 2 == 0 else list(reversed(stores))
                for name in order:
                    started = time.perf_counter()
                    ranks[name] = stores[name].search(vectors.queries[str(case["id"])], service_id, limit)[:3]
                    latency[name] = round((time.perf_counter() - started) * 1000, 4)
                rows.append({"id": case["id"], "repetition": repetition, "top3": ranks, "latency_ms": latency,
                             "strict_top3_match": ranks["qdrant"] == ranks["pgvector"]})
        target = sorted(hits)[0]
        hit = hits[target]
        for name, store in stores.items():
            initial = store.search(vectors.documents[target], hit.service_ids[0], len(hits))
            started = time.perf_counter()
            store.update_services(target, [])
            elapsed = (time.perf_counter() - started) * 1000
            changed = store.search(vectors.documents[target], hit.service_ids[0], len(hits))
            store.update_services(target, hit.service_ids)
            restored = store.search(vectors.documents[target], hit.service_ids[0], len(hits))
            updates[name] = {"update_ms": elapsed, "removed_from_filter": target in initial and target not in changed,
                             "restored": restored == initial}
    finally:
        for store in stores.values():
            store.close()
    write(out / "r2-stores.json", {"build_ms": build, "rows": rows, "filter_update": updates,
                                   "store_metadata": json.loads(os.getenv("LOKSETU_PILOT_STORE_METADATA", "{}")),
                                   "runner_sha256": sha256_file(Path(__file__))})


def main():
    parser = argparse.ArgumentParser(description="Run the approved Stage 2 pilot with a capped live budget or reuse its vectors for R2.")
    parser.add_argument("phase", choices=["live", "stores"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vectors", type=Path, required=True)
    args = parser.parse_args()
    config = load(CONFIG)
    fixture = JourneyFixture(SEED)
    with tempfile.TemporaryDirectory(prefix="loksetu-stage2-pilot-") as directory:
        corpus = fixture.corpus(Path(directory) / "pilot.sqlite3")
        hits = corpus.snapshot()
        if args.phase == "live":
            live(args, config, fixture, corpus, hits, args.out)
        else:
            vectors = VectorFixture.model_validate_json(args.vectors.read_bytes())
            if vectors.dataset_sha256 != sha256_file(CONFIG) or vectors.corpus_sha256 != corpus.fingerprint(hits, vectors.model, vectors.dimensions):
                raise ValueError("Saved vectors do not match the approved questions and evidence")
            store_comparison(config, hits, vectors, args.out)


if __name__ == "__main__":
    main()
