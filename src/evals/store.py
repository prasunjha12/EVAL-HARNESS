"""SQLite persistence: runs, per-case results, grades, and the response cache.

One connection + one lock, so the thread pool can call in safely. SQLite is
plenty here; do not reach for Postgres until you have a reason.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schemas import CaseResult, Grade, Run

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    target      TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    cost_usd    REAL NOT NULL DEFAULT 0,
    duration_ms REAL NOT NULL DEFAULT 0,
    pass_rate   REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS case_results (
    run_id      TEXT NOT NULL,
    case_id     TEXT NOT NULL,
    repeat      INTEGER NOT NULL,
    output_json TEXT NOT NULL,
    error       TEXT,
    latency_ms  REAL NOT NULL DEFAULT 0,
    cost_usd    REAL NOT NULL DEFAULT 0,
    passed      INTEGER NOT NULL,
    PRIMARY KEY (run_id, case_id, repeat)
);

CREATE TABLE IF NOT EXISTS grades (
    run_id   TEXT NOT NULL,
    case_id  TEXT NOT NULL,
    repeat   INTEGER NOT NULL,
    grader   TEXT NOT NULL,
    passed   INTEGER NOT NULL,
    score    REAL NOT NULL DEFAULT 0,
    reason   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, case_id, repeat, grader)
);

CREATE TABLE IF NOT EXISTS cache (
    key         TEXT PRIMARY KEY,
    output_json TEXT NOT NULL,
    latency_ms  REAL NOT NULL DEFAULT 0,
    cost_usd    REAL NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path = "runs/evals.db") -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---------------------------------------------------------------- cache

    def get_cache(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT output_json, latency_ms, cost_usd FROM cache WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        return {
            "output": json.loads(row["output_json"]),
            "latency_ms": row["latency_ms"],
            "cost_usd": row["cost_usd"],
        }

    def put_cache(self, key: str, output: dict, latency_ms: float, cost_usd: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO cache (key, output_json, latency_ms, cost_usd, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (key, json.dumps(output, default=str), latency_ms, cost_usd, _now()),
            )
            self._conn.commit()

    # ----------------------------------------------------------------- runs

    def save_run(self, run: Run) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO runs "
                "(run_id, target, config_hash, created_at, cost_usd, duration_ms, pass_rate) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run.run_id, run.target, run.config_hash, run.created_at,
                 run.cost_usd, run.duration_ms, run.pass_rate),
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO case_results "
                "(run_id, case_id, repeat, output_json, error, latency_ms, cost_usd, passed) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (run.run_id, r.case_id, r.repeat, json.dumps(r.output, default=str),
                     r.error, r.latency_ms, r.cost_usd, int(r.passed))
                    for r in run.results
                ],
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO grades "
                "(run_id, case_id, repeat, grader, passed, score, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (run.run_id, r.case_id, r.repeat, g.grader, int(g.passed), g.score, g.reason)
                    for r in run.results
                    for g in r.grades
                ],
            )
            self._conn.commit()

    def load_run(self, run_id: str) -> Run:
        with self._lock:
            head = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if head is None:
                raise KeyError(f"no such run: {run_id}")
            result_rows = self._conn.execute(
                "SELECT * FROM case_results WHERE run_id = ? ORDER BY rowid", (run_id,)
            ).fetchall()
            grade_rows = self._conn.execute(
                "SELECT * FROM grades WHERE run_id = ? ORDER BY rowid", (run_id,)
            ).fetchall()

        grades: dict[tuple[str, int], list[Grade]] = {}
        for g in grade_rows:
            grades.setdefault((g["case_id"], g["repeat"]), []).append(
                Grade(grader=g["grader"], passed=bool(g["passed"]), score=g["score"], reason=g["reason"])
            )

        results = [
            CaseResult(
                case_id=r["case_id"],
                output=json.loads(r["output_json"]),
                grades=grades.get((r["case_id"], r["repeat"]), []),
                latency_ms=r["latency_ms"],
                cost_usd=r["cost_usd"],
                error=r["error"],
                repeat=r["repeat"],
            )
            for r in result_rows
        ]

        return Run(
            run_id=head["run_id"],
            target=head["target"],
            config_hash=head["config_hash"],
            created_at=head["created_at"],
            results=results,
            cost_usd=head["cost_usd"],
            duration_ms=head["duration_ms"],
        )

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT run_id, target, config_hash, created_at, pass_rate, cost_usd, duration_ms "
                "FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
