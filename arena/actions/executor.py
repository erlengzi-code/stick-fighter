"""ActionExecutor — expand action plans into per-tick inputs and simulate a
decision window (design doc section 7.2).
"""

from __future__ import annotations

from dataclasses import dataclass

from arena.actions.schema import ActionPlan


@dataclass
class TickInput:
    actions: set[str]
    just_pressed: set[str]


def expand_plan(plan: ActionPlan, window_ticks: int) -> list[TickInput]:
    """Expand a validated plan into `window_ticks` per-tick inputs.

    `press` fires only on a segment's first tick; short plans are padded with
    neutral inputs (design doc: fill remainder with unified neutral input).
    """
    inputs: list[TickInput] = []
    for seg in plan.actions:
        for i in range(seg.ticks):
            inputs.append(TickInput(
                actions=set(seg.hold),
                just_pressed=set(seg.press) if i == 0 else set(),
            ))
    while len(inputs) < window_ticks:
        inputs.append(TickInput(actions=set(), just_pressed=set()))
    return inputs


class ActionExecutor:
    def __init__(self, window_ticks: int) -> None:
        self.window_ticks = window_ticks

    def expand(self, plan: ActionPlan) -> list[TickInput]:
        return expand_plan(plan, self.window_ticks)


def simulate_window(adapter, a_plan: ActionPlan, b_plan: ActionPlan, dt: float, window_ticks: int) -> list[dict]:
    """Run one decision window: expand both plans, step the engine tick-by-tick.

    `adapter` must expose `step_both(dt, a_actions, a_pressed, b_actions, b_pressed)`.
    Returns the list of per-tick frame snapshots (see adapter.step_both).
    """
    a_inputs = expand_plan(a_plan, window_ticks)
    b_inputs = expand_plan(b_plan, window_ticks)
    frames: list[dict] = []
    for i in range(window_ticks):
        a, b = a_inputs[i], b_inputs[i]
        frame = adapter.step_both(dt, a.actions, a.just_pressed, b.actions, b.just_pressed)
        frames.append(frame)
        if frame["match_over"]:
            break
    return frames
