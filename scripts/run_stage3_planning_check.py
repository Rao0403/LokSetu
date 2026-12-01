from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.cases.api import create_case_router
from app.cases.models import CreateCase, FactProposalRequest, FactUpdate
from app.cases.service import CaseService
from app.cases.store import CaseStore
from app.db.sqlite import LokSetuStore
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import ModelReply, OpenAIGateway, ProviderUnavailable, QuerySettings
from app.orchestrator.case_supervisor import MODEL_OUTPUT_TOKENS, MODEL_TOKEN_BUDGET
from app.retrieval.evidence import EvidenceCorpus, load_scope


CAP = 0.25
RESERVE = ((MODEL_TOKEN_BUDGET - MODEL_OUTPUT_TOKENS) * 0.25 + MODEL_OUTPUT_TOKENS * 0.50) / 1_000_000
MATRIX = [
    ("scholarship", "documents", "verify_academic_year"),
    ("income", "preparation", "complete_preparation"),
    ("scholarship", "preparation", "complete_preparation"),
    ("income", "documents", "review_documents"),
    ("scholarship", "general", "complete_preparation"),
    ("income", "documents", "review_documents"),
    ("scholarship", "documents", "verify_academic_year"),
    ("income", "general", "review_documents"),
    ("income", "preparation", "complete_preparation"),
    ("scholarship", "preparation", "complete_preparation"),
]
SPECIALISTS = {"verify_academic_year": "documents", "review_documents": "documents", "complete_preparation": "preparation"}
SETTINGS = QuerySettings(model="gpt-6-luna", reasoning_effort="low")


def write(directory, name, value):
    path = directory / name
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


class Meter:
    def __init__(self, gateway, directory, ledger, turn, prior_guarded_usd):
        self.gateway, self.directory, self.ledger, self.turn = gateway, directory, ledger, turn
        self.prior_guarded_usd = prior_guarded_usd

    def respond(self, **request):
        if (len(self.ledger) >= len(MATRIX) or any(row["turn"] == self.turn for row in self.ledger)
                or self.prior_guarded_usd + sum(row["guarded_usd"] for row in self.ledger) + RESERVE > CAP
                or request["tools"] or request["max_output_tokens"] != MODEL_OUTPUT_TOKENS):
            raise RuntimeError("Experiment budget or request contract rejected")
        row = {"turn": self.turn, "status": "reserved", "guarded_usd": RESERVE,
               "input_tokens": None, "output_tokens": None}
        self.ledger.append(row)
        write(self.directory, "paid-ledger.json", self.ledger)
        started = perf_counter()
        try:
            reply = self.gateway.respond(**request)
        except Exception as exc:
            row["status"] = "usage_unknown"
            row["error_type"] = type(exc).__name__
            status_code = getattr(exc.__cause__, "status_code", None)
            if isinstance(status_code, int):
                row["provider_status_code"] = status_code
            raise
        else:
            cost = (reply.input_tokens * 0.25 + reply.output_tokens * 0.50) / 1_000_000
            row.update(status="reported" if reply.input_tokens else "usage_unknown", input_tokens=reply.input_tokens,
                       output_tokens=reply.output_tokens, guarded_usd=cost if reply.input_tokens else RESERVE)
            return reply
        finally:
            row["elapsed_ms"] = round((perf_counter() - started) * 1000, 2)
            write(self.directory, "paid-ledger.json", self.ledger)


def new_case(service, kind, district="Satara", *, confirm=True):
    service_id = "mh-mahadbt-scholarship" if kind == "scholarship" else "mh-income-certificate"
    created = service.create(CreateCase(service_id=service_id, goal="Fictional planning check"))
    case, token = created["case"], created["access_token"]
    if not confirm:
        return case, token
    fields = ({"resident_state": "Maharashtra", "category": "SC", "studying_above_class_10": True,
               "parent_guardian_annual_income": 200000, "academic_year": "2026-27"} if kind == "scholarship"
              else {"district": district, "minor_applicant": False, "medical_purpose": False})
    for field, value in fields.items():
        case = service.update_fact(case["id"], token, FactUpdate(expected_revision=case["revision"], field=field,
                                                               value=value, confirmed=True))
    return case, token


