"""ActionValidator — semantic whitelist rules (design doc section 7.1).

Structural validation (unknown keys, types) is done by Pydantic. This class
enforces the game-level whitelist: legal held inputs, no left+right conflict,
at most one attack press per segment, and tick budget.
"""

from __future__ import annotations

from pydantic import ValidationError as PydanticValidationError

from arena.actions.schema import ActionPlan, ActionSegment

# Held inputs verified against the Python engine (game_engine/fighter.py).
# `up` is intentionally excluded — it has no effect in the authoritative engine.
# `back`/`toward` are semantic directions (resolved to left/right per facing in
# the adapter), so models don't have to reason about absolute left/right.
HOLD_WHITELIST: frozenset[str] = frozenset({"left", "right", "down", "back", "toward"})

# Edge-triggered attacks exposed to new LLM matches. The engine keeps the full
# move set for historical replays and the manual testbed; this smaller set gives
# each selectable normal a distinct job.
ATTACK_PRESS: frozenset[str] = frozenset({
    "lightPunch", "heavyPunch", "mediumKick",
    "uppercut", "sweep", "shadowRush", "guardBreak",
})
SPECIAL_PRESS: frozenset[str] = frozenset({
    "jump", "somersault", "dashForward", "dashBack", "hadouken", "parry",
})
PRESS_WHITELIST: frozenset[str] = ATTACK_PRESS | SPECIAL_PRESS


class ValidationError(Exception):
    """An action plan violates the protocol whitelist."""


def parse_plan(raw: str | dict) -> ActionPlan:
    """Parse raw LLM output into an ActionPlan; raises ValidationError on bad JSON/structure."""
    try:
        if isinstance(raw, str):
            return ActionPlan.model_validate_json(raw)
        return ActionPlan.model_validate(raw)
    except PydanticValidationError as exc:
        raise ValidationError(f"invalid plan structure: {exc}") from exc


class ActionValidator:
    def __init__(self, window_ticks: int, max_segments: int) -> None:
        self.window_ticks = window_ticks
        self.max_segments = max_segments

    def validate(self, plan: ActionPlan) -> None:
        """Raise ValidationError if the plan breaks any whitelist rule."""
        if plan.schema_version != "1.0":
            raise ValidationError(f"unsupported schema_version {plan.schema_version!r}")

        if len(plan.actions) > self.max_segments:
            raise ValidationError(
                f"too many segments: {len(plan.actions)} > {self.max_segments}"
            )

        total_ticks = 0
        for i, seg in enumerate(plan.actions):
            total_ticks += seg.ticks
            self._validate_segment(seg, i)

        if total_ticks > self.window_ticks:
            raise ValidationError(
                f"total ticks {total_ticks} exceed window {self.window_ticks}"
            )

    def _validate_segment(self, seg: ActionSegment, index: int) -> None:
        # ticks must be a positive integer (Pydantic allows 3.0 -> 3; reject non-int)
        if not isinstance(seg.ticks, int) or seg.ticks <= 0:
            raise ValidationError(f"segment[{index}] ticks must be a positive integer, got {seg.ticks!r}")

        # unknown / duplicated held inputs
        for h in seg.hold:
            if h not in HOLD_WHITELIST:
                raise ValidationError(f"segment[{index}] illegal hold {h!r}")
        if "left" in seg.hold and "right" in seg.hold:
            raise ValidationError(f"segment[{index}] holds left+right together")
        if "back" in seg.hold and "toward" in seg.hold:
            raise ValidationError(f"segment[{index}] holds back+toward together")
        if ("back" in seg.hold or "toward" in seg.hold) and ("left" in seg.hold or "right" in seg.hold):
            raise ValidationError(f"segment[{index}] mixes back/toward with left/right")

        # unknown press
        for p in seg.press:
            if p not in PRESS_WHITELIST:
                raise ValidationError(f"segment[{index}] illegal press {p!r}")

        # at most one normal attack press per segment
        attack_presses = [p for p in seg.press if p in ATTACK_PRESS]
        if len(attack_presses) > 1:
            raise ValidationError(
                f"segment[{index}] has multiple attacks: {attack_presses}"
            )

        # special moves are mutually exclusive with each other and with attacks
        special_presses = [p for p in seg.press if p in SPECIAL_PRESS]
        if len(special_presses) > 1:
            raise ValidationError(
                f"segment[{index}] has multiple specials: {special_presses}"
            )
        if special_presses and attack_presses:
            raise ValidationError(
                f"segment[{index}] mixes special {special_presses} with attack {attack_presses}"
            )


def neutral_plan(snapshot_id: str, window_ticks: int) -> ActionPlan:
    """A single neutral segment filling the whole window (design doc: neutral input)."""
    return ActionPlan(
        snapshot_id=snapshot_id,
        actions=[ActionSegment(hold=[], press=[], ticks=window_ticks)],
        reason="neutral (invalid/timeout)",
    )
