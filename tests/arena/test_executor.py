"""ActionExecutor unit tests — per-tick expansion and window simulation."""

from arena.actions.executor import expand_plan, simulate_window
from arena.actions.schema import ActionPlan, ActionSegment


def test_press_fires_only_on_first_tick():
    plan = ActionPlan(snapshot_id="s", actions=[
        ActionSegment(hold=["right"], press=["lightPunch"], ticks=3),
    ])
    inputs = expand_plan(plan, window_ticks=5)
    assert inputs[0].just_pressed == {"lightPunch"}
    assert inputs[1].just_pressed == set()
    assert inputs[2].just_pressed == set()
    assert inputs[0].actions == {"right"}
    # padded neutral
    assert inputs[3].actions == set() and inputs[4].actions == set()


def test_hold_persists_across_segments():
    plan = ActionPlan(snapshot_id="s", actions=[
        ActionSegment(hold=["left"], ticks=2),
        ActionSegment(hold=["left"], ticks=2),
    ])
    inputs = expand_plan(plan, window_ticks=4)
    assert all(i.actions == {"left"} for i in inputs)


def test_short_plan_padded_neutral():
    plan = ActionPlan(snapshot_id="s", actions=[ActionSegment(ticks=2)])
    inputs = expand_plan(plan, window_ticks=10)
    assert len(inputs) == 10
    assert all(i.actions == set() for i in inputs[2:])


class _FakeAdapter:
    def __init__(self):
        self.calls = 0
        self.match_over_at = None

    def step_both(self, dt, a, b, ap, bp):
        self.calls += 1
        frame = {"tick": self.calls, "match_over": False, "p1": {}, "p2": {}, "events": []}
        if self.match_over_at is not None and self.calls >= self.match_over_at:
            frame["match_over"] = True
        return frame


def test_simulate_window_stops_on_ko():
    ad = _FakeAdapter()
    ad.match_over_at = 4
    a = ActionPlan(snapshot_id="s", actions=[ActionSegment(ticks=10)])
    b = ActionPlan(snapshot_id="s", actions=[ActionSegment(ticks=10)])
    frames = simulate_window(ad, a, b, dt=0.05, window_ticks=10)
    assert len(frames) == 4
    assert frames[-1]["match_over"] is True
