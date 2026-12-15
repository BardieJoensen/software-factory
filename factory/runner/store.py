"""The runs table in SQLite. A row is written when a run starts and updated when it ends."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue INTEGER NOT NULL,
    branch TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    question TEXT,
    reason TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    cost_usd REAL,
    turns INTEGER,
    commit_sha TEXT,
    agent_pid INTEGER
)
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def as_run(row: sqlite3.Row) -> dict[str, Any]:
    run = dict(row)
    run["commit"] = run.pop("commit_sha")  # COMMIT is an SQL word, so the column has another name
    run.pop("agent_pid", None)  # the runner's own business
    return run


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute(SCHEMA)
            columns = [row["name"] for row in db.execute("PRAGMA table_info(runs)")]
            if "agent_pid" not in columns:  # a database from before the column existed
                db.execute("ALTER TABLE runs ADD COLUMN agent_pid INTEGER")

    def _connect(self) -> sqlite3.Connection:
        # One connection per call: the HTTP threads and the worker thread never share one.
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _one(self, sql: str, *args: Any) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(sql, args).fetchone()
        return as_run(row) if row else None

    def start_run(self, issue: int, branch: str, title: str) -> int:
        sql = "INSERT INTO runs (issue, branch, title, status, started_at) VALUES (?, ?, ?, ?, ?)"
        with closing(self._connect()) as db, db:
            return db.execute(sql, (issue, branch, title, "running", now())).lastrowid

    def finish_run(
        self,
        run_id: int,
        status: str,
        *,
        summary: str | None = None,
        question: str | None = None,
        reason: str | None = None,
        cost_usd: float | None = None,
        turns: int | None = None,
        commit: str | None = None,
    ) -> None:
        sql = """UPDATE runs SET status = ?, summary = ?, question = ?, reason = ?,
                 ended_at = ?, cost_usd = ?, turns = ?, commit_sha = ? WHERE run_id = ?"""
        values = (status, summary, question, reason, now(), cost_usd, turns, commit, run_id)
        with closing(self._connect()) as db, db:
            db.execute(sql, values)

    def set_agent_pid(self, run_id: int, pid: int) -> None:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE runs SET agent_pid = ? WHERE run_id = ?", (pid, run_id))

    def running_agent_pids(self) -> list[int]:
        """The agents of runs still marked running: at start-up, left by a dead runner."""
        sql = "SELECT agent_pid FROM runs WHERE status = 'running' AND agent_pid IS NOT NULL"
        with closing(self._connect()) as db:
            return [row["agent_pid"] for row in db.execute(sql).fetchall()]

    def running(self) -> dict[str, Any] | None:
        return self._one("SELECT * FROM runs WHERE status = 'running' ORDER BY run_id LIMIT 1")

    def latest(self, issue: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM runs WHERE issue = ? ORDER BY run_id DESC LIMIT 1", issue)

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT ?", (limit,))
            return [as_run(row) for row in rows.fetchall()]

    def interrupt_running(self) -> None:
        """At start-up: a run still marked running died with the last runner."""
        sql = "UPDATE runs SET status = 'stuck', reason = ?, ended_at = ? WHERE status = 'running'"
        with closing(self._connect()) as db, db:
            db.execute(sql, ("the runner restarted during the run", now()))
