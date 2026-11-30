"""ReplayWriter — accumulates frames/decisions and writes a replay manifest.

Saves the authoritative per-tick frame batch (positions/hp/events) plus the
match config, seed, engine commit, decisions and result, so a replay is
self-contained and replayable across environments (design doc section 9.2).
"""

from __future__ import annotations

import json
from pathlib import Path

from arena.schemas import MatchConfig, MatchResult


class ReplayWriter:
    def __init__(self, match_id: str, directory: str | Path = "replays") -> None:
        self.match_id = match_id
        self.directory = Path(directory)
        self.frames: list[dict] = []
        self.decisions: list[dict] = []
        self.tactics: list[dict] = []
        self.config: dict = {}
        self.result: dict = {}
        self.stats: dict = {}
        self.simulation: dict = {}

    def add_frames(self, frames: list[dict]) -> None:
        self.frames.extend(frames)

    def add_decision(self, side: str, plan: dict, ok: bool, latency_ms: float | None = None, tick: int | None = None, hp: dict | None = None) -> None:
        self.decisions.append({"side": side, "plan": plan, "ok": ok, "latency_ms": latency_ms, "tick": tick, "hp": hp})

    def add_tactic(self, side: str, tick: int, tactic: str, goal: str, reason: str) -> None:
        self.tactics.append({"side": side, "tick": tick, "tactic": tactic, "goal": goal, "reason": reason})

    def finalize(self, match_config: MatchConfig, result: MatchResult, stats: dict) -> dict:
        self.config = match_config.model_dump()
        self.result = result.model_dump()
        self.stats = stats
        return self.to_dict()

    def to_dict(self) -> dict:
        return {
            "match_id": self.match_id,
            "config": self.config,
            "result": self.result,
            "stats": self.stats,
            "simulation": self.simulation,
            "decisions": self.decisions,
            "tactics": self.tactics,
            "frames": self.frames,
        }

    def save(self) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{self.match_id}.json"
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False), encoding="utf-8")
        return path
