from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from time import time
from uuid import uuid4

from app.core.accounts import Account
from app.db.sqlite import LokSetuStore, utc_now


class CaseNotFound(Exception):
    pass


class CaseConflict(Exception):
    pass


CaseAccess = Account | str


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

            connection.execute("BEGIN IMMEDIATE")
            if "owner_id" not in {row["name"] for row in connection.execute("PRAGMA table_info(citizen_cases)")}:
                connection.execute("ALTER TABLE citizen_cases ADD COLUMN owner_id TEXT")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_case_owner ON citizen_cases(owner_id)")

    def create(self, service_id: str, goal: str, policy_baseline=None, owner: Account | None = None) -> tuple[dict, str | None]:
        with self.database.session() as connection:
            return self.create_in(connection, service_id, goal, policy_baseline, owner)

    def create_in(self, connection, service_id: str, goal: str, policy_baseline=None, owner: Account | None = None) -> tuple[dict, str | None]:
        token = None if owner else secrets.token_urlsafe(32)
        now = utc_now()
        case = {"id": "case-" + uuid4().hex, "service_id": service_id, "goal": goal,
                "revision": 1, "created_at": now, "updated_at": now,
                "query_session_id": "query-" + uuid4().hex, "facts": {},
                "evidence": [], "queries": [], "documents": {}, "links": [],
                "draft": None, "assessments": [], "policy_baseline": policy_baseline,
                "tracking": [], "impact_reviews": []}
        connection.execute("INSERT INTO citizen_cases(id, token_hash, revision, payload, owner_id) VALUES (?, ?, ?, ?, ?)",
                           (case["id"], self._hash(token) if token else "", 1, json.dumps(case), owner.id if owner else None))
        self._event(connection, case, "created", {})
        return case, token

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _read(self, connection, case_id: str, token: CaseAccess) -> dict:
        row = connection.execute("SELECT * FROM citizen_cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            raise CaseNotFound("Case not found or access key is invalid")
        if isinstance(token, Account):
            if token.role == "citizen":
                authorized = row["owner_id"] == token.id
            elif token.role == "operator":
                has_table = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'operator_delegations'"
                ).fetchone()
                authorized = bool(has_table and connection.execute(
                    """SELECT 1 FROM operator_delegations
                       WHERE case_id = ? AND operator_id = ? AND revoked_at IS NULL AND expires_at > ?""",
                    (case_id, token.id, int(time())),
                ).fetchone())
            else:
                authorized = False
        else:
            authorized = row["owner_id"] is None and hmac.compare_digest(row["token_hash"], self._hash(token))
        if not authorized:
            raise CaseNotFound("Case not found or access key is invalid")
        return json.loads(row["payload"])

    def get(self, case_id: str, token: CaseAccess) -> dict:
        with self.database.session() as connection:
            return self._read(connection, case_id, token)

    def list_owned(self, owner: Account) -> list[dict]:
        with self.database.session() as connection:
            rows = connection.execute(
                """SELECT id, json_extract(payload, '$.service_id') AS service_id,
                          json_extract(payload, '$.case_notice') AS notice
                   FROM citizen_cases WHERE owner_id = ? ORDER BY rowid""", (owner.id,)).fetchall()
        return [{**dict(row), "notice": json.loads(row["notice"]) if row["notice"] else None} for row in rows]

    def reconcile_notices(self, inspector, *, owner: Account | None = None, after: int = 0, limit: int = 50) -> int:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if owner:
                rows = connection.execute("SELECT rowid, payload FROM citizen_cases WHERE owner_id = ? ORDER BY rowid", (owner.id,)).fetchall()
            else:
                rows = connection.execute("""SELECT rowid, payload FROM citizen_cases
                    WHERE owner_id IS NOT NULL AND rowid > ? ORDER BY rowid LIMIT ?""", (after, limit)).fetchall()
            if not rows:
                return 0
            inspect = inspector()
            for row in rows:
                case = json.loads(row["payload"])
                notice, invalidate = inspect(case)
                previous = case.get("case_notice")
                if notice and previous and notice["observed_sha256"] == previous["observed_sha256"]:
                    notice["detected_at"] = previous["detected_at"]
                if not invalidate and notice == previous:
                    continue
                case["case_notice"] = notice
                if invalidate:
                    case["draft"].update(reviewed_revision=None, review_sha256=None)
                    case["revision"] += 1
                    case["updated_at"] = utc_now()
                    self._event(connection, case, "preparation_review_invalidated", {})
                connection.execute("UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?",
                                   (case["revision"], json.dumps(case, ensure_ascii=False), case["id"]))
            return rows[-1]["rowid"] if not owner and len(rows) == limit else 0

    def claim(self, case_id: str, token: str, owner: Account) -> dict:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT owner_id FROM citizen_cases WHERE id = ?", (case_id,)).fetchone()
            if row and row["owner_id"] == owner.id:
                return self._read(connection, case_id, owner)
            case = self._read(connection, case_id, token)
            case["revision"] += 1
            case["updated_at"] = utc_now()
            connection.execute(
                "UPDATE citizen_cases SET owner_id = ?, token_hash = '', revision = ?, payload = ? WHERE id = ?",
                (owner.id, case["revision"], json.dumps(case, ensure_ascii=False), case_id),
            )
            self._event(connection, case, "case_claimed", {})
            return case

    def owns_query_session(self, session_id: str) -> bool:
        with self.database.session() as connection:
            return connection.execute(
                "SELECT 1 FROM citizen_cases WHERE json_extract(payload, '$.query_session_id') = ?",
                (session_id,),
            ).fetchone() is not None

    def mutate(self, case_id: str, token: CaseAccess, expected_revision: int | None, kind: str, change, details=None) -> dict:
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

    def events(self, case_id: str, token: CaseAccess) -> list[dict]:
        with self.database.session() as connection:
            self._read(connection, case_id, token)
            return self._events(connection, case_id, limit=60)

    @staticmethod
    def _events(connection, case_id, *, limit: int = -1) -> list[dict]:
        rows = connection.execute("""SELECT revision, kind, details, created_at FROM citizen_case_events
                                     WHERE case_id = ? ORDER BY id DESC LIMIT ?""", (case_id, limit)).fetchall()
        return [{**dict(row), "details": json.loads(row["details"])} for row in reversed(rows)]

    def export(self, case_id: str, owner: Account) -> dict:
        from app.cases.tracking_authority import TrackingAuthority

        with self.database.session() as connection:
            connection.execute("BEGIN")
            case = self._read(connection, case_id, owner)
            events = self._events(connection, case_id)
            permissions = TrackingAuthority.history(connection, case_id)
            sandbox = None
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'sandbox_intents'").fetchone():
                intents = connection.execute("""SELECT id, case_revision, fingerprint, expires_at, state, receipt
                    FROM sandbox_intents WHERE case_id = ? ORDER BY rowid""", (case_id,)).fetchall()
                observations = connection.execute("SELECT payload FROM sandbox_observations WHERE case_id = ? ORDER BY seq", (case_id,)).fetchall()
                sandbox = {"mode": "simulated", "commands": [{**dict(row), "receipt": json.loads(row["receipt"] or "null")} for row in intents],
                           "observations": [json.loads(row["payload"]) for row in observations]}
        fields = ("id", "service_id", "goal", "revision", "created_at", "updated_at", "facts", "evidence",
                  "queries", "documents", "links", "draft", "assessments", "tracking", "impact_reviews")
        return ({key: case[key] for key in fields} | {"events": events, "data_access": permissions, "case_notice": case.get("case_notice")}
                | ({"sandbox": sandbox} if sandbox is not None else {}))

    def delete(self, case_id: str, owner: Account, expected_revision: int):
        with self.database.session() as connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE")
            case = self._read(connection, case_id, owner)
            if case["revision"] != expected_revision:
                raise CaseConflict("This case changed. Refresh it before deleting it.")
            parents = connection.execute(
                """SELECT payload FROM citizen_cases
                   WHERE EXISTS (SELECT 1 FROM json_each(payload, '$.links')
                                 WHERE json_extract(value, '$.case_id') = ?)""", (case_id,)).fetchall()
            for row in parents:
                parent = json.loads(row["payload"])
                parent["links"] = [link for link in parent["links"] if link["case_id"] != case_id]
                parent["revision"] += 1
                parent["updated_at"] = utc_now()
                if parent["draft"]:
                    parent["draft"]["reviewed_revision"] = None
                connection.execute("UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?",
                                   (parent["revision"], json.dumps(parent, ensure_ascii=False), parent["id"]))
                self._event(connection, parent, "linked_case_removed", {})
            connection.execute("UPDATE citizen_case_events SET details = '{}' WHERE json_extract(details, '$.child_case_id') = ?", (case_id,))
            connection.execute("DELETE FROM citizen_case_events WHERE case_id = ?", (case_id,))
            connection.execute("DELETE FROM case_tracking_authorizations WHERE case_id = ?", (case_id,))
            connection.execute("DELETE FROM case_tracking_consents WHERE case_id = ?", (case_id,))
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'sandbox_intents'").fetchone():
                if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'sandbox_document_bindings'").fetchone():
                    connection.execute("DELETE FROM sandbox_document_bindings WHERE intent_id IN (SELECT id FROM sandbox_intents WHERE case_id = ?)", (case_id,))
                connection.execute("DELETE FROM sandbox_intents WHERE case_id = ?", (case_id,))
                connection.execute("DELETE FROM sandbox_observations WHERE case_id = ?", (case_id,))
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'vault_consents'").fetchone():
                connection.execute("DELETE FROM vault_consents WHERE case_id = ?", (case_id,))
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'operator_delegations'").fetchone():
                connection.execute("DELETE FROM operator_delegations WHERE case_id = ?", (case_id,))
            connection.execute("DELETE FROM audit_events WHERE session_id = ?", (case["query_session_id"],))
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'query_turns'").fetchone():
                connection.execute("DELETE FROM query_turns WHERE session_id = ?", (case["query_session_id"],))
            connection.execute("DELETE FROM citizen_cases WHERE id = ?", (case_id,))

    def create_income_prerequisite(self, parent_id: str, parent_token: CaseAccess, revision: int, policy_baseline=None) -> tuple[dict, dict, str | None]:
        """Create and link both records in one transaction; never retain the child token."""
        owner = parent_token if isinstance(parent_token, Account) else None
        token, now = (None if owner else secrets.token_urlsafe(32)), utc_now()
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
            connection.execute("INSERT INTO citizen_cases(id, token_hash, revision, payload, owner_id) VALUES (?, ?, ?, ?, ?)",
                               (child["id"], self._hash(token) if token else "", 1, json.dumps(child), owner.id if owner else None))
            self._event(connection, child, "created_as_prerequisite", {})
            parent["links"].append({"case_id": child["id"], "service_id": child["service_id"], "relationship": "legacy_income_document_preparation", "created_at": now})
            parent["revision"] += 1
            parent["updated_at"] = now
            connection.execute("UPDATE citizen_cases SET revision = ?, payload = ? WHERE id = ?", (parent["revision"], json.dumps(parent), parent_id))
            self._event(connection, parent, "prerequisite_linked", {"child_case_id": child["id"]})
        return parent, child, token