def request_plans(service, case, token, focus, factory):
    app = FastAPI()
    app.include_router(create_case_router(service, planner_gateway=factory))
    path, headers = f"/cases/{case['id']}/plan", {"X-Case-Token": token}
    with TestClient(app) as client:
        rows = {}
        for lane, invoke in (("local", lambda: client.get(path, headers=headers)),
                             ("assisted", lambda: client.post(path, headers=headers, json={"focus": focus}))):
            start = perf_counter()
            response = invoke()
            assert response.status_code == 200
            plan = response.json()
            rows[lane] = {"action": plan["step"]["code"], "status": plan["step"]["status"], "mode": plan["mode"],
                          "same_revision": plan["revision"] == case["revision"],
                          "trace": plan["trace"], "evidence_ids": plan["evidence_ids"],
                          "elapsed_ms": round((perf_counter() - start) * 1000, 2)}
    assert service.store.get(case["id"], token)["revision"] == case["revision"]
    return rows


def controls(service, evidence):
    def never():
        raise AssertionError("A mandatory local decision tried to initialize the model")

    def unavailable():
        raise ProviderUnavailable("Fictional provider outage")

    case, token = new_case(service, "scholarship", confirm=False)
    case = service.propose_fact(case["id"], token, FactProposalRequest(expected_revision=case["revision"],
                                       field="resident_state", reply="Maharashtra"))["case"]
    scenarios = [("pending_confirmation", case, token, never, "confirm_suggestion", "skipped")]
    case, token = new_case(service, "income", district="Pune")
    scenarios.append(("unverified_district", case, token, never, "verify_district_documents", "skipped"))
    case, token = new_case(service, "scholarship")
    scenarios.append(("provider_outage", case, token, unavailable, "complete_preparation", "unavailable"))
    for conflict in (False, True):
        case, token = new_case(service, "income")
        observations = [("user_reported", "correction_required")]
        if conflict:
            observations.append(("approved_api", "under_review"))
        def update(stored):
            for lane, status in observations:
                stored["tracking"].append({"origin": lane, "status": status, "observed_at": "2026-11-30T12:00:00+00:00"})
        case = service.store.mutate(case["id"], token, case["revision"], "fixture_observation", update)
        code = "tracking_disagreement" if conflict else "review_correction"
        scenarios.append((code, case, token, never, code, "skipped"))
    rows = []
    for name, case, token, factory, expected, outcome in scenarios:
        rows.append(check_control(service, name, case, token, factory, expected, outcome))
    case, token = new_case(service, "scholarship")
    evidence.record_check("mahadbt-year-notice", error="Fictional source revision pending review")
    rows.append(check_control(service, "changed_notice", case, token, never, "review_policy", "skipped"))
    return rows


def check_control(service, name, case, token, factory, expected, outcome):
    plans = request_plans(service, case, token, "documents", factory)
    return {"scenario": name, "expected": expected, "expected_model_outcome": outcome, **plans,
            "passed": plans["assisted"]["action"] == plans["local"]["action"] == expected
            and plans["assisted"]["same_revision"]
            and any(item["phase"] == "model_choice" and item["outcome"] == outcome for item in plans["assisted"]["trace"])}


