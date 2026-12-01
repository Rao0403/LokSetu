"""Check R3 on genuine choices with shared action labels and a focus-aware local comparator."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_stage3_comparisons import (
    CAP, LIMITS, ROOT, SETTINGS, Fixture, Ledger, OpenAI, OpenAIGateway, Replay,
    build_turns, digest, execute_job, load_dotenv, run_turn, write,
)
from app.orchestrator.case_specialists import specialist_for
from app.orchestrator.case_supervisor import MODEL_ACTION_TITLES


def focus_aware(turn):
    return next((code for code, step in turn["eligible"].items() if specialist_for(step) == turn["focus"]),
                turn["default"])


class DiagnosticLedger(Ledger):
    def start(self, experiment, key, request):
        return super().start(experiment, key + ":label-check", request)


def run(prior, live):
    output = prior / "r3-label-check"
    base = json.loads((prior / "summary.json").read_bytes())
    screening = json.loads((prior / "r6-completion/summary.json").read_bytes())
    source = json.loads((prior / "run.json").read_bytes())
    for path, sha256 in source["artifacts"].items():
        assert digest(ROOT / path) == sha256, path
    fixture = Fixture()
    with tempfile.TemporaryDirectory(prefix="loksetu-r3-label-check-") as directory:
        temp = Path(directory)
        turns = build_turns(fixture, temp)
        local = [{"case": case, "turn": step, "action": focus_aware(data), "expected": data["expected"],
                  "multiple_choices": len(data["eligible"]) > 1,
                  "passed": focus_aware(data) == data["expected"]} for (case, step), data in turns.items()]
        jobs = []
        for (case, step), data in turns.items():
            if len(data["eligible"]) < 2:
                continue
            titled = {code: plan.model_copy(update={"title": MODEL_ACTION_TITLES.get(code, plan.title)})
                      for code, plan in data["eligible"].items()}
            matched = {**data, "eligible": titled}
            for lane in ("single_rag", "tool_loop"):
                assert run_turn(matched, lane, Replay(data["expected"], reads=("case_progress", "reviewed_evidence")))["passed"]
                for repeat in (1, 2):
                    jobs.append((lane, case, step, repeat, matched))
        max_calls = sum(1 if job[0] == "single_rag" else 4 for job in jobs)
        reserved = base["guarded_usd"] + screening["guarded_usd"]
        assert base["attempts"]["R3"] + max_calls <= LIMITS["R3"][0]
        assert reserved + max_calls * .0018 < CAP
        print(f"Verified {len(jobs)} matched-label decisions and {len(local)} focus-aware local decisions.", flush=True)
        if not live:
            return
        load_dotenv(ROOT / ".env", override=False)
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError("OPENAI_API_KEY unavailable")
        output.mkdir(parents=True, exist_ok=False)
        write(output / "run.json", {"prior_ledger_sha256": digest(prior / "paid-ledger.jsonl"),
              "screening_ledger_sha256": digest(prior / "r6-completion/paid-ledger.jsonl"),
              "prior_guarded_usd": reserved, "scheduled": len(jobs), "max_calls": max_calls, "cap_usd": CAP,
              "model": SETTINGS.model, "reasoning": SETTINGS.reasoning_effort,
              "change": "Same R3 baseline prompts and observations, with the same allowed action titles as the supervisor."})
        ledger = DiagnosticLedger(output / "paid-ledger.jsonl")
        ledger.guarded_total = reserved
        ledger.attempts.update(base["attempts"])
        ledger.attempts["R6"] += screening["attempts"]
        with OpenAI(base_url="https://api.openai.com/v1", max_retries=0) as client:
            gateway = OpenAIGateway(SETTINGS, client=client)
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(execute_job, "R3", job, fixture, temp, gateway, ledger, None, None) for job in jobs]
                results = [future.result() for future in futures]
        write(output / "model-decisions.json", results)
        write(output / "focus-aware-local.json", local)
        write(output / "summary.json", {"evaluations": len(results), "attempts": len(ledger.rows),
              "estimated_usd_known_usage": sum(row.get("estimated_usd", 0) for row in ledger.rows.values()),
              "guarded_usd": sum(row["guarded_usd"] for row in ledger.rows.values()),
              "cumulative_guarded_usd": ledger.guarded_total})
    print(f"Completed {len(results)} matched-label decisions. Guarded cumulative USD {ledger.guarded_total:.6f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prior", type=Path, default=ROOT / "experiments/results/stage3-comparisons-1")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run(args.prior, args.live)
