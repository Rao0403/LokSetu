"""Complete model-only screening rows rejected before dispatch in the archived round."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from run_stage3_comparisons import (
    CAP, LIMITS, ROOT, SETTINGS, Fixture, Ledger, ModelReply, OpenAI, OpenAIGateway, SCREENING,
    check_envelope, digest, execute_job, load_dotenv, run_screening, write,
)


def completion_jobs(prior):
    rows = json.loads((prior / "r6-results.json").read_bytes())
    events = [json.loads(line) for line in (prior / "paid-ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    reserved = {row["key"]: row for row in events if row["event"] == "reserved"}
    settled = {row["key"]: row for row in events if row["event"] == "settled"}
    assert reserved.keys() == settled.keys(), "Wait for the original run to finish before continuing"
    declared = json.loads((prior / "summary.json").read_bytes())
    latest = json.loads((prior / "run.json").read_bytes())
    for name, sha256 in latest["artifacts"].items():
        assert digest(ROOT / name) == sha256, name
    scenarios = {spec[0]: spec for spec in SCREENING}
    jobs = []
    for row in rows:
        lane, case, turn, repeat = (row[key] for key in ("lane", "case", "turn", "repeat"))
        key = f"R6:{lane}:{case}:{turn}:{repeat}:call-1"
        if lane == "model_only" and row.get("error") == "ProviderUnavailable" and key not in reserved:
            jobs.append((lane, case, turn, repeat, scenarios[case]))
    assert len(jobs) + declared["attempts"]["R6"] == LIMITS["R6"][0]
    return jobs, declared


class EnvelopeProbe:
    def respond(self, **request):
        check_envelope("R6", request)
        return ModelReply(output=[], text='{"comparison":"needs_information","applicability":"needs_information","final_eligibility_established":false}')


def run(prior, output, live):
    jobs, declared = completion_jobs(prior)
    count, _, max_output = LIMITS["R6"]
    LIMITS["R6"] = count, 4000, max_output
    reserve = (4000 * .25 + max_output * .50) / 1_000_000
    assert declared["guarded_usd"] + len(jobs) * reserve < CAP
    fixture = Fixture()
    with tempfile.TemporaryDirectory(prefix="loksetu-r6-complete-") as directory:
        temp = Path(directory)
        evidence = fixture.service(temp / "r6.sqlite3").corpus.snapshot()
        for spec in SCREENING:
            run_screening(spec, "model_only", EnvelopeProbe(), evidence, fixture.policy)
        print(f"Verified {len(jobs)} undelivered R6 rows, unchanged prompts, and the cumulative budget.", flush=True)
        if not live:
            return
        load_dotenv(ROOT / ".env", override=False)
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError("OPENAI_API_KEY unavailable")
        output.mkdir(parents=True, exist_ok=False)
        ledger = Ledger(output / "paid-ledger.jsonl")
        ledger.guarded_total = declared["guarded_usd"]
        ledger.attempts.update(declared["attempts"])
        write(output / "run.json", {"started_utc": datetime.now(timezone.utc).isoformat(),
              "prior_manifest_sha256": digest(prior / "run.json"), "prior_ledger_sha256": digest(prior / "paid-ledger.jsonl"),
              "prior_guarded_usd": declared["guarded_usd"], "cap_usd": CAP, "reserve_per_attempt_usd": reserve,
              "limits": LIMITS["R6"], "model": SETTINGS.model, "reasoning": SETTINGS.reasoning_effort,
              "scheduled": len(jobs), "change": "R6 admission envelope increased from 3000 to 4000; prompts unchanged"})
        with OpenAI(base_url="https://api.openai.com/v1", max_retries=0) as client:
            gateway = OpenAIGateway(SETTINGS, client=client)
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(execute_job, "R6", job, fixture, temp, gateway, ledger, evidence, None) for job in jobs]
                results = [future.result() for future in futures]
        write(output / "r6-results.json", results)
        write(output / "summary.json", {"evaluations": len(results), "attempts": len(ledger.rows),
              "estimated_usd_known_usage": sum(row.get("estimated_usd", 0) for row in ledger.rows.values()),
              "guarded_usd": sum(row["guarded_usd"] for row in ledger.rows.values()),
              "cumulative_guarded_usd": ledger.guarded_total})
    print(f"Completed {len(results)} R6 rows. Guarded cumulative USD {ledger.guarded_total:.6f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    base = ROOT / "experiments/results/stage3-comparisons-1"
    parser.add_argument("--prior", type=Path, default=base)
    parser.add_argument("--output", type=Path, default=base / "r6-completion")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run(args.prior, args.output, args.live)
