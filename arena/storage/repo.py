"""ArenaRepo — SQLite store for match metadata, results and events.

Single-instance first version: running matches live in memory; finished
matches, results, and key events land in SQLite. Large replay frames stay as
local files under `replays/` (never in a relational table).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from arena.schemas import MatchConfig, MatchResult


class ArenaRepo:
    def __init__(self, db_path: str | Path = "arena.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS arena_matches (
                    match_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    competitor_a TEXT,
                    competitor_b TEXT,
                    seed INTEGER,
                    engine_commit TEXT,
                    winner TEXT,
                    end_reason TEXT,
                    stats TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    finished_at TEXT
                );
                CREATE TABLE IF NOT EXISTS arena_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT NOT NULL,
                    tick INTEGER,
                    type TEXT,
                    actor TEXT,
                    target TEXT,
                    damage REAL,
                    attack TEXT,
                    reason TEXT,
                    inferred INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_events_match_tick
                    ON arena_events(match_id, tick);
                """
            )
            self._conn.commit()

    # ── Matches ───────────────────────────────────────────────
    def insert_match(self, config: MatchConfig) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO arena_matches "
                "(match_id, status, competitor_a, competitor_b, seed, engine_commit) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (config.match_id, "CREATED", config.competitor_a.model_id,
                 config.competitor_b.model_id, config.seed, config.engine_commit),
            )
            self._conn.commit()

    def set_status(self, match_id: str, status: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE arena_matches SET status = ? WHERE match_id = ?",
                (status, match_id),
            )
            self._conn.commit()

    def finalize_match(self, match_id: str, result: MatchResult) -> None:
        status = {"ko": "FINISHED", "timeout": "FINISHED",
                  "cancelled": "CANCELLED", "error": "FAILED"}.get(result.end_reason, "FINISHED")
        with self._lock:
            self._conn.execute(
                "UPDATE arena_matches SET status = ?, winner = ?, end_reason = ?, "
                "stats = ?, finished_at = datetime('now') WHERE match_id = ?",
                (status, result.winner, result.end_reason,
                 json.dumps(result.stats, ensure_ascii=False), match_id),
            )
            self._conn.commit()

    def get_match(self, match_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM arena_matches WHERE match_id = ?", (match_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_matches(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM arena_matches ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Events ────────────────────────────────────────────────
    def insert_events(self, match_id: str, events: list[dict]) -> None:
        with self._lock:
            self._conn.executemany(
                "INSERT INTO arena_events "
                "(match_id, tick, type, actor, target, damage, attack, reason, inferred) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (match_id, e.get("tick"), e.get("type"), e.get("actor"), e.get("target"),
                     e.get("damage"), e.get("attack"), e.get("reason"), int(bool(e.get("inferred"))))
                    for e in events
                ],
            )
            self._conn.commit()

    def get_events(self, match_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM arena_events WHERE match_id = ? ORDER BY id", (match_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
