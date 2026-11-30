"""ObservationBuilder — converts the authoritative GameSnapshot into the
per-side, permission-filtered views the models receive (design doc section 5).

A and B always derive from the SAME snapshot; only the self/opponent swap.
The opponent never sees precise internal recovery/cooldown or the opponent's
unexecuted action plan.
"""

from __future__ import annotations

import math

from game_engine.actions import ATTACK_DATA, HADOUKEN_DATA
from arena.schemas import CombatEvent, GameSnapshot

_SCHEMA_VERSION = "1.0"


def _attack_data(attack: str | None):
    if attack is None:
        return None
    if attack == "hadouken":
        return HADOUKEN_DATA
    return ATTACK_DATA.get(attack)


def _attack_phase(snap, tick_rate: float) -> tuple[str | None, int | None]:
    """Return (phase, remaining_recovery_ticks) or (None, None) if unknown."""
    if snap.state != "attack" or snap.current_attack is None:
        return None, None
    data = _attack_data(snap.current_attack)
    if data is None:
        return None, None
    frame = snap.attack_frame  # in 60fps frames
    total = data.startup + data.active + data.recovery
    if frame < data.startup:
        phase = "startup"
    elif frame < data.startup + data.active:
        phase = "active"
    else:
        phase = "recovery"
    remaining_frames = max(0.0, total - frame)
    remaining_ticks = int(math.ceil(remaining_frames / 60.0 * tick_rate))
    return phase, remaining_ticks


def _positioning(snap, stage_width: float) -> dict:
    # Match GameEngine stage bounds and 40px fighter width. A 90px wall
    # distance is close enough that retreating stops creating space.
    left_edge = stage_width * 0.05 + 20.0
    right_edge = stage_width * 0.95 - 20.0
    left_distance = max(0.0, snap.x - left_edge)
    right_distance = max(0.0, right_edge - snap.x)
    wall_distance = min(left_distance, right_distance)
    cornered = wall_distance <= 90.0
    wall_side = "left" if left_distance <= right_distance else "right"
    return {
        "cornered": cornered,
        "wall_side": wall_side if cornered else None,
        "wall_distance": round(wall_distance, 1),
        "escape_direction": "toward" if cornered else None,
    }


def _self_view(snap, tick_rate: float, stage_width: float) -> dict:
    phase, remaining_recovery = _attack_phase(snap, tick_rate)
    stun_remaining = int(math.ceil(snap.stun_frames / 60.0 * tick_rate)) if snap.stun_frames > 0 else 0
    return {
        "hp": round(snap.hp, 2),
        "position": {"x": round(snap.x, 1), "y": round(snap.y, 1)},
        "facing": "right" if snap.facing == 1 else "left",
        "toward_direction": "right" if snap.facing == 1 else "left",
        "back_direction": "left" if snap.facing == 1 else "right",
        "grounded": snap.grounded,
        "state": snap.state,
        "positioning": _positioning(snap, stage_width),
        "current_attack": snap.current_attack,
        "attack_phase": phase,
        "remaining_recovery_ticks": remaining_recovery,
        "stun_remaining_ticks": stun_remaining,
        "hadouken_ready": snap.grounded and snap.hadouken_cooldown <= 0 and snap.hadouken_uses_left > 0,
        "hadouken_cooldown_ticks": int(math.ceil(snap.hadouken_cooldown * tick_rate)),
        "hadouken_uses_left": snap.hadouken_uses_left,
        "ultimate_uses_left": snap.ultimate_uses_left,
        "ultimate_cooldown_ticks": int(math.ceil(snap.ultimate_cooldown * tick_rate)),
        "ultimate_ready": snap.grounded and snap.ultimate_uses_left > 0 and snap.ultimate_cooldown <= 0 and snap.state in ("idle", "walk", "crouch"),
        "dash_cooldown_ticks": int(math.ceil(snap.dash_cooldown * tick_rate)),
        "parry_ready": snap.grounded and snap.parry_cooldown <= 0 and snap.state in ("idle", "walk", "crouch"),
        "parry_cooldown_ticks": int(math.ceil(snap.parry_cooldown * tick_rate)),
    }


