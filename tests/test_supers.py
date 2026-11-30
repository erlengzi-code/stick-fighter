"""The two featured ultimates have distinct, testable combat roles."""

import asyncio

import pytest

from arena.actions.schema import ActionPlan, ActionSegment
from arena.actions.validator import ActionValidator, ValidationError
from arena.adapters.stick_fighter import StickFighterAdapter
from arena.agents.rulebot import RuleBot
from arena.observation.builder import ObservationBuilder
from game_engine.actions import Actions, ATTACK_DATA
from game_engine.game import GameEngine


@pytest.mark.parametrize("move", ["shadowRush", "guardBreak"])
def test_two_ultimates_are_exposed_to_model(move: str) -> None:
    ActionValidator(3, 3).validate(ActionPlan(snapshot_id="s", actions=[
        ActionSegment(press=[move], ticks=3),
    ]))


@pytest.mark.parametrize("retired", ["meteorRush", "skyBreaker", "meteorDive", "pulseCounter"])
def test_retired_moves_are_not_available_to_new_model_matches(retired: str) -> None:
    with pytest.raises(ValidationError):
        ActionValidator(3, 3).validate(ActionPlan(snapshot_id="s", actions=[
            ActionSegment(press=[retired], ticks=3),
        ]))
    assert retired in ATTACK_DATA  # historical replays can still resolve them


def test_rush_crosses_long_distance_then_hits() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 200.0, 600.0
    positions = []
    for i in range(16):
        engine.tick(0.05, set(), {Actions.SHADOW_RUSH} if i == 0 else set(), set(), set())
        positions.append(engine.p1.x)
        if i < 8:
            assert engine.p2.health == 100.0
        if engine.p2.health < 100.0:
            break
    assert positions[7] - positions[0] > 300.0
    assert engine.p2.health < 100.0
    assert engine.p1.ultimate_uses_left == 1


@pytest.mark.parametrize("distance", [60.0, 560.0])
def test_rush_rejects_wrong_starting_distance(distance: float) -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 100.0, 100.0 + distance
    engine.p1.update(0.05, set(), {Actions.SHADOW_RUSH}, engine.p2, 40, 760)
    assert engine.p1.current_attack is None
    assert engine.p1.ultimate_uses_left == 2


def test_rush_can_be_blocked_after_approach() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 200.0, 600.0
    for i in range(18):
        engine.tick(0.05, set(), {Actions.SHADOW_RUSH} if i == 0 else set(),
                    {Actions.RIGHT}, set())
        if engine.p2.health < 100:
            break
    assert engine.p2.state == "blockstun"
    assert 97.0 < engine.p2.health < 100.0  # chip, not a full 10+ zone hit


def test_guard_break_requires_close_grounded_opponent() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 400.0, 490.0
    engine.p1.update(0.05, set(), {Actions.GUARD_BREAK}, engine.p2, 40, 760)
    assert engine.p1.current_attack is None
    engine.p2.x = 460.0
    engine.p2.y -= 20.0
    engine.p1.update(0.05, set(), {Actions.GUARD_BREAK}, engine.p2, 40, 760)
    assert engine.p1.current_attack is None
    engine.p2.y = engine.p2.floor_y
    engine.p1.update(0.05, set(), {Actions.GUARD_BREAK}, engine.p2, 40, 760)
    assert engine.p1.current_attack == Actions.GUARD_BREAK
    assert engine.p1.ultimate_uses_left == 1


def test_guard_break_beats_guard_but_jump_evades_it() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 675.0, 735.0
    for i in range(9):
        engine.tick(0.05, set(), {Actions.GUARD_BREAK} if i == 0 else set(),
                    {Actions.RIGHT}, set())
    assert engine.p2.health < 100.0
    assert engine.p2.state == "knockdown"

    evasion = GameEngine()
    evasion.p1.x, evasion.p2.x = 300.0, 360.0
    for i in range(9):
        evasion.tick(0.05, set(), {Actions.GUARD_BREAK} if i == 0 else set(),
                     set(), {Actions.JUMP} if i == 2 else set())
    assert evasion.p2.health == 100.0


@pytest.mark.parametrize("move", [Actions.SHADOW_RUSH, Actions.GUARD_BREAK])
def test_hitbox_is_facing_symmetric(move: str) -> None:
    engine = GameEngine()
    f = engine.p1
    f.state = "attack"
    f.current_attack = move
    f.attack_frame = ATTACK_DATA[move].startup
    f.facing = 1
    right = f.get_attack_hitbox()
    f.facing = -1
    left = f.get_attack_hitbox()
    assert right is not None and left is not None
    assert right.x + right.w - f.x == pytest.approx(f.x - left.x)


