from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.db.sqlite import LokSetuStore
from app.orchestrator.workflow import LokSetuWorkflow


def load_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def evaluate_case(workflow: LokSetuWorkflow, case: dict) -> dict:
    start = time.perf_counter()
    response = workflow.run(message=case["query"], profile=case.get("profile", {}), session_id=f"eval-{case['id']}")
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    returned_ids = [service["id"] for service in response.get("services", [])]
    expected_ids = case.get("expected_service_ids", [])
    discovery_hit = any(service_id in returned_ids for service_id in expected_ids)
    top1_match = bool(returned_ids and returned_ids[0] in expected_ids)
    expected_eligibility = case.get("expected_eligibility")
    actual_eligibility = (response.get("eligibility") or {}).get("status")
    eligibility_match = expected_eligibility is None or expected_eligibility == actual_eligibility

    return {
        "id": case["id"],
        "query": case["query"],
        "returned_ids": returned_ids,
        "expected_ids": expected_ids,
        "discovery_hit": discovery_hit,
        "top1_match": top1_match,
        "expected_eligibility": expected_eligibility,
        "actual_eligibility": actual_eligibility,
        "eligibility_match": eligibility_match,
        "citation_count": len(response.get("citations", [])),
        "audit_event_count": len(response.get("audit_events", [])),
        "latency_ms": elapsed_ms,
    }


def summarize(results: list[dict]) -> dict:
    total = len(results) or 1
    return {
        "cases": len(results),
        "service_discovery_hit_rate": round(sum(item["discovery_hit"] for item in results) / total, 4),
        "top1_service_accuracy": round(sum(item["top1_match"] for item in results) / total, 4),
        "eligibility_accuracy": round(sum(item["eligibility_match"] for item in results) / total, 4),
        "citation_presence_rate": round(sum(item["citation_count"] > 0 for item in results) / total, 4),
        "audit_event_coverage": round(sum(item["audit_event_count"] >= 2 for item in results) / total, 4),
        "mean_latency_ms": round(mean(item["latency_ms"] for item in results), 2) if results else 0,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Run LokSetu v1 evaluation over JSONL gold cases.")
    parser.add_argument("--dataset", type=Path, default=ROOT / "data" / "eval" / "gold_queries.jsonl")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    temp_db = Path(tempfile.gettempdir()) / f"loksetu-eval-{int(time.time())}.sqlite3"
    workflow = LokSetuWorkflow(store=LokSetuStore(temp_db))
    cases = load_jsonl(args.dataset)
    results = [evaluate_case(workflow, case) for case in cases]
    summary = summarize(results)
    payload = {"summary": summary, "results": results}

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
