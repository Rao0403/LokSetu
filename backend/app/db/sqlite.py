from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / ".data" / "loksetu.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LokSetuStore:
    def __init__(self, db_path: str | Path | None = None):
        configured_path = db_path or os.getenv("LOKSETU_DB_PATH")
        self.db_path = Path(configured_path) if configured_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._enable_wal()
        self.init_schema()

    def _enable_wal(self) -> None:
        # WAL is persistent per database file: readers no longer wait behind writers
        # (background workers, audit logging), and commits avoid a full journal rewrite.
        connection = sqlite3.connect(self.db_path)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass  # Keep the default journal on filesystems without shared-memory support.
        finally:
            connection.close()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        # NORMAL is durable across application crashes in WAL mode and skips an fsync per commit.
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def init_schema(self) -> None:
        with self.session() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    application_id TEXT PRIMARY KEY,
                    service_id TEXT NOT NULL,
                    service_title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    applicant_name TEXT,
                    profile_json TEXT NOT NULL,
                    form_json TEXT NOT NULL,
                    timeline_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_audit_events_session
                ON audit_events(session_id, id);
                """
            )

    def save_application(self, record: dict[str, Any]) -> None:
        now = utc_now()
        with self.session() as connection:
            connection.execute(
                """
                INSERT INTO applications (
                    application_id, service_id, service_title, status, applicant_name,
                    profile_json, form_json, timeline_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["application_id"],
                    record["service_id"],
                    record["service_title"],
                    record["status"],
                    record.get("applicant_name"),
                    json.dumps(record.get("profile", {}), ensure_ascii=False),
                    json.dumps(record.get("form", {}), ensure_ascii=False),
                    json.dumps(record.get("timeline", []), ensure_ascii=False),
                    record.get("created_at", now),
                    now,
                ),
            )

    def update_application_status(self, application_id: str, status: str, timeline: list[dict[str, Any]]) -> None:
        with self.session() as connection:
            connection.execute(
                """
                UPDATE applications
                SET status = ?, timeline_json = ?, updated_at = ?
                WHERE application_id = ?
                """,
                (status, json.dumps(timeline, ensure_ascii=False), utc_now(), application_id),
            )

    def get_application(self, application_id: str) -> dict[str, Any] | None:
        with self.session() as connection:
            row = connection.execute(
                "SELECT * FROM applications WHERE application_id = ?",
                (application_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "application_id": row["application_id"],
            "service_id": row["service_id"],
            "service_title": row["service_title"],
            "status": row["status"],
            "applicant_name": row["applicant_name"],
            "profile": json.loads(row["profile_json"]),
            "form": json.loads(row["form_json"]),
            "timeline": json.loads(row["timeline_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def log_audit(self, session_id: str, event_type: str, payload: dict[str, Any], *, case_id: str | None = None) -> None:
        with self.session() as connection:
            self._insert_query_record(connection, "audit_events (session_id, event_type, payload_json, created_at)",
                                      (session_id, event_type, json.dumps(payload, ensure_ascii=False), utc_now()), case_id)

    def log_query_turn(self, session_id: str, message: str, answer: str, *, case_id: str | None = None):
        with self.session() as connection:
            self._insert_query_record(connection, "query_turns (session_id, user_text, assistant_text)",
                                      (session_id, message, answer), case_id)

    def log_query_batch(self, session_id: str, events: list[tuple[str, dict[str, Any], str]],
                        turn: tuple[str, str] | None = None, *, case_id: str | None = None) -> None:
        """Write a request's audit events and conversation turn in one transaction."""
        if not events and turn is None:
            return
        with self.session() as connection:
            for event_type, payload, created_at in events:
                self._insert_query_record(connection, "audit_events (session_id, event_type, payload_json, created_at)",
                                          (session_id, event_type, json.dumps(payload, ensure_ascii=False), created_at), case_id)
            if turn is not None:
                self._insert_query_record(connection, "query_turns (session_id, user_text, assistant_text)",
                                          (session_id, *turn), case_id)

    @staticmethod
    def _insert_query_record(connection, target, values, case_id):
        placeholders = ", ".join("?" for _ in values)
        if case_id:
            # The case must still exist at write time, including after an in-flight request resumes.
            connection.execute(f"""INSERT INTO {target} SELECT {placeholders}
                                   WHERE EXISTS (SELECT 1 FROM citizen_cases WHERE id = ?
                                                 AND json_extract(payload, '$.query_session_id') = ?)""",
                               (*values, case_id, values[0]))
        else:
            connection.execute(f"INSERT INTO {target} VALUES ({placeholders})", values)

    def list_audit(self, session_id: str) -> list[dict[str, Any]]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT id, session_id, event_type, payload_json, created_at
                FROM audit_events
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "event_type": row["event_type"],
                "payload": json.loads(row["payload_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]
