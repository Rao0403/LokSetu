from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import asdict, dataclass
from threading import BoundedSemaphore
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.db.sqlite import LokSetuStore


COOKIE = "loksetu_session"
SESSION_SECONDS = 8 * 60 * 60
BROWSER_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
Role = Literal["citizen", "operator", "admin"]
_hash_slots = BoundedSemaphore(2)


@dataclass(frozen=True)
class Account:
    id: str
    username: str
    role: Role


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    password: SecretStr = Field(min_length=12, max_length=128)


def _password_hash(password: str, salt: bytes) -> bytes:
    with _hash_slots:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=2, maxmem=96 * 1024**2)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Accounts:
    def __init__(self, database: LokSetuStore):
        self.database = database
        with database.session() as connection:
            existing_accounts = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'accounts'"
            ).fetchone()
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, role TEXT NOT NULL CHECK(role IN ('citizen', 'operator', 'admin')),
                    salt BLOB NOT NULL, password_hash BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_sessions (
                    token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL, expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_account_sessions_expiry ON account_sessions(expires_at);
                CREATE TABLE IF NOT EXISTS account_auth_limits (
                    scope TEXT NOT NULL, bucket INTEGER NOT NULL, attempts INTEGER NOT NULL,
                    PRIMARY KEY(scope, bucket)
                );
                CREATE TABLE IF NOT EXISTS account_query_sessions (
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL
                );
            """)
            if existing_accounts and "'operator'" not in (existing_accounts["sql"] or ""):
                connection.execute("BEGIN IMMEDIATE")
                connection.executescript("""
                    CREATE TABLE accounts_v2 (
                        id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                        role TEXT NOT NULL CHECK(role IN ('citizen', 'operator', 'admin')),
                        salt BLOB NOT NULL, password_hash BLOB NOT NULL
                    );
                    INSERT INTO accounts_v2 SELECT id, username, role, salt, password_hash FROM accounts;
                    DROP TABLE accounts;
                    ALTER TABLE accounts_v2 RENAME TO accounts;
                """)

    def register(self, credentials: Credentials, *, role: Role = "citizen") -> Account:
        username = credentials.username.lower()
        account = Account("acct-" + uuid4().hex, username, role)
        salt = secrets.token_bytes(16)
        password_hash = _password_hash(credentials.password.get_secret_value(), salt)
        with self.database.session() as connection:
            try:
                connection.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?)",
                                   (account.id, username, role, salt, password_hash))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "That username is already in use.") from None
        return account

    def authenticate(self, credentials: Credentials) -> Account:
        with self.database.session() as connection:
            row = connection.execute("SELECT * FROM accounts WHERE username = ?", (credentials.username.lower(),)).fetchone()
        salt = row["salt"] if row else bytes(16)
        expected = row["password_hash"] if row else bytes(64)
        matches = hmac.compare_digest(expected, _password_hash(credentials.password.get_secret_value(), salt))
        if row is None or not matches:
            raise HTTPException(401, "Username or password is incorrect.")
        return Account(row["id"], row["username"], row["role"])

    def limit_auth(self, host: str, action: str):
        bucket = int(time()) // 60
        scope = _digest(f"{action}:{host}")
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM account_auth_limits WHERE bucket < ?", (bucket - 1,))
            row = connection.execute("SELECT attempts FROM account_auth_limits WHERE scope = ? AND bucket = ?",
                                     (scope, bucket)).fetchone()
            if row and row["attempts"] >= 12:
                raise HTTPException(429, "Too many account requests. Try again in a minute.")
            connection.execute("""INSERT INTO account_auth_limits VALUES (?, ?, 1)
                                  ON CONFLICT(scope, bucket) DO UPDATE SET attempts = attempts + 1""", (scope, bucket))

    def issue(self, account: Account, previous: str | None) -> str:
        token = secrets.token_urlsafe(32)
        now = int(time())
        with self.database.session() as connection:
            connection.execute("DELETE FROM account_sessions WHERE expires_at <= ? OR token_hash = ?",
                               (now, _digest(previous or "")))
            connection.execute("INSERT INTO account_sessions VALUES (?, ?, ?)", (_digest(token), account.id, now + SESSION_SECONDS))
        return token

    def revoke(self, token: str | None):
        if token:
            with self.database.session() as connection:
                connection.execute("DELETE FROM account_sessions WHERE token_hash = ?", (_digest(token),))

    def session(self, request: Request) -> Account | None:
        token = request.cookies.get(COOKIE)
        if not token or len(token) != 43:
            return None
        with self.database.session() as connection:
            row = connection.execute(
                """SELECT accounts.id, username, role FROM account_sessions
                   JOIN accounts ON accounts.id = account_sessions.account_id
                   WHERE token_hash = ? AND expires_at > ?""", (_digest(token), int(time())),
            ).fetchone()
        return Account(row["id"], row["username"], row["role"]) if row else None

    @staticmethod
    def check_origin(request: Request):
        origin = request.headers.get("origin")
        allowed = (*BROWSER_ORIGINS, str(request.base_url).rstrip("/"))
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in allowed:
            raise HTTPException(403, "This request did not come from the LokSetu workspace.")

    def require(self, request: Request, role: Role = "citizen") -> Account:
        self.check_origin(request)
        account = self.session(request)
        if account is None:
            raise HTTPException(401, "Sign in to continue.")
        if account.role != role:
            raise HTTPException(403, "This account cannot access this workspace.")
        return account

    def query_session(self, owner: Account, requested: str | None) -> str:
        with self.database.session() as connection:
            if requested:
                if connection.execute("SELECT 1 FROM account_query_sessions WHERE id = ? AND owner_id = ?",
                                      (requested, owner.id)).fetchone():
                    return requested
                raise HTTPException(404, "Conversation not found")
            session = "query-" + uuid4().hex
            connection.execute("INSERT INTO account_query_sessions VALUES (?, ?)", (session, owner.id))
        return session


class AccountRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request):
            try:
                return await original(request)
            except RequestValidationError:
                raise HTTPException(422, "Enter a valid username and a password of 12 to 128 characters.") from None

        return handler


def create_account_router(accounts: Accounts) -> APIRouter:
    router = APIRouter(prefix="/auth", route_class=AccountRoute)

    def establish(account: Account, request: Request, response: Response):
        secure = request.url.scheme == "https" or request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
        response.set_cookie(COOKIE, accounts.issue(account, request.cookies.get(COOKIE)), max_age=SESSION_SECONDS,
                            httponly=True, secure=secure, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return {"account": asdict(account)}

    @router.post("/register", status_code=201)
    def register(credentials: Credentials, request: Request, response: Response):
        accounts.check_origin(request)
        accounts.limit_auth(request.client.host if request.client else "unknown", "register")
        return establish(accounts.register(credentials), request, response)

    @router.post("/login")
    def login(credentials: Credentials, request: Request, response: Response):
        accounts.check_origin(request)
        accounts.limit_auth(request.client.host if request.client else "unknown", "login")
        return establish(accounts.authenticate(credentials), request, response)

    @router.get("/session")
    def session(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        account = accounts.session(request)
        return {"account": asdict(account) if account else None}

    @router.post("/logout")
    def logout(request: Request, response: Response):
        accounts.check_origin(request)
        accounts.revoke(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, httponly=True, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return {"account": None}

    @router.get("/admin/overview")
    def admin_overview(request: Request, response: Response):
        accounts.require(request, "admin")
        response.headers["Cache-Control"] = "no-store"
        with accounts.database.session() as connection:
            citizens = connection.execute("SELECT COUNT(*) FROM accounts WHERE role = 'citizen'").fetchone()[0]
        return {"citizen_accounts": citizens}

    return router
