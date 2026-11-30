from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.evaluation.journey import JourneyFixture, run_journeys
from app.evaluation.models import EvalSplit
from app.evaluation.retrieval_trial import retrieval_trial, vector_inputs


def main():
    parser = argparse.ArgumentParser(description="Replay offline citizen journeys or score retrieval on a pinned publication.")
    parser.add_argument("--task", choices=["journey", "retrieval", "vector-inputs"], default="journey")
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/eval/journey_seed.json")
    parser.add_argument("--publication", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--scope", type=Path)
    parser.add_argument("--split", choices=[split.value for split in EvalSplit], action="append")
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--vectors", type=Path, help="Precomputed, pinned vectors. This runner does not call an embedding provider.")
    parser.add_argument("--embedding-model", default="text-embedding-3-small")
    parser.add_argument("--dimensions", type=int, default=1536)
    parser.add_argument("--pgvector", action="store_true", help="Compare with an explicit test database configured via LOKSETU_EVAL_PGVECTOR_DSN.")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    splits = set(args.split or ["development"])
    if args.repetitions != 1 and args.task != "journey":
        parser.error("--repetitions applies to journey replay")
    if args.task != "retrieval" and (args.pgvector or args.vectors):
        parser.error("Retrieval candidates require --task retrieval")
    if args.task == "journey":
        report = run_journeys(args.dataset, splits=splits, repetitions=args.repetitions, publication_path=args.publication,
                              registry_path=args.registry, policy_path=args.policy, scope_path=args.scope)
        output = report.model_dump(mode="json")
        summary = {"runtime": report.runtime, "scenarios": len(report.results), "passed": sum(row.passed for row in report.results),
                   "failed": [row.scenario_id for row in report.results if not row.passed]}
        result = 1 if summary["failed"] else 0
    elif args.task == "retrieval":
        dsn = os.getenv("LOKSETU_EVAL_PGVECTOR_DSN") if args.pgvector else None
        if args.pgvector and not dsn:
            parser.error("Set LOKSETU_EVAL_PGVECTOR_DSN to a dedicated test database for --pgvector")
        fixture = JourneyFixture(args.dataset, args.publication, args.registry, args.policy, args.scope)
        output = retrieval_trial(fixture, splits=splits, top_k=args.top_k, vector_path=args.vectors, pgvector_dsn=dsn)
        summary = {key: value for key, value in output.items() if key not in {"probes", "slices"}}
        result = 0
    else:
        if args.out is None:
            parser.error("--task vector-inputs requires --out")
        fixture = JourneyFixture(args.dataset, args.publication, args.registry, args.policy, args.scope)
        output = vector_inputs(fixture, splits=splits, model=args.embedding_model, dimensions=args.dimensions)
        summary = {"documents": len(output["documents"]), "queries": len(output["queries"]), "output": str(args.out)}
        result = 0
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return result


if __name__ == "__main__":
    raise SystemExit(main())
