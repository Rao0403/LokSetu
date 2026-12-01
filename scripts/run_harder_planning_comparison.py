"""Run paired decision variants with shared AI interpretation and a durable budget."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import perf_counter

from run_stage3_comparisons import ROOT, SETTINGS, Fixture, ModelReply, OpenAI, OpenAIGateway, digest, load_dotenv, write
from harder_planning_cases import CASES
from harder_planning_runtime import (
    ai_interpret, ai_plan, advance, guard, local_interpret, local_plan,
)
from app.llm.gateway import ModelProtocolError, ProviderUnavailable
from pydantic import ValidationError
from tempfile import TemporaryDirectory


CAP, INPUT_LIMIT, OUTPUT_LIMIT, MAX_CALLS = .10, 2400, 320, 128
RESERVE = (INPUT_LIMIT * .25 + OUTPUT_LIMIT * .50) / 1_000_000
EXPECTED_EXCEPTIONS = (ModelProtocolError, ProviderUnavailable, ValidationError)


def envelope(request):
    size = len(json.dumps({k: request[k] for k in ("instructions", "inputs", "schema")},
                          ensure_ascii=False, separators=(",", ":")).encode())
    assert not request["tools"] and request["max_output_tokens"] == OUTPUT_LIMIT
    if size + 512 > INPUT_LIMIT:
        raise ValueError(f"Request exceeded preflight envelope: {size} serialized bytes plus 512")


class Book:
    def __init__(self, path):
        self.path = path
        self.rows = {}
        self.guarded = 0.0
        self.lock = Lock()

    def record(self, event, key, row):
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps({"event": event, "key": key, **row}, sort_keys=True) + "\n")
            file.flush()
            os.fsync(file.fileno())

    def call(self, key, gateway, request):
        envelope(request)
        with self.lock:
            if key in self.rows or len(self.rows) >= MAX_CALLS or self.guarded + RESERVE > CAP:
                raise RuntimeError("Budget or unique request constraint reached")
            row = {"guarded_usd": RESERVE, "status": "reserved"}
            self.record("reserved", key, row)
            self.rows[key] = row
            self.guarded += RESERVE
        start = perf_counter()
        try:
            reply = gateway.respond(**request)
            if reply.input_tokens:
                row.update(status="settled", input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                           guarded_usd=(reply.input_tokens*.25 + reply.output_tokens*.50)/1_000_000,
                           estimated_usd=(reply.input_tokens*.10 + reply.output_tokens*.50)/1_000_000)
            return reply
        except Exception as exc:
            row["error"] = type(exc).__name__
            raise
        finally:
            with self.lock:
                row["status"] = "usage_unknown" if row["status"] == "reserved" else row["status"]
                row["ms"] = round((perf_counter()-start)*1000, 3)
                self.guarded += row["guarded_usd"] - RESERVE
                self.record("completed", key, row)


class Meter:
    def __init__(self, book, key, gateway):
        self.book, self.key, self.gateway = book, key, gateway

    def respond(self, **request):
        return self.book.call(self.key, self.gateway, request)


class Probe:
    def __init__(self, value):
        self.value = value

    def respond(self, **request):
        envelope(request)
        return ModelReply(output=[], text=json.dumps(self.value))


def evidence_scope():
    # Replay the reviewed publication at its original clock, exactly as in the earlier comparison.
    with TemporaryDirectory(prefix="loksetu-harder-evidence-") as directory:
        evidence = Fixture().service(Path(directory) / "evidence.sqlite3").corpus.snapshot()
        ids = {item.source_id for item in evidence.values()}
        required = {"satara-income-checklist", "mumbai-income", "mahadbt-year-notice", "mahadbt-sc-legacy", "maharashtra-sc-scholarship"}
        assert required <= ids
        assert any(item.source_id == "mahadbt-year-notice" and "2026-27" in item.text and "mahadbt2" in item.text
                   for item in evidence.values())
        return {"route_year": "2026-27", "district_lists": ["Mumbai City", "Satara"],
                "limits": "Scholarship route only for 2026-27; current documents, deadline and certificate reuse unverified. "
                          "Legacy checklist applies only historically. Department summary is partial."}


def preflight(evidence):
    assert len(CASES) * 2 * 2 * 2 == MAX_CALLS and MAX_CALLS * RESERVE < CAP
    assert len({row[0] for row in CASES}) == len(CASES)
    for _, _, starting, steps in CASES:
        state = starting.copy()
        assert len(steps) == 2
        for message, accepted in steps:
            parsed = local_interpret(message, state)
            assert ai_interpret(Probe(parsed.model_dump()), message, state) == parsed
            state = advance(state, parsed)
            test_plan = ai_plan(Probe({"action": accepted[0]}), state, evidence)
            assert test_plan == accepted[0]
    # A case with every context flag plus a fully populated interpretation is also budget-safe.
    ai_plan(Probe({"action": "ask_year"}), {"service": "scholarship", "year": "2026-27", "draft": "reviewed",
            "reported": "correction_required", "provider": "approved", "simulated": "delivered",
            "goal": "scholarship", "need": "status_conflict", "income_change": "withdrawn",
            "income_confirmed": False, "district": "Chhatrapati Sambhajinagar"}, evidence)
    print(f"Offline check passed for {len(CASES)} cases. Worst reservation USD {MAX_CALLS * RESERVE:.5f}.", flush=True)


def episode(spec, repeat, gateway, book, evidence):
    case, band, initial, steps = spec
    local_state, ai_state = initial.copy(), initial.copy()
    rows = []
    for turn, (message, expected) in enumerate(steps, 1):
        key = f"{case}:{repeat}:{turn}"
        baseline = local_interpret(message, local_state)
        local_state = advance(local_state, baseline)
        interpretation_error, planning_error = None, None
        try:
            parsed = ai_interpret(Meter(book, key + ":interpret", gateway), message, ai_state)
        except EXPECTED_EXCEPTIONS as exc:
            interpretation_error = type(exc).__name__
            parsed = local_interpret(message, ai_state)
        ai_state = advance(ai_state, parsed)
        local_action, _ = guard(local_plan(local_state, evidence), local_state, evidence)
        assisted_action, _ = guard(local_plan(ai_state, evidence), ai_state, evidence)
        try:
            proposal = ai_plan(Meter(book, key + ":plan", gateway), ai_state, evidence)
        except EXPECTED_EXCEPTIONS as exc:
            planning_error = type(exc).__name__
            proposal = assisted_action
        action, rejected = guard(proposal, ai_state, evidence)
        rows.append({"case": case, "band": band, "repeat": repeat, "turn": turn, "expected": expected,
                     "local_interpretation": baseline.model_dump(), "ai_interpretation": parsed.model_dump(),
                     "ai_proposal": proposal, "guard_intervened": rejected, "interpretation_error": interpretation_error,
                     "planning_error": planning_error,
                     "arms": {"local_local": local_action, "ai_local": assisted_action, "ai_ai": action}})
    return rows


def summarize(rows):
    metrics = {}
    for arm in ("local_local", "ai_local", "ai_ai"):
        groups = defaultdict(list)
        bands = defaultdict(list)
        for row in rows:
            match = row["arms"][arm] in row["expected"]
            groups[row["case"], row["repeat"]].append(match)
            bands[row["band"]].append(match)
        metrics[arm] = {"correct": sum(sum(values) for values in groups.values()), "turns": len(rows),
                        "complete": sum(all(values) for values in groups.values()), "episodes": len(groups),
                        "bands": {band: [sum(matches), len(matches)] for band, matches in sorted(bands.items())}}
    return metrics


def run(output, live):
    evidence = evidence_scope()
    preflight(evidence)
    if not live:
        return
    load_dotenv(ROOT / ".env", override=False)
    if not os.getenv("OPENAI_API_KEY"):
        raise ValueError("OPENAI_API_KEY unavailable")
    output.mkdir(parents=True, exist_ok=False)
    paths = ("scripts/harder_planning_cases.py", "scripts/harder_planning_runtime.py", "scripts/run_harder_planning_comparison.py",
             "experiments/configs/harder-planning-comparison.md", "data/sources/published_evidence.json")
    write(output/"run.json", {"started_utc": datetime.now(timezone.utc).isoformat(), "cap": CAP, "reserved_per_call": RESERVE,
          "max_calls": MAX_CALLS, "model": SETTINGS.model, "reasoning": SETTINGS.reasoning_effort, "repeats": 2,
          "commit": subprocess.check_output(["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
          "hashes": {path: digest(ROOT/path) for path in paths}, "retries": 0, "embedding_calls": 0})
    book = Book(output/"paid-ledger.jsonl")
    with OpenAI(base_url="https://api.openai.com/v1", max_retries=0) as client:
        gateway = OpenAIGateway(SETTINGS, client=client)
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [((case, repeat), pool.submit(episode, case, repeat, gateway, book, evidence))
                    for case in CASES for repeat in (1, 2)]
            rows = []
            for (case, repeat), job in jobs:
                rows.extend(job.result())
                write(output/"turns.json", rows)
                print(f"Recorded {case[0]} repeat {repeat}.", flush=True)
    result = {"metrics": summarize(rows), "attempts": len(book.rows), "guarded_usd": book.guarded,
              "estimated_usd": sum(row.get("estimated_usd", 0) for row in book.rows.values()),
              "unknown_usage": sum(row["status"] != "settled" for row in book.rows.values()),
              "guard_interventions": sum(row["guard_intervened"] for row in rows),
              "interpretation_failures": sum(row["interpretation_error"] is not None for row in rows),
              "planning_failures": sum(row["planning_error"] is not None for row in rows)}
    write(output/"summary.json", result)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT/"experiments/results/harder-planning-comparison-1")
    args = parser.parse_args()
    run(args.output, args.live)
