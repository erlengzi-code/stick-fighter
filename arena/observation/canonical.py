"""Canonical-frame normalization for the LLM observation/action round-trip.

The engine is left/right symmetric (verified), but an LLM reasons asymmetrically
about signed directions — "left"/negative-dx vs "right"/positive-dx. A model with
a "prefers to move right" prior plays aggressive when it is p1 (opponent on the
right = moving right is "toward") but retreats as p2 (moving right is "away"),
which makes the left side win systematically even with the same model on both.

This module mirrors the right-side player's (p2) view about the vertical midline
so BOTH sides see the same canonical frame: self on the left, opponent on the
right, dx > 0. The model then makes the same decision regardless of side, and we
mirror the absolute directional tokens in p2's output back to the real world.

Semantic directions (`back`/`toward`) are NOT mirrored: they are resolved against
facing by StickFighterAdapter._resolve_dir and stay correct either way.
"""

from __future__ import annotations

from arena.actions.schema import ActionPlan

# Exact left/right words used in the observation's directional fields.
_DIR_SWAP = {"left": "right", "right": "left"}

# Absolute-direction tokens in the model's output. `back`/`toward`/`down` are
# semantic (resolved by the adapter) and must NOT be swapped.
_HOLD_SWAP = {"left": "right", "right": "left"}
_PRESS_SWAP = {"dashLeft": "dashRight", "dashRight": "dashLeft"}


def _swap(s: str, table: dict[str, str]) -> str:
    return table.get(s, s)


def _mirror_x(x: float, width: float) -> float:
    return round(width - x, 2)


def canonicalize_view(view: dict, side: str, width: float) -> dict:
    """Mirror p2's view so both sides see the same canonical frame (dx > 0).

    Mutates and returns `view`. For side != "p2" this is a no-op.
    """
    if side != "p2":
        return view

    self_v = view.get("self")
    if isinstance(self_v, dict):
        pos = self_v.get("position")
        if isinstance(pos, dict) and "x" in pos:
            pos["x"] = _mirror_x(pos["x"], width)
        # Only flip fields the block actually carries (the tactical view omits
        # toward_direction/back_direction — don't add empty keys).
        for key in ("facing", "toward_direction", "back_direction"):
            if key in self_v:
                self_v[key] = _swap(self_v[key], _DIR_SWAP)
        positioning = self_v.get("positioning")
        if isinstance(positioning, dict) and positioning.get("wall_side") in _DIR_SWAP:
            positioning["wall_side"] = _swap(positioning["wall_side"], _DIR_SWAP)

    opp_v = view.get("opponent")
    if isinstance(opp_v, dict):
        pos = opp_v.get("position")
        if isinstance(pos, dict) and "x" in pos:
            pos["x"] = _mirror_x(pos["x"], width)
        if "facing" in opp_v:
            opp_v["facing"] = _swap(opp_v["facing"], _DIR_SWAP)

    rel = view.get("relative")
    if isinstance(rel, dict):
        if "dx" in rel:
            rel["dx"] = round(-rel["dx"], 2)
        if "opponent_direction" in rel:
            rel["opponent_direction"] = _swap(rel["opponent_direction"], _DIR_SWAP)

    projs = view.get("projectiles")
    if isinstance(projs, list):
        for p in projs:
            if isinstance(p, dict):
                if "x" in p:
                    p["x"] = _mirror_x(p["x"], width)
                if "vx" in p:
                    p["vx"] = round(-p["vx"], 2)

    return view


def decanonicalize_plan(plan: ActionPlan, side: str) -> ActionPlan:
    """Mirror the absolute directional tokens in p2's output back to the world.

    Mutates and returns `plan`. For side != "p2" this is a no-op. Swapping only
    swaps whitelisted tokens, so the plan's validity is unchanged.
    """
    if side != "p2":
        return plan
    for seg in plan.actions:
        seg.hold = [_swap(h, _HOLD_SWAP) for h in seg.hold]
        seg.press = [_swap(p, _PRESS_SWAP) for p in seg.press]
    return plan