def test_resource_is_visible_to_owner_only() -> None:
    snap = StickFighterAdapter("ultimates").snapshot(1980)
    view = ObservationBuilder(20).build_action_view(snap, "p1", [], None, "")
    assert view["self"]["ultimate_uses_left"] == 2
    assert view["self"]["ultimate_ready"] is True
    assert "ultimate_uses_left" not in view["opponent"]
    assert "super_ready" not in view["self"]


@pytest.mark.parametrize("move,distance,opponent_state", [
    ("shadowRush", 360.0, "idle"),
    ("guardBreak", 60.0, "crouch"),
])
def test_rulebot_selects_the_matching_context(
    move: str, distance: float, opponent_state: str,
) -> None:
    snap = StickFighterAdapter("ultimates").snapshot(1980)
    view = ObservationBuilder(20).build_action_view(snap, "p1", [], None, "")
    view["relative"]["distance"] = distance
    view["opponent"]["visible_action"] = opponent_state
    result = asyncio.run(RuleBot(style="aggressive", window_ticks=3).decide_action(view, "s"))
    assert result.actions[0].press == [move]


def test_rulebot_does_not_repeat_ultimate() -> None:
    snap = StickFighterAdapter("ultimates").snapshot(1980)
    view = ObservationBuilder(20).build_action_view(snap, "p1", [], None, "")
    view["relative"]["distance"] = 360.0
    bot = RuleBot(style="aggressive", window_ticks=3)
    first = asyncio.run(bot.decide_action(view, "s1"))
    second = asyncio.run(bot.decide_action(view, "s2"))
    assert first.actions[0].press == ["shadowRush"]
    assert second.actions[0].press != ["shadowRush"]


def test_normalized_damage_and_actual_anti_air() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 300.0, 360.0
    for i in range(9):
        engine.tick(0.05, set(), {Actions.HEAVY_KICK} if i == 0 else set(), set(), set())
    assert 0 < 100.0 - engine.p2.health <= ATTACK_DATA[Actions.HEAVY_KICK].damage * 1.25

    anti_air = GameEngine()
    anti_air.p1.x, anti_air.p2.x = 300.0, 340.0
    for i in range(3):
        anti_air.tick(0.05, set(), set(), set(), {Actions.JUMP} if i == 0 else set())
    for i in range(8):
        anti_air.tick(0.05, set(), {Actions.UPPERCUT} if i == 0 else set(), set(), set())
    assert anti_air.p2.health < 100.0


def test_sweep_knockdown_and_protected_getup() -> None:
    engine = GameEngine()
    engine.p1.x, engine.p2.x = 300.0, 360.0
    for i in range(10):
        engine.tick(0.05, set(), {Actions.SWEEP} if i == 0 else set(), set(), set())
        if engine.p2.state == "knockdown":
            break
    assert engine.p2.state == "knockdown"
    assert engine.p2.is_invulnerable()
    for _ in range(30):
        engine.tick(0.05, set(), set(), set(), set())
        if engine.p2.state == "getup":
            break
    assert engine.p2.state == "getup"
    assert engine.p2.is_invulnerable()


@pytest.mark.parametrize("distance,opponent_state,expected", [
    (60.0, "jump", "uppercut"),
    (90.0, "walk", "sweep"),
    (80.0, "idle", "mediumKick"),
])
def test_balanced_bot_uses_distinct_ranges(
    distance: float, opponent_state: str, expected: str,
) -> None:
    snap = StickFighterAdapter("variety").snapshot(1980)
    view = ObservationBuilder(20).build_action_view(snap, "p1", [], None, "")
    view["relative"]["distance"] = distance
    view["opponent"]["visible_action"] = opponent_state
    view["self"]["ultimate_ready"] = False
    result = asyncio.run(RuleBot(style="balanced", window_ticks=3).decide_action(view, "s"))
    assert result.actions[0].press == [expected]


def test_heavy_attacks_have_distinct_roles_and_previous_ruleset_is_stable() -> None:
    new = GameEngine(ruleset_version=3)
    old = GameEngine(ruleset_version=2)
    new_punch = new.p1._attack_data_for(Actions.HEAVY_PUNCH)
    new_kick = new.p1._attack_data_for(Actions.HEAVY_KICK)
    assert new_punch.startup < new_kick.startup
    assert new_punch.damage > new_kick.damage
    assert new_kick.type == "low"
    assert new_kick.recovery > new_punch.recovery
    assert old.p1._attack_data_for(Actions.HEAVY_PUNCH).damage == 4
    assert old.p1._attack_data_for(Actions.HEAVY_KICK).startup == 4
