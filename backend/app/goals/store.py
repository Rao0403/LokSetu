from __future__ import annotations

import json
from uuid import uuid4

from app.cases.store import CaseConflict, CaseNotFound
from app.db.sqlite import utc_now


class GoalStore:
    def __init__(self, database):
        self.database = database
        with database.session() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS citizen_goals (
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS citizen_goal_owner ON citizen_goals(owner_id);
                CREATE INDEX IF NOT EXISTS citizen_goal_state ON citizen_goals(state);
            """)

    def create(self, owner, description, candidates, tasks, mode, notice):
        with self.database.session() as conn:
            return self.create_in(conn, owner, description, candidates, tasks, mode, notice)

    def create_in(self, conn, owner, description, candidates, tasks, mode, notice):
        goal = {"id": "goal-" + uuid4().hex, "description": description, "state": "active", "revision": 1,
                "updated_at": utc_now(), "candidates": candidates, "tasks": tasks, "planning_mode": mode,
                "discovery_notice": notice, "events": []}
        self.write_in(conn, owner, goal, initial=True)
        return goal

    def write_in(self, conn, owner, goal, *, initial=False):
        payload = json.dumps(goal, ensure_ascii=False)
        if initial:
            conn.execute("INSERT INTO citizen_goals VALUES (?, ?, ?, ?)", (goal["id"], owner.id, goal["state"], payload))
        else:
            conn.execute("UPDATE citizen_goals SET state = ?, payload = ? WHERE id = ? AND owner_id = ?",
                         (goal["state"], payload, goal["id"], owner.id))

    @staticmethod
    def _read(conn, owner, goal_id):
        row = conn.execute("SELECT payload FROM citizen_goals WHERE id = ? AND owner_id = ?", (goal_id, owner.id)).fetchone()
        if not row:
            raise CaseNotFound("Goal not found")
        return json.loads(row["payload"])

    def list(self, owner):
        with self.database.session() as conn:
            rows = conn.execute("SELECT payload FROM citizen_goals WHERE owner_id = ? ORDER BY rowid DESC", (owner.id,)).fetchall()
        return [{key: goal[key] for key in ("id", "description", "state", "revision", "updated_at")}
                for row in rows if (goal := json.loads(row["payload"]))]

    def active(self, after):
        with self.database.session() as conn:
            return [dict(row) for row in conn.execute("""SELECT rowid, id, owner_id FROM citizen_goals
                WHERE state = 'active' AND rowid > ? ORDER BY rowid LIMIT 50""", (after,))]

    def mutate(self, owner, goal_id, apply, *, revision=None, event=None):
        with self.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            goal = self._read(conn, owner, goal_id)
            if revision is not None and goal["revision"] != revision:
                raise CaseConflict("This goal changed. Refresh it before continuing.")
            previous = json.dumps(goal, ensure_ascii=False)
            old_states = {task["key"]: task["status"] for task in goal["tasks"]}
            apply(conn, goal)
            if previous == json.dumps(goal, ensure_ascii=False):
                return goal
            goal["revision"] += 1
            goal["updated_at"] = utc_now()
            changes = [{"key": task["key"], "status": task["status"]} for task in goal["tasks"]
                       if task["status"] != old_states.get(task["key"])]
            goal["events"] = (goal["events"] + [{"kind": event or "tasks_updated", "at": goal["updated_at"],
                                                   "revision": goal["revision"], "changes": changes}])[-100:]
            self.write_in(conn, owner, goal)
            return goal

    def refresh(self, owner, goal_id, advance):
        # Preview with a deferred read transaction. Only an actual state change needs a write lock.
        with self.database.session() as conn:
            conn.execute("BEGIN")
            goal = self._read(conn, owner, goal_id)
            previous = json.dumps(goal, ensure_ascii=False)
            advance(conn, goal)
            if previous == json.dumps(goal, ensure_ascii=False):
                return goal
        # Re-evaluate under the write lock so a concurrent pause, deletion or case update wins.
        return self.mutate(owner, goal_id, advance)
