from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from threading import Lock
from time import perf_counter

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
if graph_path := os.getenv("LOKSETU_STAGE3_GRAPH_PATH"):
    sys.path.append(graph_path)

from app.core.tool_executor import ToolRejected
from app.llm.gateway import ModelProtocolError, ModelReply, OpenAIGateway, ProviderUnavailable, QuerySettings
from stage3_comparison_cases import AS_OF, INCOME, MEMORY, ORCHESTRATION, SCREENING
from stage3_comparison_runtime import Fixture, compile_graph, memory_check, run_screening, run_turn, turn_fixture


CAP = 1.60
SETTINGS = QuerySettings(model="gpt-6-luna", reasoning_effort="low")
LIMITS = {"R3": (648, 6000, 600), "R4": (36, 6000, 600), "R6": (96, 3000, 512), "R7": (144, 4500, 512)}
PHASE_ORDER = ("R6", "R7", "R3", "R4")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def check_envelope(experiment, request):
    _, max_input, max_output = LIMITS[experiment]
    size = len(json.dumps({k: request[k] for k in ("inputs", "instructions", "schema")}, ensure_ascii=False).encode())
    output = request["max_output_tokens"]
    if size + 1024 > max_input or output > max_output or request["tools"]:
        raise ProviderUnavailable("Experiment request exceeded the registered envelope")
    return (max_input * .25 + output * .50) / 1_000_000


class Ledger:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.rows = {}
        self.attempts = dict.fromkeys(LIMITS, 0)
        self.guarded_total = 0.0

    def add(self, event, row):
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps({"event": event, **row}, sort_keys=True) + "\n")
            file.flush()
            os.fsync(file.fileno())

    def start(self, experiment, key, request):
        max_attempts = LIMITS[experiment][0]
        reserve = check_envelope(experiment, request)
        with self.lock:
            if key in self.rows or self.attempts[experiment] >= max_attempts or self.guarded_total + reserve > CAP:
                raise RuntimeError("Experiment budget or unique-call constraint reached")
            row = {"key": key, "experiment": experiment, "guarded_usd": reserve, "status": "reserved"}
            self.add("reserved", row)
            self.rows[key] = row
            self.attempts[experiment] += 1
            self.guarded_total += reserve
        return row, reserve

    def settle(self, row, reserve, reply, failure, started):
        with self.lock:
            row["latency_ms"] = round((perf_counter() - started) * 1000, 3)
            if reply is not None and reply.input_tokens:
                row.update(input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, status="reported",
                           guarded_usd=(reply.input_tokens*.25 + reply.output_tokens*.50)/1_000_000,
                           estimated_usd=(reply.input_tokens*.10 + reply.output_tokens*.50)/1_000_000)
            else:
                row.update(status="usage_unknown", error=type(failure).__name__ if failure else "MissingUsage")
                if failure:
                    code = getattr(failure.__cause__, "status_code", None)
                    if isinstance(code, int):
                        row["provider_status_code"] = code
            self.guarded_total += row["guarded_usd"] - reserve
            self.add("settled", row)


class Meter:
    def __init__(self, gateway, ledger, experiment, key):
        self.gateway, self.ledger, self.experiment, self.key = gateway, ledger, experiment, key
        self.calls = 0

    def respond(self, **request):
        self.calls += 1
        row, reserve = self.ledger.start(self.experiment, f"{self.key}:call-{self.calls}", request)
        started = perf_counter()
        reply, failure = None, None
        try:
            reply = self.gateway.respond(**request)
            return reply
        except Exception as exc:
            failure = exc
            raise
        finally:
            self.ledger.settle(row, reserve, reply, failure, started)


class Replay:
    def __init__(self, action, fault=None, reads=()):
        self.action, self.fault = action, fault
        self.reads = iter(reads)

    def respond(self, **request):
        check_envelope("R3", request)
        if self.fault == "provider":
            raise ProviderUnavailable("Fictional dependency failure")
        if self.fault == "invalid":
            return ModelReply(output=[], text='{"action":"external_write"}')
        if self.fault == "refused":
            return ModelReply(output=[], refused=True)
        data = {"action": self.action}
        if "tool" in request["schema"]["properties"]:
            tool = next(self.reads, "finish")
            data = {"tool": tool, "action": self.action if tool == "finish" else None}
        return ModelReply(output=[], text=json.dumps(data))


