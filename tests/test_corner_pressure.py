"""Corner pressure must leave a defender a real guard window."""

import pytest

from game_engine import GameEngine
from game_engine.actions import Actions


@pytest.mark.parametrize("defender_side", ["p1", "p2"])
def test_repeated_heavy_punch_cannot_lock_a_cornered_guard(defender_side):
    game = GameEngine(ruleset_version=4)
    game.p1.x, game.p2.x = (60, 113) if defender_side == "p1" else (687, 740)
    defender = getattr(game, defender_side)
    attacker = game.p2 if defender_side == "p1" else game.p1
    back = {Actions.LEFT} if defender_side == "p1" else {Actions.RIGHT}
    toward = {Actions.LEFT} if defender_side == "p1" else {Actions.RIGHT}

    landed = False
    hits = blocks = 0
    for _ in range(48):
        before = defender.health
        defender_actions = back if landed else set()
        if defender_side == "p1":
            game.tick(0.05, defender_actions, set(), toward, {Actions.HEAVY_PUNCH})
        else:
            game.tick(0.05, toward, {Actions.HEAVY_PUNCH}, defender_actions, set())
        if defender.health < before:
            if defender.state == "blockstun":
                blocks += 1
            else:
                hits += 1
                landed = True

    assert hits == 1
    assert blocks >= 2
    assert abs(attacker.x - defender.x) > 80
    assert defender.health > 80


def test_v3_hitstun_is_retained_for_saved_replays():
    old = GameEngine(ruleset_version=3)
    new = GameEngine(ruleset_version=4)
    assert old.p1._attack_data_for(Actions.HEAVY_PUNCH).hitstun == 18
    assert new.p1._attack_data_for(Actions.HEAVY_PUNCH).hitstun == 10
    for action in (Actions.LIGHT_PUNCH, Actions.MEDIUM_PUNCH, Actions.HEAVY_PUNCH,
                   Actions.LIGHT_KICK, Actions.MEDIUM_KICK):
        move = new.p1._attack_data_for(action)
        assert move.hitstun < move.startup + move.active + move.recovery
