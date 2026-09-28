from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.evaluation.io import load_cases
from app.evaluation.models import EvalSplit, ExperimentReport
from app.evaluation.runner import compare_reports, run_experiment, write_report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a reproducible LokSetu evaluation.")
    parser.add_argument("--dataset", type=Path, default=ROOT / "data" / "eval" / "gold_queries.jsonl")
    parser.add_argument("--catalog", type=Path, default=ROOT / "data" / "curated" / "services.json")
    parser.add_argument("--runtime-mode", default="deterministic")
    parser.add_argument(
        "--runtime-revision",
        help="Git commit or tag identifying the runtime behavior under test.",
    )
    parser.add_argument("--run-id", default="local-eval")
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--split", action="append", choices=[item.value for item in EvalSplit])
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--compare-to", type=Path)
    parser.add_argument("--max-regression", type=float, default=0.0)
    parser.add_argument("--fail-on-case-error", action="store_true")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    if args.repetitions < 1:
        raise SystemExit("--repetitions must be at least 1")

    cases = load_cases(args.dataset)
    if args.split:
        selected = set(args.split)
        cases = [case for case in cases if case.split.value in selected]
        if not cases:
            raise SystemExit("No cases matched the selected split(s).")

    report = run_experiment(
        cases=cases,
        dataset_path=args.dataset,
        catalog_path=args.catalog,
        run_id=args.run_id,
        runtime_mode=args.runtime_mode,
        repetitions=args.repetitions,
        repository_root=ROOT,
        config={
            "splits": args.split or "all",
            "runtime_revision": args.runtime_revision or "working-tree",
        },
    )

    summary = {key: value for key, value in report.model_dump(mode="json").items() if key != "results"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.output_dir:
        write_report(report, args.output_dir)

    has_regression = False
    if args.compare_to:
        try:
            baseline = ExperimentReport.model_validate_json(args.compare_to.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise SystemExit(f"Could not load baseline report: {exc}") from exc
        comparisons = compare_reports(report, baseline, max_regression=args.max_regression)
        print(json.dumps({"regression_comparison": comparisons}, indent=2))
        has_regression = any(item["regression"] for item in comparisons)

    if args.fail_on_case_error and any(item.error for item in report.results):
        return 2
    return 1 if has_regression else 0


if __name__ == "__main__":
    raise SystemExit(main())
