from __future__ import annotations

import argparse
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from run_stage2_pilot import CONFIG, ROOT, SEED, MeteredGateway, cost_upper, load, write

from app.evaluation.io import sha256_file
from app.evaluation.journey import JourneyFixture
from app.evaluation.retrieval_trial import VectorFixture
from app.llm.gateway import QuerySettings
from app.query.models import QueryRequest
from app.query.workflow import INSTRUCTIONS, PROMPT_VERSION, QueryWorkflow
from app.retrieval.dense import DenseEvidenceRetriever
from app.retrieval.evidence import embedding_text
from qdrant_client import QdrantClient


PILOT = ROOT / "experiments/results/stage2-pilot-1"


def run_validation(out: Path, vector_path: Path):
    if out.exists():
        raise ValueError("Use an unused directory for an authorized validation run")
    config = load(CONFIG)
    pilot = load(PILOT / "run.json")
    if (pilot["prompts"]["current"] != INSTRUCTIONS or pilot["prompt_version"] != PROMPT_VERSION
            or pilot["config_sha256"] != sha256_file(CONFIG) or pilot["vectors_sha256"] != sha256_file(vector_path)):
        raise ValueError("The chosen prompt, case set, or vectors differ from the archived pilot")
    cases = [case for case in config["cases"] if case["split"] == "validation"]
    if len(cases) != 8 or {case["id"] for case in cases} != {7, 8, 9, 10, 17, 18, 19, 20}:
        raise ValueError("Expected the eight original reserved cases")
    rates = config["rates_usd_per_million"]
    settings = QuerySettings.model_validate(pilot["settings"])
    pilot_cost = sum(item["guarded_cost_usd"] for item in load(PILOT / "paid-ledger.json"))
    reserve = (settings.max_total_tokens * max(rates["output"], rates["cache_write"])
               + settings.max_tool_calls * 6000 * rates["embeddings"]) / 1_000_000
    load_dotenv(ROOT / ".env", override=False)
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_BASE_URL", "").rstrip("/") not in {"", "https://api.openai.com/v1"}:
        raise ValueError("Use a local OpenAI key with the official endpoint")

    fixture = JourneyFixture(SEED)
    vectors = VectorFixture.model_validate_json(vector_path.read_bytes())
    with tempfile.TemporaryDirectory(prefix="loksetu-stage2-validation-") as directory:
        corpus = fixture.corpus(Path(directory) / "validation.sqlite3")
        hits = corpus.snapshot()
        if (set(hits) != set(vectors.documents)
                or corpus.fingerprint(hits, settings.embedding_model, settings.embedding_dimensions) != vectors.corpus_sha256
                or fixture.dataset.publication_sha256 != pilot["publication_sha256"]):
            raise ValueError("The validation corpus differs from the pilot corpus")
        if pilot_cost + reserve > config["spending_cap_usd"]:
            raise ValueError("Insufficient remaining budget for a validation turn")
        write(out / "run.json", {"commit": fixture.git_commit, "utc_started_at": datetime.now(timezone.utc).isoformat(),
                                 "cases": [case["id"] for case in cases], "prompt_version": PROMPT_VERSION,
                                 "prompt": INSTRUCTIONS, "config_sha256": pilot["config_sha256"],
                                 "publication_sha256": pilot["publication_sha256"], "evidence_as_of": pilot["evidence_as_of"],
                                 "vectors_sha256": pilot["vectors_sha256"], "settings": settings.model_dump(),
                                 "runner_sha256": sha256_file(Path(__file__)),
                                 "prior_guarded_spend_usd": pilot_cost, "overall_cap_usd": config["spending_cap_usd"],
                                 "max_turns": len(cases), "turn_reservation_usd": reserve})
        gateway = MeteredGateway(settings)
        gateway.document_cache = {embedding_text(hit): vectors.documents[key] for key, hit in hits.items()}
        retriever = None
        rows, ledger = [], []
        try:
            retriever = DenseEvidenceRetriever(corpus, gateway, settings, client=QdrantClient(":memory:"))
            retriever.ensure_index(timeout=settings.timeout_seconds)
            if gateway.usage:
                raise RuntimeError("Validation index should rebuild locally using the saved document vectors")
            workflow = QueryWorkflow(corpus.store.database, corpus, retriever, gateway, settings,
                                     instructions=pilot["prompts"]["current"], prompt_version=f"{PROMPT_VERSION}/validation")
            for case in cases:
                if pilot_cost + sum(item["guarded_cost_usd"] for item in ledger) + reserve > config["spending_cap_usd"]:
                    break
                gateway.usage.clear()
                gateway.uncertain_call = False
                try:
                    result = workflow.run(QueryRequest(message=case["query"], selected_service_id=case["service_id"]))
                except Exception:
                    gateway.uncertain_call = True
                    raise
                finally:
                    ledger.append({"id": case["id"], "usage": dict(gateway.usage), "uncertain_call": gateway.uncertain_call,
                                   "guarded_cost_usd": reserve if gateway.uncertain_call else cost_upper(gateway.usage, rates)})
                    write(out / "paid-ledger.json", ledger)
                rows.append({"id": case["id"], "status": result["status"], "answer": result["answer"],
                             "citations": [{key: item[key] for key in ("id", "source_id", "section", "text_sha256", "url")}
                                           for item in result["citations"]], "handoff_urls": result["handoff_urls"],
                             "preferred_handoff_url": result["preferred_handoff_url"], "usage": dict(gateway.usage),
                             "latency_ms": result["latency_ms"], "tool_calls": result["usage"]["tool_calls"],
                             "events": [item["event_type"] for item in result["audit_events"]]})
                write(out / "turns.json", rows)
                print(f"{len(rows)}/8 #{case['id']} {result['status']}", flush=True)
                if "dependency_unavailable" in rows[-1]["events"]:
                    break
        finally:
            if retriever:
                retriever.close()
            gateway.close()
    return 0 if len(rows) == len(cases) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the eight approved, reserved questions once against the chosen Stage 2 prompt.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vectors", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(run_validation(args.out, args.vectors))
