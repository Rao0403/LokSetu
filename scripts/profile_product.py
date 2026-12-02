"""Repeat isolated, unpaid product operations against a selected checkout."""
import argparse
import io
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc


def profile(root, rounds):
    sys.path.insert(0, str(root / "backend"))
    with TemporaryDirectory(prefix="loksetu-profile-") as directory:
        os.environ.update(OPENAI_API_KEY="", LOKSETU_SANDBOX_TOKEN="", LOKSETU_DB_PATH=str(Path(directory) / "profile.sqlite3"))
        from fastapi.testclient import TestClient
        from PIL import Image, ImageDraw
        from app.integrations.document_intelligence import analyse
        from app.cases.fact_assistance import local_fact
        from app.main import app, evidence_store, evidence_registry, goal_service, query_runtime
        from app.query.official import resolve_official
        from app.evidence.models import now_utc
        from app.llm.gateway import ModelReply

        for source in evidence_registry.sources:
            evidence_store.record_check(source.id, last_success_at=now_utc().isoformat())
        client = TestClient(app, base_url="http://localhost")
        def request(method, path, data=None):
            response = client.request(method, path, json=data)
            response.raise_for_status()
            return response

        request("POST", "/auth/register", {"username": "profile-fictional", "password": "fictional-password"})
        goal = request("POST", "/goals", {"description": "I need help paying college fees in Maharashtra"}).json()
        opened = next(task for task in goal["tasks"] if task["kind"] == "open_case")
        goal = request("POST", f"/goals/{goal['id']}/tasks/{opened['key']}/confirm", {"confirmed": True, "expected_revision": goal["revision"]}).json()
        case_id = next(task["case_id"] for task in goal["tasks"] if task["kind"] == "open_case" and task["case_id"])
        sample = request("POST", "/documents/samples/enrolment").json()
        pdf = request("GET", f"/documents/{sample['id']}/download").content
        image = Image.new("RGB", (800, 320), "white")
        ImageDraw.Draw(image).text((35, 50), "Income statement\nAnnual income: INR 180,000", fill="black", font_size=30)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")

        def mock_search(*args, **kwargs):
            return ModelReply([], text="")

        def timings(operation, count):
            samples = []
            for _ in range(count):
                start = perf_counter()
                operation()
                samples.append((perf_counter() - start) * 1000)
            return {"n": count, "p50_ms": round(median(samples), 3), "p95_ms": round(sorted(samples)[math.ceil(.95 * count) - 1], 3)}

        operations = {
            "evidence_snapshot": query_runtime.corpus.snapshot,
            "official_adapter_mock": lambda: resolve_official("Where can I apply?", None, mock_search, timeout=1),
            "discovery": lambda: request("POST", "/query/discovery", {"goal": "college fees Maharashtra"}),
            "goal_construction": lambda: request("POST", "/goals", {"description": "I need help paying college fees in Maharashtra"}),
            "active_goal_read": lambda: request("GET", f"/goals/{goal['id']}"),
            "case_read": lambda: request("GET", f"/cases/{case_id}"),
            "packet_pdf": lambda: request("GET", f"/cases/{case_id}/packet.pdf"),
            "pdf_extraction": lambda: analyse("application/pdf", pdf),
            "multilingual_amount": lambda: local_fact("parent_guardian_annual_income", "एक लाख ऐंशी हजार रुपये"),
        }
        results = {name: timings(operation, rounds) for name, operation in operations.items()}
        results["goal_worker_batch"] = timings(goal_service.refresh_active, min(10, rounds))
        results["image_ocr_cold"] = timings(lambda: analyse("image/png", buffer.getvalue()), 1)
        results["image_ocr_warm"] = timings(lambda: analyse("image/png", buffer.getvalue()), min(10, rounds))
        tracemalloc.start()
        query_runtime.corpus.snapshot()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return {"workflows": results, "snapshot_python_peak_bytes": peak, "hosted_calls": 0, "hosted_cost_usd": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--rounds", type=int, default=30)
    options = parser.parse_args()
    if not 1 <= options.rounds <= 100:
        parser.error("rounds must be between 1 and 100")
    print(json.dumps(profile(options.root.resolve(), options.rounds), indent=2))
