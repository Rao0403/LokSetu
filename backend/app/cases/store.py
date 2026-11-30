from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from uuid import uuid4

from app.db.sqlite import LokSetuStore, utc_now


class CaseNotFound(Exception):
    pass


class CaseConflict(Exception):
    pass


class CaseStore:
    def __init__(self, database: LokSetuStore):
        self.database = database
        with database.session() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS citizen_cases (
                    id TEXT PRIMARY KEY, token_hash TEXT NOT NULL,
                    revision INTEGER NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS citizen_case_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, kind TEXT NOT NULL,
                    details TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_case_events ON citizen_case_events(case_id, id);
                CREATE INDEX IF NOT EXISTS idx_case_query_session
                    ON citizen_cases(json_extract(payload, '$.query_session_id'));
            """)

    def create(self, service_id: str, goal: str, policy_baseline=None) -> tuple[dict, str]:
        token = secrets.token_urlsafe(32)
        now = utc_now()
        case = {"id": "case-" + uuid4().hex, "service_id": service_id, "goal": goal,
                "revision": 1, "created_at": now, "updated_at": now,
                "query_session_id": "query-" + uuid4().hex, "facts": {},
                "evidence": [], "queries": [], "documents": {}, "links": [],
                "draft": None, "assessments": [], "policy_baseline": policy_baseline,
                "tracking": [], "impact_reviews": []}
        with self.database.session() as connection:
            connection.execute("INSERT INTO citizen_cases VALUES (?, ?, ?, ?)",
                               (case["id"], self._hash(token), 1, json.dumps(case)))
            self._event(connection, case, "created", {})
        return case, token

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _read(self, connection, case_id: str, token: str) -> dict:
        row = connection.execute("SELECT * FROM citizen_cases WHERE id = ?", (case_id,)).fetchone()
        if row is None or not hmac.compare_digest(row["token_hash"], self._hash(token)):
            raise CaseNotFound("Case not found or access key is invalid")
        return json.loads(row["payload"])

    def get(self, case_id: str, token: str) -> dict:
        with self.database.session() as connection:
            return self._read(connection, case_id, token)

    def owns_query_session(self, session_id: str) -> bool:
        with self.database.session() as connection:
            return connection.execute(
                "SELECT 1 FROM citizen_cases WHERE json_extract(payload, '$.query_session_id') = ?",
                (session_id,),
            ).fetchone() is not None

    def mutate(self, case_id: str, token: str, expected_revision: int | None, kind: str, change, details=None) -> dict:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            case = self._read(connection, case_id, token)
            if expected_revision is not None and expected_revision != case["revision"]:
                raise CaseConflict("This case changed. Refresh it before saving again.")
            change(case)
            case["revision"] += 1
            case["updated_at"] = utc_now()
            connection.execute("UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?",
                               (case["revision"], json.dumps(case, ensure_ascii=False), case_id))
            self._event(connection, case, kind, details or {})
            return case

    @staticmethod
    def _event(connection, case, kind, details):
        connection.execute("INSERT INTO citizen_case_events(case_id, revision, kind, details, created_at) VALUES (?, ?, ?, ?, ?)",
                           (case["id"], case["revision"], kind, json.dumps(details), utc_now()))

    def events(self, case_id: str, token: str) -> list[dict]:
        with self.database.session() as connection:
            self._read(connection, case_id, token)
            rows = connection.execute("SELECT revision, kind, details, created_at FROM citizen_case_events WHERE case_id = ? ORDER BY id DESC LIMIT 60", (case_id,)).fetchall()
        return [{**dict(row), "details": json.loads(row["details"])} for row in reversed(rows)]

    def create_income_prerequisite(self, parent_id: str, parent_token: str, revision: int, policy_baseline=None) -> tuple[dict, dict, str]:
        """Create and link both records in one transaction; never retain the child token."""
        token, now = secrets.token_urlsafe(32), utc_now()
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            parent = self._read(connection, parent_id, parent_token)
            if parent["revision"] != revision:
                raise CaseConflict("This case changed. Refresh it before saving again.")
            if parent["service_id"] != "mh-mahadbt-scholarship" or parent["links"]:
                raise ValueError("An income prerequisite is only supported once per scholarship case")
            child = {"id": "case-" + uuid4().hex, "service_id": "mh-income-certificate",
                     "goal": "Prepare income-certificate evidence for a scholarship; current-year acceptance requires confirmation.",
                     "revision": 1, "created_at": now, "updated_at": now, "query_session_id": "query-" + uuid4().hex,
                     "facts": {}, "evidence": [], "queries": [], "documents": {}, "links": [], "draft": None,
                     "assessments": [], "policy_baseline": policy_baseline, "tracking": [], "impact_reviews": []}
            connection.execute("INSERT INTO citizen_cases VALUES (?, ?, ?, ?)", (child["id"], self._hash(token), 1, json.dumps(child)))
            self._event(connection, child, "created_as_prerequisite", {})
            parent["links"].append({"case_id": child["id"], "service_id": child["service_id"], "relationship": "legacy_income_document_preparation", "created_at": now})
            parent["revision"] += 1
            parent["updated_at"] = now
            connection.execute("UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?", (parent["revision"], json.dumps(parent), parent_id))
            self._event(connection, parent, "prerequisite_linked", {"child_case_id": child["id"]})
        return parent, child, token
