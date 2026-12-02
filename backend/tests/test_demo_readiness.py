import asyncio
from pathlib import Path
import sys
from unittest.mock import Mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.accounts import Accounts
from app.core.readiness import WorkerHealth, create_readiness_router
from app.db.sqlite import LokSetuStore


def test_readiness_marks_disconnected_sandbox_and_recovers(tmp_path):
    database = LokSetuStore(tmp_path / "demo.sqlite3")
    Accounts(database)
    query = Mock()
    query.status.return_value = {"configured": False, "index_status": "manual"}
    department = Mock()
    department.provider.request.side_effect = [HTTPException(404), {"mode": "simulated", "status": "ok"}]
    app = FastAPI()
    app.include_router(create_readiness_router(database, query, department, WorkerHealth()))
    with TestClient(app) as client:
        assert client.get("/ready").json()["state"] == "degraded"
        recovered = client.get("/ready")
        assert recovered.json()["state"] == "ready"
        assert recovered.json()["hosted_query_check"] == "configuration_only"
        assert recovered.headers["cache-control"] == "no-store"
        query.status.side_effect = RuntimeError("Private operator details")
        unavailable = client.get("/ready")
        assert unavailable.status_code == 503 and "Private operator details" not in unavailable.text


def test_worker_records_failure_and_recovery_without_internal_details():
    async def run():
        health = WorkerHealth()
        health.interval = 0.01
        stop = asyncio.Event()
        attempted = asyncio.Event()
        loop = asyncio.get_running_loop()
        calls = 0

        def job():
            nonlocal calls
            calls += 1
            if calls == 1:
                loop.call_soon_threadsafe(attempted.set)
                raise RuntimeError("internal details")
            loop.call_soon_threadsafe(stop.set)

        worker = asyncio.create_task(health.run(stop, "goals", job))
        await attempted.wait()
        # The failed job returns to the event loop before the next scheduled attempt.
        while health.snapshot()["goals"]["state"] == "running":
            await asyncio.sleep(0)
        assert health.snapshot()["goals"]["state"] == "failed"
        await worker
        assert health.snapshot()["goals"]["state"] == "ok"

    asyncio.run(run())
