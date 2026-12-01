from __future__ import annotations

import json
import time
from uuid import uuid4


class IndexState:
    def __init__(self, database, name: str):
        self.database, self.name = database, name
        with database.session() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS query_evidence_indexes (name TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS query_index_builds (
                    name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, token TEXT NOT NULL,
                    status TEXT NOT NULL, available_at REAL NOT NULL
                );
            """)

    def manifest(self) -> dict | None:
        with self.database.session() as connection:
            row = connection.execute("SELECT payload FROM query_evidence_indexes WHERE name = ?", (self.name,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def status(self, fingerprint: str) -> str:
        with self.database.session() as connection:
            row = connection.execute("SELECT * FROM query_index_builds WHERE name = ?", (self.name,)).fetchone()
        if row and row["fingerprint"] == fingerprint and row["available_at"] > time.time():
            return row["status"]
        return "pending"

    def claim(self, fingerprint: str, *, timeout: float, ignore_backoff: bool, previous: dict | None) -> str | None:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT * FROM query_index_builds WHERE name = ?", (self.name,)).fetchone()
            now = time.time()
            if existing and existing["available_at"] > now and (
                existing["status"] == "building" or (existing["fingerprint"] == fingerprint and not ignore_backoff)
            ):
                return None
            active = connection.execute("SELECT payload FROM query_evidence_indexes WHERE name = ?", (self.name,)).fetchone()
            if (json.loads(active["payload"]) if active else None) != previous:
                return None
            token = uuid4().hex
            connection.execute("REPLACE INTO query_index_builds VALUES (?, ?, ?, 'building', ?)",
                               (self.name, fingerprint, token, now + timeout + 10))
            return token

    def promote(self, token: str, manifest: dict, *, is_current) -> bool:
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            claim = connection.execute("SELECT 1 FROM query_index_builds WHERE name = ? AND token = ? AND status = 'building' AND available_at > ?",
                                       (self.name, token, time.time())).fetchone()
            if not claim or not is_current():
                return False
            connection.execute("REPLACE INTO query_evidence_indexes VALUES (?, ?)", (self.name, json.dumps(manifest)))
            connection.execute("DELETE FROM query_index_builds WHERE name = ?", (self.name,))
            return True

    def fail(self, token: str) -> None:
        with self.database.session() as connection:
            connection.execute("UPDATE query_index_builds SET status = 'retrying', available_at = ? WHERE name = ? AND token = ?",
                               (time.time() + 300, self.name, token))