def build_turns(fixture, temp):
    cache, turns = {}, {}
    for index, (name, service_id, phases) in enumerate(ORCHESTRATION):
        for turn, phase in enumerate(phases, 1):
            focus = ("documents" if service_id != INCOME else "preparation") if (
                phase == "form" and service_id != INCOME or phase == "documents") and (index + turn) % 2 else "general"
            key = (service_id, phase, focus)
            if key not in cache:
                service = fixture.service(temp / f"turn-{len(cache)}.sqlite3")
                cache[key] = turn_fixture(service, service_id, phase, focus)
            turns[name, turn] = cache[key]
    return turns


def offline_checks(fixture, turns, graph, evidence):
    rows = []
    for spec in SCREENING:
        result = run_screening(spec, "rules_only", None, evidence, fixture.policy)
        if not result["passed"]:
            raise AssertionError(f"Rule baseline differs from frozen label in {spec[0]}")
    for (scenario, step), case in turns.items():
        for lane in ("single_rag", "tool_loop"):
            result = run_turn(case, lane, Replay(case["expected"], reads=("case_progress", "reviewed_evidence")), graph)
            if not result["passed"]:
                raise AssertionError(f"Orchestration envelope or fixture mismatch in {lane} {scenario} turn {step}")
        for fault in (None, "provider", "invalid", "refused"):
            trace = []
            for lane in ("supervisor", "langgraph"):
                started = perf_counter()
                result = run_turn(case, lane, Replay(case["expected"], fault), graph)
                trace.append({"lane": lane, "elapsed_ms": round((perf_counter()-started)*1000, 3), **result})
            parity = {key: value for key, value in trace[0].items() if key not in {"lane", "elapsed_ms"}} == {
                key: value for key, value in trace[1].items() if key not in {"lane", "elapsed_ms"}}
            if not parity or (fault is None and not trace[0]["passed"]):
                raise AssertionError(f"Framework replay mismatch in {scenario} turn {step}")
            rows.append({"case": scenario, "turn": step, "fault": fault, "parity": parity, "variants": trace})
    return rows


def jobs_for(experiment, turns):
    if experiment == "R6":
        for spec in SCREENING:
            yield "rules_only", spec[0], 1, 1, spec
            for lane in ("model_only", "hybrid"):
                for repeat in (1, 2):
                    yield lane, spec[0], 1, repeat, spec
    elif experiment == "R7":
        for spec in MEMORY:
            for lane in ("conversation", "structured_case"):
                for repeat in (1, 2):
                    for step in (1, 2, 3):
                        yield lane, spec[0], step, repeat, spec
    else:
        names = [item[0] for item in ORCHESTRATION]
        selected = set(names[i] for i in (0, 1, 6, 9, 10, 14))
        for (case, step), data in turns.items():
            if experiment == "R4" and case not in selected:
                continue
            lanes = ("single_rag", "tool_loop", "fixed", "supervisor") if experiment == "R3" else ("supervisor", "langgraph")
            for lane in lanes:
                for repeat in ((1, 2) if experiment == "R3" else (1,)):
                    yield lane, case, step, repeat, data


def execute_job(experiment, job, fixture, temp, gateway, ledger, evidence, graph):
    lane, case, step, repeat, spec = job
    key = f"{experiment}:{lane}:{case}:{step}:{repeat}"
    model = Meter(gateway, ledger, experiment, key)
    started = perf_counter()
    try:
        if experiment == "R6":
            result = run_screening(spec, lane, model, evidence, fixture.policy)
        elif experiment == "R7":
            service = fixture.service(temp / f"{lane}-{case}-{step}-{repeat}.sqlite3")
            result = memory_check(service, spec, lane, model, step)
        else:
            result = {"expected": spec["expected"], "focus": spec["focus"], **run_turn(spec, lane, model, graph)}
    except (ProviderUnavailable, ModelProtocolError, ValidationError, ToolRejected) as exc:
        result = {"passed": False, "error": type(exc).__name__}
    return {"experiment": experiment, "lane": lane, "case": case, "turn": step, "repeat": repeat,
            "latency_ms": round((perf_counter() - started)*1000, 3), "attempts": model.calls, **result}


