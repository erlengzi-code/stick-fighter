"""Stats — computed per-side match metrics (design doc section 13).

Only counts what actually happened; never guesses. Rates with a zero
denominator are reported as `None` (N/A), never fabricated.
"""

from __future__ import annotations

from arena.schemas import CombatEvent


def _side_template() -> dict:
    return {
        "damage_dealt": 0.0,
        "damage_taken": 0.0,
        "attacks_started": 0,
        "attacks_landed": 0,
        "attacks_blocked": 0,
        "attacks_missed": 0,
        "blocks": 0,
        "hits_taken": 0,
        "kos": 0,
        "decisions_submitted": 0,
        "invalid_plans": 0,
        "timeouts": 0,
        "tactic_refreshes": 0,
        "model_action_attempts": 0,
        "model_tactic_attempts": 0,
    }


class Stats:
    def __init__(self) -> None:
        self.per_side: dict[str, dict] = {"p1": _side_template(), "p2": _side_template()}

    # ── Event ingestion ───────────────────────────────────────
    def record_event(self, e: CombatEvent) -> None:
        s = self.per_side
        if e.type == "attack_hit" and e.actor in s and e.damage is not None:
            s[e.actor]["damage_dealt"] += e.damage
            s[e.actor]["attacks_landed"] += 1
            if e.target in s:
                s[e.target]["damage_taken"] += e.damage
                s[e.target]["hits_taken"] += 1
        elif e.type == "attack_started" and e.actor in s:
            s[e.actor]["attacks_started"] += 1
        elif e.type == "attack_blocked":
            if e.actor in s:
                s[e.actor]["attacks_blocked"] += 1
            if e.target in s:
                s[e.target]["blocks"] += 1
        elif e.type == "attack_miss" and e.actor in s:
            s[e.actor]["attacks_missed"] += 1
        elif e.type == "ko" and e.target in s:
            winner = "p1" if e.target == "p2" else "p2"
            s[winner]["kos"] += 1

    # ── Decision accounting (fed by orchestrator) ─────────────
    def record_decision(self, side: str, ok: bool) -> None:
        if side in self.per_side:
            self.per_side[side]["decisions_submitted"] += 1
            if not ok:
                self.per_side[side]["invalid_plans"] += 1

    def record_timeout(self, side: str) -> None:
        if side in self.per_side:
            self.per_side[side]["timeouts"] += 1

    def record_tactic_refresh(self, side: str) -> None:
        if side in self.per_side:
            self.per_side[side]["tactic_refreshes"] += 1

    def record_model_attempt(self, side: str, phase: str) -> None:
        if side in self.per_side and phase in ("action", "tactic"):
            self.per_side[side][f"model_{phase}_attempts"] += 1

    # ── Views ─────────────────────────────────────────────────
    def battle_summary(self, side: str) -> dict:
        opp = "p2" if side == "p1" else "p1"
        me, them = self.per_side[side], self.per_side[opp]
        return {
            "self_hits": me["attacks_landed"],
            "opponent_hits": them["attacks_landed"],
            "self_damage_dealt": round(me["damage_dealt"], 2),
            "self_damage_taken": round(me["damage_taken"], 2),
        }

    def final(self) -> dict:
        out: dict[str, dict] = {}
        for side, s in self.per_side.items():
            started, landed, decisions = s["attacks_started"], s["attacks_landed"], s["decisions_submitted"]
            out[side] = {
                **s,
                "model_total_attempts": s["model_action_attempts"] + s["model_tactic_attempts"],
                "attack_start_rate": round(started / decisions, 4) if decisions else None,
                "attack_hit_rate": round(landed / started, 4) if started else None,
                "invalid_plan_rate": round(s["invalid_plans"] / decisions, 4) if decisions else None,
            }
        return out
