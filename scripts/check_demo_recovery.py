"""Verify Stage 7 with disposable databases and real loopback processes."""

from contextlib import closing
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx

from local_demo import DATABASES, ROOT, DemoProfile, create_officer, environment, server_commands, stop, wait_for_server


CITIZEN = {"username": "fictional-recovery-citizen", "password": "fictional-test-passphrase"}
OTHER = {"username": "fictional-other-citizen", "password": "fictional-other-passphrase"}


def reserved_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def payload(response, expected=200):
    assert response.status_code == expected, (response.status_code, response.text)
    return response.json()


class DemoProcesses:
    def __init__(self, log, generation, api_port, sandbox_port):
        self.log, self.generation, self.processes = log, generation, {}
        self.env = environment(generation)
        self.env["LOKSETU_SANDBOX_PORT"] = str(sandbox_port)
        self.commands = {"api": (api_port, server_commands()[8000]), "sandbox": (sandbox_port, server_commands()[8011])}
        self.urls = {name: f"http://127.0.0.1:{port}" for name, (port, _) in self.commands.items()}

    def launch(self, name):
        port, command = self.commands[name]
        process = subprocess.Popen(command[:-1] + [str(port)], cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.processes[name] = process
        headers = {"Authorization": "Bearer " + self.env["LOKSETU_SANDBOX_TOKEN"]} if name == "sandbox" else {}
        wait_for_server(self.urls[name] + "/health", [process], headers)

    def halt(self, name):
        if name in self.processes:
            stop(self.processes.pop(name))

    def close(self):
        self.halt("api")
        self.halt("sandbox")


def wait_until(check):
    deadline = monotonic() + 12
    while monotonic() < deadline:
        if check():
            return
        sleep(0.2)
    raise RuntimeError("The restarted worker did not recover the stored observation.")


def stage_case(client):
    goal = payload(client.post("/goals", json={"description": "I need an income certificate in Maharashtra"}), 201)
    opening = next(task for task in goal["tasks"] if task["kind"] == "open_case")
    goal = payload(client.post(f"/goals/{goal['id']}/tasks/{opening['key']}/confirm",
                               json={"expected_revision": goal["revision"], "confirmed": True}))
    opening = next(task for task in goal["tasks"] if task["kind"] == "open_case")
    case_id = opening["case_id"]
    case_path, sandbox_path = f"/cases/{case_id}", f"/sandbox/cases/{case_id}"
    sample = payload(client.post("/documents/samples/original"))
    document = f"/documents/{sample['id']}"
    confirmed = payload(client.post(document + "/confirm", json={"expected_revision": sample["revision"], "confirmed": True, **sample["suggested"]}))
    grant = payload(client.post(document + "/consents", json={"expected_revision": confirmed["revision"], "case_id": case_id,
                          "purpose": "income_proof", "confirmed": True}))
    revision = payload(client.get(case_path))["revision"]
    intent = payload(client.post(sandbox_path + "/review", json={"expected_revision": revision, "grants": [grant["id"]]}))
    approval = {"expected_revision": revision, "packet_sha256": intent["packet_sha256"], "confirmed": True}
    return goal, case_path, sandbox_path, document, f"{sandbox_path}/commands/{intent['id']}", approval


def run(profile, log):
    api_port, sandbox_port = reserved_port(), reserved_port()
    while api_port == sandbox_port:
        sandbox_port = reserved_port()
    generation = profile.current()
    create_officer(generation)
    demo = DemoProcesses(log, generation, api_port, sandbox_port)
    try:
        demo.launch("sandbox")
        demo.launch("api")
        with httpx.Client(base_url=demo.urls["api"], timeout=8, trust_env=False) as client:
            payload(client.post("/auth/register", json=CITIZEN), 201)
            assert payload(client.get("/ready"))["sandbox"] == "ready"
            goal, case, sandbox, document, command, approval = stage_case(client)
            cookie = dict(client.cookies)
            demo.halt("sandbox")
            health = payload(client.get("/ready"))
            assert health["state"] == "degraded" and health["sandbox"] == "unavailable"
            assert payload(client.post(command, json=approval))["intent"]["state"] == "uncertain"
            payload(client.post(sandbox + "/refresh", json={}), 503)
            assert payload(client.get(case))["id"] == case.rsplit("/", 1)[1]

            demo.launch("sandbox")
            receipt = payload(client.post(command + "/reconcile", json=approval))
            again = payload(client.post(command + "/reconcile", json=approval))
            assert receipt["receipts"] == again["receipts"] and len(receipt["receipts"]) == 1
            application = receipt["latest"]
            demo.halt("api")
            with httpx.Client(base_url=demo.urls["sandbox"], trust_env=False,
                              headers={"Authorization": "Bearer " + demo.env["LOKSETU_SANDBOX_TOKEN"]}) as provider:
                queue = payload(provider.get("/officer"))["applications"]
                assert [item["application_id"] for item in queue] == [application["application_id"]]
                decision = payload(provider.post(f"/officer/{application['application_id']}",
                                                json={"action": "request_correction", "expected_revision": application["revision"]}))
                assert decision["status"] == "correction_requested"
            demo.halt("sandbox")
            demo.launch("sandbox")
            demo.launch("api")
            wait_until(lambda: payload(client.get(sandbox))["latest"]["status"] == "correction_requested")
            persisted_goal = payload(client.get(f"/goals/{goal['id']}"))
            assert any(task["status"] == "correction_required" for task in persisted_goal["tasks"])
            assert len(payload(client.get(sandbox))["receipts"]) == 1
        demo.close()

        with profile.lock():
            backup = profile.backup()
            fresh = profile.reset()
        assert fresh != generation and not (fresh / DATABASES[0]).exists()
        assert (generation / DATABASES[0]).is_file()
        create_officer(fresh)
        demo = DemoProcesses(log, fresh, api_port, sandbox_port)
        demo.launch("sandbox")
        demo.launch("api")
        with httpx.Client(base_url=demo.urls["api"], trust_env=False, timeout=8) as clean:
            payload(clean.post("/auth/login", json=CITIZEN), 401)
        demo.close()
        with profile.lock():
            restored = profile.restore(backup)
        assert restored != fresh and restored != generation
        demo = DemoProcesses(log, restored, api_port, sandbox_port)
        demo.launch("sandbox")
        demo.launch("api")
        with httpx.Client(base_url=demo.urls["api"], cookies=cookie, trust_env=False, timeout=8) as client:
            assert payload(client.get("/auth/session"))["account"] is None
            payload(client.post("/auth/login", json=CITIZEN))
            record = payload(client.get(sandbox))
            assert record["latest"]["status"] == "correction_requested" and record["receipts"] == receipt["receipts"]
            assert client.get(document + "/download").content.startswith(b"%PDF-")
            with httpx.Client(base_url=demo.urls["api"], trust_env=False, timeout=8) as other:
                payload(other.post("/auth/register", json=OTHER), 201)
                payload(other.get(document + "/download"), 404)
                payload(other.get(case + "/export"), 404)
            exported = payload(client.get(case + "/export"))["case"]
            assert len(exported["sandbox"]["observations"]) == 2
            payload(client.delete(document))
            payload(client.get(document + "/download"), 404)
            revision = payload(client.get(case))["revision"]
            payload(client.request("DELETE", case, json={"expected_revision": revision, "confirmed": True}))
            payload(client.get(case), 404)
            payload(client.get(sandbox), 404)
        demo.close()
        with closing(sqlite3.connect(restored / DATABASES[0])) as conn:
            for table in ("vault_documents", "vault_consents", "sandbox_intents", "sandbox_observations", "citizen_cases"):
                assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    finally:
        demo.close()


def main():
    with TemporaryDirectory(prefix="loksetu-recovery-") as directory:
        root = Path(directory)
        log_path = root / "servers.log"
        with log_path.open("w", encoding="utf-8") as log:
            try:
                run(DemoProfile(root / "profile"), log)
            except Exception:
                log.flush()
                print(log_path.read_text(encoding="utf-8"))
                raise
    print(json.dumps({"provider_outage": "passed", "receipt_recovery": "passed", "restart": "passed", "reset": "passed",
                      "backup_restore": "passed", "ownership": "passed", "deletion": "passed", "paid_calls": 0}))


if __name__ == "__main__":
    main()