def run(output, live, workers):
    if sum(count * (est_input*.25 + est_output*.50)/1_000_000
           for count, est_input, est_output in LIMITS.values()) >= CAP:
        raise RuntimeError("The registered request envelope exceeds the cap")
    fixture = Fixture()
    graph = compile_graph()
    with tempfile.TemporaryDirectory(prefix="loksetu-stage3-eval-") as scratch:
        temp = Path(scratch)
        evidence = fixture.service(temp / "screening.sqlite3").corpus.snapshot()
        turns = build_turns(fixture, temp)
        replay = offline_checks(fixture, turns, graph, evidence)
        print(f"Offline gates passed: {len(SCREENING)} screening labels and {len(replay)} framework replay pairs.", flush=True)
        if not live:
            return
        load_dotenv(ROOT / ".env", override=False)
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError("OPENAI_API_KEY unavailable")
        output.mkdir(parents=True, exist_ok=False)
        write(output / "r4-offline-parity.json", replay)
        paths = ("data/sources/published_evidence.json", "data/sources/evidence_registry.json", "data/sources/journey_policy.json",
                 "data/sources/query_scope.json", "scripts/stage3_comparison_cases.py", "scripts/stage3_comparison_runtime.py",
                 "scripts/run_stage3_comparisons.py", "experiments/configs/stage3-comparisons.md")
        write(output / "run.json", {"started_utc": datetime.now(timezone.utc).isoformat(), "as_of": AS_OF,
              "commit": subprocess.check_output(["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"],
                                               cwd=ROOT, text=True).strip(),
              "artifacts": {path: digest(ROOT / path) for path in paths}, "limits": LIMITS, "cap_usd": CAP,
              "model": SETTINGS.model, "reasoning": SETTINGS.reasoning_effort, "workers": workers,
              "versions": {name: version(name) for name in ("langgraph", "langchain-core", "openai", "pydantic", "httpx")},
              "r8": "participant study deferred by owner", "api_retries": 0, "embedding_calls": 0})
        ledger = Ledger(output / "paid-ledger.jsonl")
        all_results = {}
        with OpenAI(base_url="https://api.openai.com/v1", max_retries=0) as client:
            gateway = OpenAIGateway(SETTINGS, client=client)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for experiment in PHASE_ORDER:
                    scheduled = list(jobs_for(experiment, turns))
                    futures = [pool.submit(execute_job, experiment, job, fixture, temp, gateway, ledger, evidence, graph)
                               for job in scheduled]
                    rows = []
                    progress_path = output / f"{experiment.lower()}-progress.jsonl"
                    with progress_path.open("w", encoding="utf-8", newline="\n") as progress:
                        for future in as_completed(futures):
                            row = future.result()
                            rows.append(row)
                            progress.write(json.dumps(row, sort_keys=True) + "\n")
                            progress.flush()
                    rows.sort(key=lambda row: (row["case"], row["turn"], row["lane"], row["repeat"]))
                    write(output / f"{experiment.lower()}-results.json", rows)
                    progress_path.unlink()
                    all_results[experiment] = len(rows)
                    print(f"{experiment}: {len(rows)} evaluations; {ledger.attempts[experiment]} model attempts.", flush=True)
        write(output / "summary.json", {"evaluations": all_results, "attempts": ledger.attempts,
              "estimated_usd_known_usage": sum(row.get("estimated_usd", 0) for row in ledger.rows.values()),
              "guarded_usd": ledger.guarded_total, "unknown_usage": sum(row["status"] != "reported" for row in ledger.rows.values())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=8)
    parser.add_argument("--output", type=Path, default=ROOT / "experiments/results/stage3-comparisons-1")
    args = parser.parse_args()
    run(args.output, args.live, args.workers)
