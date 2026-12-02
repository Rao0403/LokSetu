"""Manage an isolated, loopback-only LokSetu demonstration."""

import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from uuid import uuid4

from dotenv import dotenv_values

from smoke_connected_journey import API_URL, ROOT, UI_URL, wait_for_server


DATABASES = ("citizen.sqlite3", "departments.sqlite3")
PROFILE = ROOT / "backend" / ".data" / "local-demo"
OFFICER = "demo-officer"
REPLAY_URL = UI_URL + "/#recorded-replay"


def private_json(path, payload):
    temporary = path.with_name(path.name + "." + uuid4().hex + ".new")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as written:
        json.dump(payload, written)
    temporary.replace(path)


class DemoProfile:
    def __init__(self, root):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    @contextmanager
    def lock(self):
        with (self.root / "operator.lock").open("a+b") as handle:
            if not handle.seek(0, 2):
                handle.write(b"L")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("The local demo is active. Stop it before changing its data.") from None
            yield

    def generation(self, area, ident):
        if re.fullmatch(r"[0-9a-f]{32}", ident) is None:
            raise ValueError("Use a valid demo generation or backup ID.")
        path = self.root / area / ident
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("The demo data path escapes its private root.")
        return path

    def current(self):
        pointer = self.root / "active.json"
        if not pointer.exists():
            return self.reset()
        active = self.generation("runs", json.loads(pointer.read_text(encoding="utf-8"))["id"])
        if not active.is_dir():
            raise RuntimeError("The selected demo generation is missing. Restore a backup or reset.")
        return active

    def reset(self):
        generation = self.generation("runs", uuid4().hex)
        generation.parent.mkdir(exist_ok=True, mode=0o700)
        generation.mkdir(mode=0o700)
        private_json(generation / "operator.json", {"token": token_urlsafe(32), "password": token_urlsafe(20)})
        private_json(self.root / "active.json", {"id": generation.name})
        return generation

    def backup(self):
        destination = self.generation("backups", uuid4().hex)
        self.copy(self.current(), destination)
        private_json(destination / "complete.json", {"format": 1})
        return destination.name

    def restore(self, backup_id):
        source = self.generation("backups", backup_id)
        marker = source / "complete.json"
        if not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")) != {"format": 1}:
            raise RuntimeError("This demo backup is missing or incomplete.")
        destination = self.generation("runs", uuid4().hex)
        self.copy(source, destination)
        # Rebuild derived search data and require fresh sign-in after restoring a snapshot.
        with closing(sqlite3.connect(destination / DATABASES[0])) as connection, connection:
            for table in ("query_evidence_indexes", "query_index_builds", "account_sessions"):
                if connection.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                    connection.execute(f"DELETE FROM {table}")
        private_json(self.root / "active.json", {"id": destination.name})
        return destination

    @staticmethod
    def copy(source, destination):
        if not all((source / name).is_file() and not (source / name).is_symlink() for name in DATABASES):
            raise RuntimeError("Start the demo once before backing up its two databases.")
        destination.parent.mkdir(exist_ok=True, mode=0o700)
        destination.mkdir(mode=0o700)
        for name in DATABASES:
            with closing(sqlite3.connect((source / name).as_uri() + "?mode=ro", uri=True)) as original:
                with closing(sqlite3.connect(destination / name)) as copied:
                    original.backup(copied)
                    if copied.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise RuntimeError("Demo backup failed its SQLite integrity check.")
        private_json(destination / "operator.json", json.loads((source / "operator.json").read_text(encoding="utf-8")))
        assets = source / "source-snapshots"
        if assets.is_dir() and not assets.is_symlink():
            (destination / assets.name).mkdir(mode=0o700)
            for asset in assets.iterdir():
                if asset.is_file() and not asset.is_symlink() and re.fullmatch(r"[a-f0-9]{64}\.(?:pdf|txt|html)", asset.name):
                    shutil.copyfile(asset, destination / assets.name / asset.name)


def environment(generation, *, live=False):
    key = (os.environ.get("OPENAI_API_KEY") or dotenv_values(ROOT / ".env").get("OPENAI_API_KEY")) if live else ""
    if live and not key:
        raise RuntimeError("Configure OPENAI_API_KEY first or start the offline demo.")
    operator = json.loads((generation / "operator.json").read_text(encoding="utf-8"))
    return {**os.environ, "OPENAI_API_KEY": key,
            "LOKSETU_DB_PATH": str(generation / DATABASES[0]), "LOKSETU_SANDBOX_DB_PATH": str(generation / DATABASES[1]),
            "LOKSETU_SANDBOX_TOKEN": operator["token"], "LOKSETU_SANDBOX_PORT": "8011",
            "LOKSETU_SOURCE_SNAPSHOT_DIR": str(generation / "source-snapshots"), "LOKSETU_SOURCE_S3_BUCKET": "",
            "LOKSETU_EVIDENCE_QDRANT_PATH": str(generation / "evidence-qdrant"), "LOKSETU_EVIDENCE_QDRANT_URL": "",
            "LOKSETU_QDRANT_API_KEY": "", "LOKSETU_ADMIN_TOKEN": "",
            "LOKSETU_CATALOG_PATH": str(ROOT / "data" / "curated" / "services.json"),
            "LOKSETU_EVIDENCE_REGISTRY": str(ROOT / "data" / "sources" / "evidence_registry.json"),
            "LOKSETU_RUNTIME_MODE": "deterministic", "LOKSETU_USE_QDRANT": "false",
            "LOKSETU_BACKGROUND_INDEX": str(int(live)), "LOKSETU_VOICE": str(int(live)), "LOKSETU_LIVE_SEARCH": str(int(live)),
            "VITE_API_BASE_URL": API_URL, "VITE_LOCAL_DEMO": "1"}


