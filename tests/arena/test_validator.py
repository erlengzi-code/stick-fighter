"""ActionValidator unit tests (design doc section 14.1)."""

import pytest

from arena.actions.schema import ActionPlan, ActionSegment
from arena.actions.validator import ActionValidator, ValidationError, neutral_plan, parse_plan


def _plan(segments):
    return ActionPlan(snapshot_id="sid", actions=segments)


def test_legal_direction_plus_single_attack():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([
        ActionSegment(hold=["right"], press=["lightPunch"], ticks=3),
        ActionSegment(hold=["left"], ticks=3),
    ])
    v.validate(plan)  # no raise


def test_left_plus_right_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(hold=["left", "right"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_back_and_toward_legal():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([
        ActionSegment(hold=["back"], press=[], ticks=3),
        ActionSegment(hold=["toward"], press=["lightPunch"], ticks=2),
    ])
    v.validate(plan)  # no raise


def test_back_plus_toward_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(hold=["back", "toward"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_back_mixed_with_left_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(hold=["back", "left"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_two_attacks_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(press=["lightPunch", "mediumKick"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_unknown_hold_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(hold=["up"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_unknown_press_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(press=["teleport"], ticks=1)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_special_plus_attack_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(press=["hadouken", "lightPunch"], ticks=3)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_ticks_zero_rejected():
    # ticks<=0 is rejected at parse time (Pydantic gt=0), surfaced as ValidationError
    with pytest.raises(ValidationError):
        parse_plan('{"snapshot_id":"s","actions":[{"hold":[],"press":[],"ticks":0}]}')


def test_ticks_exceed_window_rejected():
    v = ActionValidator(window_ticks=10, max_segments=6)
    plan = _plan([ActionSegment(hold=["right"], ticks=11)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_too_many_segments_rejected():
    v = ActionValidator(window_ticks=20, max_segments=6)
    plan = _plan([ActionSegment(ticks=1) for _ in range(7)])
    with pytest.raises(ValidationError):
        v.validate(plan)


def test_parse_plan_unknown_key_rejected():
    with pytest.raises(ValidationError):
        parse_plan('{"snapshot_id":"s","actions":[],"evil":1}')


def test_neutral_plan_fills_window():
    plan = neutral_plan("sid", 10)
    assert plan.actions[0].ticks == 10
    assert plan.actions[0].hold == [] and plan.actions[0].press == []
