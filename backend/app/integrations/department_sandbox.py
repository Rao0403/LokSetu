from __future__ import annotations

import hmac
import json
import os
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response

from app.cases.policy import digest
from app.db.sqlite import LokSetuStore, utc_now
from app.integrations.department_contract import DepartmentCommand, MODE, OfficerDecision, RULESET


class DepartmentSandbox:
    def __init__(self, database):
        self.database = database
        with database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS demo_applications (
                    id TEXT PRIMARY KEY, case_reference TEXT UNIQUE NOT NULL, subject TEXT NOT NULL,
                    department TEXT NOT NULL, revision INTEGER NOT NULL, status TEXT NOT NULL,
                    packet TEXT NOT NULL, certificate TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS demo_commands (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, receipt TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS demo_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, application_id TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_demo_events_application ON demo_events(application_id, seq);
            """)

    @staticmethod
    def _public(row):
        return {"application_id": row["id"], "department": row["department"], "revision": row["revision"],
                "status": row["status"], "certificate": row["certificate"], "mode": MODE, "ruleset": RULESET}

    def _event(self, conn, application_id, kind, reason=None):
        row = conn.execute("SELECT * FROM demo_applications WHERE id = ?", (application_id,)).fetchone()
        event = self._public(row) | {"kind": kind, "reason": reason, "observed_at": utc_now()}
        cursor = conn.execute("INSERT INTO demo_events(application_id, payload) VALUES (?, ?)", (application_id, json.dumps(event)))
        return event | {"seq": cursor.lastrowid}

    def receipt(self, key):
        with self.database.session() as conn:
            row = conn.execute("SELECT receipt FROM demo_commands WHERE id = ?", (key,)).fetchone()
        return json.loads(row["receipt"]) if row else None

    def close_command(self, key):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT receipt FROM demo_commands WHERE id = ?", (key,)).fetchone()
            if row:
                return json.loads(row["receipt"])
            conn.execute("INSERT INTO demo_commands VALUES (?, 'closed', 'null')", (key,))
            return None

    def submit(self, key, command):
        body = command.model_dump()
        fingerprint = digest(body)
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT fingerprint, receipt FROM demo_commands WHERE id = ?", (key,)).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise HTTPException(409, "This command key is bound to a different packet.")
                return json.loads(previous["receipt"])
            packet = command.packet
            if command.department == "revenue":
                if packet.income_proof is None or packet.certificate is not None:
                    raise HTTPException(422, "The fictional Revenue fixture requires synthetic income proof.")
            else:
                issued = conn.execute("""SELECT 1 FROM demo_applications
                    WHERE certificate = ? AND subject = ? AND department = 'revenue' AND status = 'approved'""",
                    (packet.certificate, command.subject)).fetchone()
                if packet.income_proof is not None or not issued:
                    raise HTTPException(422, "The fictional Education rule requires a synthetic Revenue certificate issued to this demo citizen.")
            existing = conn.execute("SELECT * FROM demo_applications WHERE case_reference = ?", (command.case_reference,)).fetchone()
            if existing:
                if (existing["id"] != command.application_id or existing["department"] != command.department
                        or existing["subject"] != command.subject or existing["revision"] != command.application_revision
                        or existing["status"] != "correction_requested"):
                    raise HTTPException(409, "The simulated application changed or cannot be resubmitted.")
                if command.department != "revenue" or packet.income_proof != "replacement_fixture":
                    raise HTTPException(422, "Supply the replacement synthetic income proof requested by Revenue.")
                application_id = existing["id"]
                conn.execute("""UPDATE demo_applications SET status = 'submitted', revision = revision + 1, packet = ?
                    WHERE id = ?""", (json.dumps(body["packet"]), application_id))
                event = self._event(conn, application_id, "resubmitted")
            else:
                if command.application_id or command.application_revision:
                    raise HTTPException(409, "The simulated application does not exist.")
                application_id = "SIM-" + uuid4().hex
                conn.execute("INSERT INTO demo_applications VALUES (?, ?, ?, ?, 1, 'submitted', ?, NULL)",
                             (application_id, command.case_reference, command.subject, command.department, json.dumps(body["packet"])))
                event = self._event(conn, application_id, "submitted")
            receipt = {"receipt_id": "SIM-R-" + uuid4().hex, "event": event}
            conn.execute("INSERT INTO demo_commands VALUES (?, ?, ?)", (key, fingerprint, json.dumps(receipt)))
            return receipt

    def events(self, application_id, after):
        with self.database.session() as conn:
            rows = conn.execute("""SELECT seq, payload FROM demo_events WHERE application_id = ? AND seq > ?
                                ORDER BY seq LIMIT 50""", (application_id, after)).fetchall()
        return [json.loads(row["payload"]) | {"seq": row["seq"]} for row in rows]

    def queue(self):
        with self.database.session() as conn:
            rows = conn.execute("SELECT * FROM demo_applications WHERE status = 'submitted' ORDER BY rowid LIMIT 50").fetchall()
        return [self._public(row) | {"packet": json.loads(row["packet"])} for row in rows]

    def decide(self, application_id, decision):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM demo_applications WHERE id = ?", (application_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Simulated application not found.")
            if row["revision"] != decision.expected_revision or row["status"] != "submitted":
                raise HTTPException(409, "This simulated application has already changed.")
            certificate = reason = None
            packet = json.loads(row["packet"])
            if decision.action == "request_correction":
                if row["department"] != "revenue" or packet["income_proof"] != "original_fixture":
                    raise HTTPException(422, "This fixture has no pending replacement requirement.")
                status, reason = "correction_requested", "replace_income_proof"
            elif decision.action == "reject":
                status, reason = "rejected", "synthetic_review_rejected"
            else:
                if row["department"] == "revenue" and packet["income_proof"] != "replacement_fixture":
                    raise HTTPException(422, "Request replacement proof before approving this Revenue fixture.")
                status = "approved"
                if row["department"] == "revenue":
                    certificate = "SYN-" + uuid4().hex
            conn.execute("""UPDATE demo_applications SET revision = revision + 1, status = ?, certificate = ?
                WHERE id = ?""", (status, certificate, application_id))
            return self._event(conn, application_id, status, reason)


def create_department_app(sandbox, token):
    def authenticate(authorization: str = Header(default="")):
        if not hmac.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(401, "Sandbox credentials required.")

    application = FastAPI(title="LokSetu simulated departments", dependencies=[Depends(authenticate)])

    def check_key(key: str):
        if len(key) != 32 or any(character not in "0123456789abcdef" for character in key):
            raise HTTPException(422, "Invalid simulated command key.")

    @application.get("/health")
    def health():
        return {"mode": MODE, "status": "ok"}

    @application.put("/commands/{key}")
    def submit(key: str, command: DepartmentCommand):
        check_key(key)
        return sandbox.submit(key, command)

    @application.get("/commands/{key}")
    def receipt(key: str, response: Response):
        check_key(key)
        response.headers["Cache-Control"] = "no-store"
        receipt = sandbox.receipt(key)
        if receipt is None:
            raise HTTPException(404, "Simulated receipt not found.")
        return receipt

    @application.delete("/commands/{key}")
    def close(key: str):
        check_key(key)
        return {"receipt": sandbox.close_command(key)}

    @application.get("/applications/{application_id}/events")
    def events(application_id: str, after: int = Query(0, ge=0)):
        return {"events": sandbox.events(application_id, after)}

    @application.get("/officer")
    def queue():
        return {"applications": sandbox.queue()}

    @application.post("/officer/{application_id}")
    def decide(application_id: str, decision: OfficerDecision):
        return sandbox.decide(application_id, decision)

    return application


def local_department_app():
    load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=False)
    token = os.getenv("LOKSETU_SANDBOX_TOKEN", "")
    if len(token) < 24:
        raise RuntimeError("Set LOKSETU_SANDBOX_TOKEN to a local secret of at least 24 characters.")
    path = Path(os.getenv("LOKSETU_SANDBOX_DB_PATH") or Path(__file__).resolve().parents[2] / ".data" / "departments.sqlite3")
    return create_department_app(DepartmentSandbox(LokSetuStore(path)), token)