def create_officer(generation):
    sys.path.insert(0, str(ROOT / "backend"))
    from app.core.accounts import Accounts, Credentials
    from app.db.sqlite import LokSetuStore

    database = LokSetuStore(generation / DATABASES[0])
    accounts = Accounts(database)
    with database.session() as connection:
        exists = connection.execute("SELECT role FROM accounts WHERE username=?", (OFFICER,)).fetchone()
    if exists:
        if exists["role"] != "admin":
            raise RuntimeError("The demo officer account is invalid. Restore a backup or reset.")
        return
    password = json.loads((generation / "operator.json").read_text(encoding="utf-8"))["password"]
    accounts.register(Credentials(username=OFFICER, password=password), role="admin")


def server_commands():
    uvicorn = [sys.executable, "-m", "uvicorn", "--no-access-log"]
    return {
        8011: uvicorn + ["app.integrations.department_sandbox:local_department_app", "--factory", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8011"],
        8000: uvicorn + ["app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8000"],
        5173: ["node", "frontend/node_modules/vite/bin/vite.js", "frontend", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
    }


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def start(generation, *, live=False, replay_only=False):
    commands = server_commands()
    if replay_only:
        commands = {5173: commands[5173]}
    if not (ROOT / "frontend/node_modules/vite/bin/vite.js").exists():
        raise RuntimeError("Install frontend dependencies with npm ci --prefix frontend.")
    for port in commands:
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError:
                raise RuntimeError(f"Port {port} is in use. Stop the existing server and retry.") from None
    env = environment(generation, live=live)
    if not replay_only:
        create_officer(generation)
    processes = {}
    with (generation / "servers.log").open("a", encoding="utf-8") as log:
        def launch(port):
            processes[port] = subprocess.Popen(commands[port], cwd=ROOT, env=env, stdout=log, stderr=log,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        try:
            for port in commands:
                launch(port)
            wait_for_server(UI_URL, [processes[5173]])
            if not replay_only:
                wait_for_server(API_URL + "/health", [processes[8000]])
            print(f"Recorded replay: {REPLAY_URL}" if replay_only else f"Local demo: {UI_URL}\nRecorded replay: {REPLAY_URL}", flush=True)
            print("Press Ctrl+C to stop. Logs:", generation / "servers.log", flush=True)
            attempts = {}
            while processes[5173].poll() is None:
                for port in commands.keys() - {5173}:
                    if processes[port].poll() is None:
                        continue
                    count = attempts.get(port, 0)
                    if count < 2:
                        attempts[port] = count + 1
                        print(f"Local process on port {port} exited. Restarting with the saved data.", flush=True)
                        launch(port)
                    elif count == 2:
                        attempts[port] = 3
                        print(f"Local process on port {port} could not restart. The frontend and recorded replay remain available.", flush=True)
                time.sleep(0.5)
            raise RuntimeError("The frontend exited. Check servers.log.")
        except KeyboardInterrupt:
            return
        finally:
            for process in reversed(list(processes.values())):
                stop(process)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start_command = commands.add_parser("start")
    mode = start_command.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--replay-only", action="store_true")
    for command in ("status", "officer", "reset", "backup"):
        commands.add_parser(command)
    commands.add_parser("restore").add_argument("backup")
    args = parser.parse_args()
    if not PROFILE.resolve().is_relative_to(ROOT.resolve()):
        raise SystemExit("The demo profile must stay within this checkout.")
    try:
        if args.command == "status":
            try:
                with urlopen(API_URL + "/ready", timeout=5) as response:
                    print(json.dumps(json.load(response), indent=2))
            except HTTPError as exc:
                if exc.code != 503:
                    raise
                with exc:
                    print(json.dumps(json.load(exc), indent=2))
                raise SystemExit(1) from None
            return
        profile = DemoProfile(PROFILE)
        if args.command == "officer":
            pointer = profile.root / "active.json"
            active = profile.generation("runs", json.loads(pointer.read_text(encoding="utf-8"))["id"])
            print("Username:", OFFICER)
            print("Password:", json.loads((active / "operator.json").read_text(encoding="utf-8"))["password"])
            return
        with profile.lock():
            if args.command == "reset":
                print("New fictional demo generation:", profile.reset().name)
            elif args.command == "backup":
                print("Demo backup ID:", profile.backup())
            elif args.command == "restore":
                print("Restored demo generation:", profile.restore(args.backup).name)
            else:
                start(profile.current(), live=args.live, replay_only=args.replay_only)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, URLError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
