"""Guard rules shared by the simulated match and the live game."""

import pytest

from game_engine.actions import ATTACK_DATA, Actions
from game_engine.fighter import HitResult
from game_engine.game import GameEngine


@pytest.mark.parametrize(
    ("move", "held", "state", "expected_health", "expected_state"),
    [
        (Actions.SWEEP, {Actions.RIGHT}, "idle", 97.0, "knockdown"),
        (Actions.SWEEP, {Actions.RIGHT, Actions.DOWN}, "crouch", 99.25, "blockstun"),
        (Actions.LIGHT_PUNCH, {Actions.RIGHT}, "idle", 99.75, "blockstun"),
        (Actions.LIGHT_PUNCH, {Actions.RIGHT}, "attack", 99.0, "hitstun"),
    ],
)
def test_guard_requires_correct_height_and_free_state(
    move: str,
    held: set[str],
    state: str,
    expected_health: float,
    expected_state: str,
) -> None:
    engine = GameEngine()
    engine.p2.state = state
    result = HitResult(hit_data=ATTACK_DATA[move], zone="body", multiplier=1.0)
    engine._apply_hit(engine.p1, engine.p2, held, result)
    assert engine.p2.health == expected_health
    assert engine.p2.state == expected_state


def test_crouch_evades_high_strikes_but_not_mid_strikes() -> None:
    for attack, should_hit in ((Actions.HEAVY_PUNCH, False), (Actions.MEDIUM_KICK, True)):
        engine = GameEngine()
        engine.p1.x, engine.p2.x = 300.0, 340.0
        for i in range(8):
            engine.tick(0.05, set(), {attack} if i == 0 else set(), {Actions.DOWN}, set())
        assert (engine.p2.health < 100.0) is should_hit
