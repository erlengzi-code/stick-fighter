"""Recompute a finished Arena replay from its accepted action plans.

Run: python -m arena.events.verify path/to/replay.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from arena.actions.executor import simulate_window
from arena.actions.schema import ActionPlan
from arena.adapters.stick_fighter import StickFighterAdapter


def verify_replay(replay: dict) -> bool:
    """Return whether the recorded frames and winner match a fresh simulation."""
    try:
        config = replay["config"]
        settings = replay.get("simulation") or {}
        tick_rate = float(settings.get("tick_rate", 20.0))
        window_ticks = int(settings.get("decision_window_ticks", 3))
        width = float(settings.get("width", 800.0))
        height = float(settings.get("height", 400.0))
        if tick_rate <= 0 or window_ticks <= 0:
            return False

        adapter = StickFighterAdapter(config["match_id"], width, height, ruleset_version=int(settings.get("ruleset_version", 1)))
        adapter.reset(config.get("seed", 0))
        decisions = replay["decisions"]
        recorded_frames = replay["frames"]
        if len(decisions) % 2:
            return False

        offset = 0
        for i in range(0, len(decisions), 2):
            a, b = decisions[i:i + 2]
            if (a["side"], b["side"]) != ("p1", "p2"):
                return False
            if a["tick"] != b["tick"] or a["tick"] != adapter.tick:
                return False
            plans = (ActionPlan.model_validate(a["plan"]), ActionPlan.model_validate(b["plan"]))
            frames = simulate_window(adapter, *plans, 1.0 / tick_rate, window_ticks)
            recorded_window = recorded_frames[offset:offset + len(frames)]
            if len(recorded_window) != len(frames):
                return False
            for recorded, actual in zip(recorded_window, frames):
                # Replays recorded before the two new ultimates have no resource fields.
                # Compare every field that was actually recorded, including events and HP.
                if "subframes" not in recorded:
                    actual.pop("subframes", None)
                    actual.pop("events", None)
                    recorded.pop("events", None)
                for side in ("p1", "p2"):
                    if "ultimate_uses_left" not in recorded[side]:
                        actual[side].pop("ultimate_uses_left", None)
                        actual[side].pop("ultimate_cooldown", None)
                if recorded != actual:
                    return False
            offset += len(frames)

        if offset != len(recorded_frames):
            return False
        result = replay["result"]
        recomputed = adapter.result(result["end_reason"])
        return result["winner"] == recomputed.winner and adapter.tick == len(recorded_frames)
    except (KeyError, TypeError, ValueError, IndexError):
        return False


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m arena.events.verify REPLAY.json")
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    ok = verify_replay(data)
    print("PASS: replay matches simulation" if ok else "FAIL: replay mismatch")
    raise SystemExit(0 if ok else 1)
