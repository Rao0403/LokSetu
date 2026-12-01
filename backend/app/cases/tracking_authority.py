from __future__ import annotations

from time import time
from uuid import uuid4

from app.cases.policy import digest
from app.cases.store import CaseConflict, CaseStore
from app.core.accounts import Account


SCOPE = "tracking_status_read"
PURPOSE = "Check the status of this application"
CONSENT_SECONDS = 30 * 60
AUTHORIZATION_SECONDS = 5 * 60


class TrackingPermissionDenied(Exception):
    pass


class TrackingAuthority:
    def __init__(self, store: CaseStore):
        self.store = store
        with store.database.session() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS case_tracking_consents (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, owner_id TEXT NOT NULL,
                    provider TEXT NOT NULL, scope TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, revoked_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_tracking_consent_case ON case_tracking_consents(case_id);
                CREATE TABLE IF NOT EXISTS case_tracking_authorizations (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, consent_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, consumed_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_tracking_authorization_case ON case_tracking_authorizations(case_id);
            """)

    def _current(self, connection, case_id, actor, revision):
        case = self.store._read(connection, case_id, actor)
        if case["revision"] != revision:
            raise CaseConflict("This case changed. Refresh it and review the status request again.")
        return case

    @staticmethod
    def _binding(case, actor, provider, reference):
        return digest({"case": case["id"], "owner": actor.id, "service": case["service_id"],
                       "provider": provider.provider_id, "destination": provider.provider_name,
                       "reference": reference, "scope": SCOPE, "purpose": PURPOSE})

    def grant(self, case_id: str, actor: Account, revision: int, provider, reference: str) -> dict:
        now = int(time())
        with self.store.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            case = self._current(connection, case_id, actor, revision)
            binding = self._binding(case, actor, provider, reference)
            existing = connection.execute(
                """SELECT id, expires_at FROM case_tracking_consents WHERE case_id = ? AND owner_id = ?
                   AND payload_sha256 = ? AND expires_at > ? AND revoked_at IS NULL""",
                (case_id, actor.id, binding, now),
            ).fetchone()
            if existing:
                return dict(existing)
            consent = "consent-" + uuid4().hex
            expires = now + CONSENT_SECONDS
            connection.execute(
                "INSERT INTO case_tracking_consents VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                (consent, case_id, actor.id, provider.provider_name, SCOPE, binding, now, expires),
            )
            return {"id": consent, "expires_at": expires}

    def _valid_consent(self, connection, case, actor, provider, reference, consent_id, now):
        consent = connection.execute(
            """SELECT id, expires_at FROM case_tracking_consents WHERE id = ? AND case_id = ? AND owner_id = ?
               AND payload_sha256 = ? AND expires_at > ? AND revoked_at IS NULL""",
            (consent_id, case["id"], actor.id, self._binding(case, actor, provider, reference), now),
        ).fetchone()
        if not consent:
            raise TrackingPermissionDenied("Grant active consent for this application reference first.")
        return consent

    def authorize(self, case_id: str, actor: Account, revision: int, provider, reference: str, consent_id: str) -> dict:
        now = int(time())
        authorization = "authz-" + uuid4().hex
        with self.store.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            case = self._current(connection, case_id, actor, revision)
            consent = self._valid_consent(connection, case, actor, provider, reference, consent_id, now)
            expires = min(consent["expires_at"], now + AUTHORIZATION_SECONDS)
            connection.execute("INSERT INTO case_tracking_authorizations VALUES (?, ?, ?, ?, ?, ?, NULL)",
                               (authorization, case_id, consent_id, revision, now, expires))
        return {"id": authorization, "expires_at": expires}

    def consume(self, case_id: str, actor: Account, revision: int, provider, reference: str, authorization_id: str | None):
        now = int(time())
        with self.store.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            case = self._current(connection, case_id, actor, revision)
            authorization = connection.execute(
                """SELECT consent_id FROM case_tracking_authorizations WHERE id = ? AND case_id = ?
                   AND revision = ? AND expires_at > ? AND consumed_at IS NULL""",
                (authorization_id, case_id, revision, now),
            ).fetchone()
            if not authorization:
                raise TrackingPermissionDenied("Review and authorize a new status check.")
            self._valid_consent(connection, case, actor, provider, reference, authorization["consent_id"], now)
            connection.execute("UPDATE case_tracking_authorizations SET consumed_at = ? WHERE id = ?", (now, authorization_id))

    def verify_completion(self, case, actor: Account, provider, reference, authorization_id):
        now = int(time())
        with self.store.database.session() as connection:
            authorization = connection.execute(
                """SELECT consent_id FROM case_tracking_authorizations WHERE id = ? AND case_id = ?
                   AND revision = ? AND expires_at > ? AND consumed_at IS NOT NULL""",
                (authorization_id, case["id"], case["revision"], now),
            ).fetchone()
            if not authorization:
                raise TrackingPermissionDenied("The status authorization expired before the check completed.")
            self._valid_consent(connection, case, actor, provider, reference, authorization["consent_id"], now)

    def revoke(self, case_id: str, actor: Account, consent_id: str):
        with self.store.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self.store._read(connection, case_id, actor)
            changed = connection.execute(
                """UPDATE case_tracking_consents SET revoked_at = COALESCE(revoked_at, ?)
                   WHERE id = ? AND case_id = ? AND owner_id = ?""", (int(time()), consent_id, case_id, actor.id),
            ).rowcount
            if not changed:
                raise TrackingPermissionDenied("Consent not found for this case.")

    def list(self, case_id: str, actor: Account) -> list[dict]:
        with self.store.database.session() as connection:
            self.store._read(connection, case_id, actor)
            return self.history(connection, case_id)["consents"]

    @staticmethod
    def history(connection, case_id: str) -> dict:
        return {
            "consents": [dict(row) for row in connection.execute(
                """SELECT id, provider, scope, created_at, expires_at, revoked_at
                   FROM case_tracking_consents WHERE case_id = ? ORDER BY rowid DESC""", (case_id,))],
            "authorizations": [dict(row) for row in connection.execute(
                """SELECT consent_id, created_at, expires_at, consumed_at
                   FROM case_tracking_authorizations WHERE case_id = ? ORDER BY rowid DESC""", (case_id,))],
        }