def _opponent_visible_view(snap, tick_rate: float) -> dict:
    state = snap.state
    if state in ("walk", "attack", "crouch", "jump", "hitstun", "blockstun", "parry", "parried", "knockdown", "getup"):
        visible_action = state
    else:
        visible_action = "idle"
    phase, _ = _attack_phase(snap, tick_rate)
    data = _attack_data(snap.current_attack)
    attack_height = data.type if data is not None else None
    return {
        "hp": round(snap.hp, 2),
        "position": {"x": round(snap.x, 1), "y": round(snap.y, 1)},
        "facing": "right" if snap.facing == 1 else "left",
        "visible_action": visible_action,
        "current_attack": snap.current_attack,
        "attack_phase": phase,
        "attack_height": attack_height,
    }


def _relative(self_snap, opp_snap) -> dict:
    dx = opp_snap.x - self_snap.x
    dy = opp_snap.y - self_snap.y
    return {
        "dx": round(dx, 1),
        "dy": round(dy, 1),
        "distance": round(math.hypot(dx, dy), 1),
        "opponent_direction": "right" if dx > 0 else "left",
    }


class ObservationBuilder:
    def __init__(self, tick_rate: float, recent_events_n: int = 12, stage_width: float = 800.0) -> None:
        self.tick_rate = tick_rate
        self.recent_events_n = recent_events_n
        self.stage_width = stage_width

    def _match_block(self, snapshot: GameSnapshot) -> dict:
        return {
            "match_id": snapshot.match_id,
            "round": snapshot.round,
            "tick": snapshot.tick,
            "remaining_ticks": snapshot.remaining_ticks,
        }

    def _events_for(self, events: list[CombatEvent], side: str) -> list[dict]:
        """Only events this side can see or experienced (design doc 5.2)."""
        visible = [e for e in events if e.actor == side or e.target == side]
        return [e.model_dump() for e in visible[-self.recent_events_n:]]

    def build_action_view(
        self,
        snapshot: GameSnapshot,
        side: str,  # "p1" | "p2"
        events: list[CombatEvent],
        tactic: dict | None,
        memory_summary: str,
    ) -> dict:
        self_snap = snapshot.p1 if side == "p1" else snapshot.p2
        opp_snap = snapshot.p2 if side == "p1" else snapshot.p1
        return {
            "schema_version": _SCHEMA_VERSION,
            "match": self._match_block(snapshot),
            "self": _self_view(self_snap, self.tick_rate, self.stage_width),
            "opponent": _opponent_visible_view(opp_snap, self.tick_rate),
            "relative": _relative(self_snap, opp_snap),
            "projectiles": [p.model_dump() for p in snapshot.projectiles],
            "recent_events": self._events_for(events, side),
            "tactic": tactic,
            "memory_summary": memory_summary,
        }

    def build_tactical_view(
        self,
        snapshot: GameSnapshot,
        side: str,
        events: list[CombatEvent],
        battle_summary: dict,
        old_tactic: dict | None,
        memory: dict | None,
    ) -> dict:
        self_snap = snapshot.p1 if side == "p1" else snapshot.p2
        opp_snap = snapshot.p2 if side == "p1" else snapshot.p1
        return {
            "schema_version": _SCHEMA_VERSION,
            "match": self._match_block(snapshot),
            "self": {
                "hp": round(self_snap.hp, 2),
                "position": {"x": round(self_snap.x, 1), "y": round(self_snap.y, 1)},
                "facing": "right" if self_snap.facing == 1 else "left",
                "state": self_snap.state,
                "positioning": _positioning(self_snap, self.stage_width),
            },
            "opponent": _opponent_visible_view(opp_snap, self.tick_rate),
            "relative": _relative(self_snap, opp_snap),
            "recent_events": self._events_for(events, side),
            "battle_summary": battle_summary,
            "old_tactic": old_tactic,
            "memory": memory,
        }
