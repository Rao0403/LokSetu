"""Run the desktop and mobile smoke check with an isolated local backend."""

import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from secrets import token_urlsafe
from urllib.error import URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
API_URL = "http://127.0.0.1:8000"
UI_URL = "http://127.0.0.1:5173"


def wait_for_server(url, processes, headers=None):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            with urlopen(Request(url, headers=headers or {}), timeout=1):
                return
        except (URLError, TimeoutError):
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("A smoke-test server exited during startup") from None
            time.sleep(0.2)
    raise RuntimeError(f"Smoke-test server did not become ready at {url}")


def main():
    for port in (8000, 5173, 8011):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", port))

    with tempfile.TemporaryDirectory(prefix="loksetu-journey-") as directory:
        temporary = Path(directory)
        env = {**os.environ, "OPENAI_API_KEY": "", "LOKSETU_DB_PATH": str(temporary / "smoke.sqlite3"),
               "VITE_API_BASE_URL": API_URL, "VITE_LOCAL_DEMO": "1", "LOKSETU_BROWSER_URL": UI_URL, "LOKSETU_SMOKE_PYTHON": sys.executable,
               "LOKSETU_SANDBOX_PORT": "8011", "LOKSETU_SANDBOX_TOKEN": token_urlsafe(32),
               "LOKSETU_SANDBOX_DB_PATH": str(temporary / "departments.sqlite3"), "LOKSETU_SMOKE_OFFICER_PASSWORD": token_urlsafe(24)}
        commands = (
            [sys.executable, "-m", "uvicorn", "app.integrations.department_sandbox:local_department_app",
             "--factory", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8011"],
            [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8000"],
            ["node", "frontend/node_modules/vite/bin/vite.js", "frontend", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
        )
        processes = []
        log_path = temporary / "servers.log"
        with log_path.open("w", encoding="utf-8") as log:
            try:
                for command in commands:
                    processes.append(subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=log,
                                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
                wait_for_server(f"{API_URL}/health", processes)
                wait_for_server("http://127.0.0.1:8011/health", processes, {"Authorization": f"Bearer {env['LOKSETU_SANDBOX_TOKEN']}"})
                sys.path.insert(0, str(ROOT / "backend"))
                from app.core.accounts import Accounts, Credentials
                from app.db.sqlite import LokSetuStore

                Accounts(LokSetuStore(env["LOKSETU_DB_PATH"])).register(
                    Credentials(username="fictional-smoke-officer", password=env["LOKSETU_SMOKE_OFFICER_PASSWORD"]), role="admin")
                # Exercise the pinned evidence as current only in this disposable smoke database.
                with closing(sqlite3.connect(env["LOKSETU_DB_PATH"])) as database, database:
                    database.execute("""UPDATE evidence_source_state
                        SET payload = json_set(payload, '$.last_success_at', ?)
                        WHERE json_extract(payload, '$.active_document_id') IS NOT NULL""", (datetime.now(timezone.utc).isoformat(),))
                wait_for_server(UI_URL, processes)
                subprocess.run(["node", "frontend/tests/connected-journey.mjs"], cwd=ROOT, env=env, check=True, timeout=120)
            except (RuntimeError, subprocess.SubprocessError):
                log.flush()
                print(log_path.read_text(encoding="utf-8"), file=sys.stderr)
                raise
            finally:
                for process in processes:
                    process.terminate()
                for process in processes:
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