def run(live, directory, prior_ledgers):
    prior_guarded_usd = 0.0
    for path in prior_ledgers:
        prior_guarded_usd += sum(row["guarded_usd"] for row in json.loads(path.read_bytes()))
    if not math.isfinite(prior_guarded_usd) or prior_guarded_usd < 0 or prior_guarded_usd + len(MATRIX) * RESERVE > CAP:
        raise ValueError("Planned reservations exceed authorized spend")
    registry = load_registry(DEFAULT_REGISTRY)
    bundle = load_publication(DEFAULT_PUBLICATION, registry, DEFAULT_REGISTRY.read_bytes())
    with tempfile.TemporaryDirectory(prefix="loksetu-planning-check-") as temp:
        db = LokSetuStore(Path(temp) / "check.sqlite3")
        evidence = EvidenceStore(db)
        seed_publication(evidence, bundle)
        service = CaseService(CaseStore(db), EvidenceCorpus(evidence, registry, load_scope()))
        ledger, rows = [], []
        sdk = None
        try:
            if live:
                load_dotenv(ROOT / ".env", override=False)
                if not os.getenv("OPENAI_API_KEY"):
                    raise ValueError("OPENAI_API_KEY is unavailable")
                sdk = OpenAI(base_url="https://api.openai.com/v1", max_retries=0)
                gateway = OpenAIGateway(SETTINGS, client=sdk)
                directory.mkdir(parents=True, exist_ok=False)
                write(directory, "run.json", {
                    "commit": subprocess.check_output(["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"],
                                                      cwd=ROOT, text=True).strip(),
                    "started_utc": datetime.now(timezone.utc).isoformat(), "model": SETTINGS.model,
                    "reasoning_effort": SETTINGS.reasoning_effort, "cap_usd": CAP, "reserve_per_attempt_usd": RESERVE,
                    "prior_guarded_usd": prior_guarded_usd,
                    "prior_ledgers_sha256": [hashlib.sha256(path.read_bytes()).hexdigest() for path in prior_ledgers],
                    "max_attempts": len(MATRIX), "max_output_tokens": MODEL_OUTPUT_TOKENS, "deadline_seconds": 10,
                    "publication_sha256": hashlib.sha256(DEFAULT_PUBLICATION.read_bytes()).hexdigest(),
                    "protocol_sha256": hashlib.sha256((ROOT / "experiments/configs/stage3-planning-check.md").read_bytes()).hexdigest(),
                })
            for turn, (kind, focus, expected) in enumerate(MATRIX, 1):
                case, token = new_case(service, kind)
                if live:
                    adapter = Meter(gateway, directory, ledger, turn, prior_guarded_usd)
                else:
                    class Fixture:
                        def respond(self, **kwargs):
                            assert expected in kwargs["schema"]["properties"]["action"]["enum"]
                            return ModelReply(output=[], text=json.dumps({"action": expected}))
                    adapter = Fixture()
                plans = request_plans(service, case, token, focus, lambda: adapter)
                passed = (plans["assisted"]["action"] == expected and plans["assisted"]["mode"] == "model_assisted"
                          and plans["assisted"]["same_revision"]
                          and any(item["phase"] == "specialist" and item["tool"] == SPECIALISTS[expected]
                                  and item["outcome"] == "completed" for item in plans["assisted"]["trace"]))
                rows.append({"turn": turn, "service": kind, "focus": focus, "expected": expected, **plans, "passed": passed})
                if live:
                    write(directory, "turns.json", rows)
            guard_rows = controls(service, evidence)
            if live:
                write(directory, "controls.json", guard_rows)
            else:
                assert all(row["passed"] for row in rows)
                assert all(row["passed"] for row in guard_rows)
        finally:
            if sdk is not None:
                sdk.close()
    print(f"Planning: {sum(row['passed'] for row in rows)}/{len(rows)}. Controls: {sum(row['passed'] for row in guard_rows)}/{len(guard_rows)}.")
    print(f"Paid attempts: {len(ledger)}. Guarded USD: {sum(row['guarded_usd'] for row in ledger):.8f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the fixed Stage 3 planning pilot. Default is offline.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "experiments/results/stage3-planning-check-1")
    parser.add_argument("--prior-ledger", type=Path, action="append", default=[])
    args = parser.parse_args()
    run(args.live, args.output, args.prior_ledger)
