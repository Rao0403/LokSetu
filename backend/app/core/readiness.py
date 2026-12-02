from __future__ import annotations

import asyncio
import logging
from time import monotonic

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.db.sqlite import utc_now
from app.integrations.department_client import SandboxUnavailable


class WorkerHealth:
    interval = 30

    def __init__(self):
        self.workers = {}

    def snapshot(self):
        now = monotonic()
        return {name: {"state": "stalled" if now - elapsed > self.interval * 3 else state, "last_run_at": timestamp}
                for name, (state, timestamp, elapsed) in self.workers.copy().items()}

    async def run(self, stop, name, job):
        while not stop.is_set():
            self.workers[name] = ("running", utc_now(), monotonic())
            try:
                await asyncio.to_thread(job)
                state = "ok"
            except Exception as exc:
                logging.getLogger(__name__).warning("%s worker failed (%s)", name, type(exc).__name__)
                state = "failed"
            duration = (monotonic() - self.workers[name][2]) * 1000
            logging.getLogger("uvicorn.error.loksetu").info("worker name=%s state=%s duration_ms=%.1f", name, state, duration)
            self.workers[name] = (state, utc_now(), monotonic())
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                pass


def sandbox_health(department):
    if department is None:
        return "disabled"
    try:
        record = department.provider.request("GET", "/health")
        return "ready" if record == {"mode": "simulated", "status": "ok"} else "unavailable"
    except (SandboxUnavailable, HTTPException):
        return "unavailable"


def create_readiness_router(database, query, department, workers):
    router = APIRouter()

    @router.get("/ready")
    def readiness():
        try:
            with database.session() as connection:
                connection.execute("SELECT id FROM accounts LIMIT 1").fetchone()
            status = query.status()
        except Exception as exc:
            logging.getLogger(__name__).warning("Local data readiness failed (%s)", type(exc).__name__)
            return JSONResponse({"state": "unavailable", "storage": "unavailable"}, status_code=503,
                                headers={"Cache-Control": "no-store"})
        sandbox = sandbox_health(department)
        current_workers = workers.snapshot()
        degraded = (sandbox == "unavailable" or (status["configured"] and status["index_status"] == "retrying")
                    or any(item["state"] in {"failed", "stalled"} for item in current_workers.values()))
        return JSONResponse({"state": "degraded" if degraded else "ready", "storage": "ready", "sandbox": sandbox,
                             "hosted_query": "configured" if status["configured"] else "disabled",
                             "hosted_query_check": "configuration_only", "evidence_index": status["index_status"],
                             "workers": current_workers}, headers={"Cache-Control": "no-store"})

    return router
