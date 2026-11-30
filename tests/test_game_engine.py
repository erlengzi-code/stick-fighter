"""Tests for the Python game engine — physics, state machine, hit detection."""

import pytest

from game_engine.actions import Actions, ATTACK_DATA, ATTACK_ACTIONS, HADOUKEN_DATA
from game_engine.fighter import Fighter, Rect, HitResult, _rects_overlap
from game_engine.game import GameEngine, Projectile

# Constants matching the 800x400 canvas
FLOOR_Y = 240.0  # 400 - 160
STAGE_LEFT = 40.0  # 800 * 0.05
STAGE_RIGHT = 760.0  # 800 * 0.95


@pytest.fixture
def fighter() -> Fighter:
    return Fighter(400.0, FLOOR_Y, 1)


@pytest.fixture
def opponent() -> Fighter:
    return Fighter(500.0, FLOOR_Y, -1)


@pytest.fixture
def engine() -> GameEngine:
    return GameEngine()


# ─────────────────────────────────────────
# Actions & Attack Data
# ─────────────────────────────────────────
class TestActions:
    def test_actions_are_strings(self) -> None:
        assert Actions.LIGHT_PUNCH == "lightPunch"
        assert Actions.HEAVY_KICK == "heavyKick"

    def test_attack_data_completeness(self) -> None:
        expected = {
            Actions.LIGHT_PUNCH, Actions.MEDIUM_PUNCH, Actions.HEAVY_PUNCH,
            Actions.LIGHT_KICK, Actions.MEDIUM_KICK, Actions.HEAVY_KICK,
            Actions.UPPERCUT, Actions.SWEEP, Actions.METEOR_RUSH, Actions.SKY_BREAKER, Actions.METEOR_DIVE, Actions.SHADOW_RUSH, Actions.PULSE_COUNTER, Actions.GUARD_BREAK,
        }
        assert set(ATTACK_DATA.keys()) == expected

    def test_attack_actions_matches_data(self) -> None:
        assert ATTACK_ACTIONS == frozenset(ATTACK_DATA.keys())

    def test_string_lookup_works(self) -> None:
        """Plain strings work as keys due to StrEnum."""
        assert "lightPunch" in ATTACK_ACTIONS
        assert ATTACK_DATA["lightPunch"].damage == 1


# ─────────────────────────────────────────
# Special attacks (uppercut / sweep)
# ─────────────────────────────────────────
class TestSpecialAttacks:
    def test_uppercut_data(self) -> None:
        d = ATTACK_DATA[Actions.UPPERCUT]
        assert d.type == "mid"
        assert d.launch > 0            # launcher

    def test_sweep_data(self) -> None:
        d = ATTACK_DATA[Actions.SWEEP]
        assert d.type == "low"
        assert d.launch == 0           # knockdown, not a launcher
        assert d.hitstun >= 20         # long hitstun = knockdown-ish

    def test_uppercut_launches_opponent(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.UPPERCUT]
        fighter.apply_hit(data, 1.0, 300.0)
        assert fighter.vy < 0          # popped into the air
        assert fighter.state == "hitstun"

    def test_uppercut_triggers_as_attack(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.UPPERCUT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.current_attack == Actions.UPPERCUT
        assert "punch:5" in fighter.events   # uppercut uses the punch pose/sfx

    def test_sweep_triggers_as_attack(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.SWEEP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.current_attack == Actions.SWEEP
        assert "kick:3" in fighter.events

    def test_non_launcher_does_not_set_vy(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.HEAVY_KICK]
        fighter.apply_hit(data, 1.0, 300.0)
        assert fighter.vy == 0.0

    def test_uppercut_lands_and_launches_in_game(self) -> None:
        """End-to-end: the uppercut must connect (hand strike) and pop p2 up."""
        engine = GameEngine()
        engine.p1.x, engine.p2.x = 400.0, 450.0
        engine.p1.facing, engine.p2.facing = 1, -1
        engine.tick(1 / 60, set(), {Actions.UPPERCUT}, set(), set())
        min_y = engine.p2.y
        for _ in range(12):
            engine.tick(1 / 60, set(), set(), set(), set())
            min_y = min(min_y, engine.p2.y)
        assert engine.p2.health < 100.0     # connected
        assert min_y < FLOOR_Y - 5          # launched airborne

    def test_sweep_lands_in_game(self) -> None:
        engine = GameEngine()
        engine.p1.x, engine.p2.x = 400.0, 450.0
        engine.p1.facing, engine.p2.facing = 1, -1
        engine.tick(1 / 60, set(), {Actions.SWEEP}, set(), set())
        for _ in range(14):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p2.health < 100.0


# ─────────────────────────────────────────
# Fighter Physics
# ─────────────────────────────────────────
class TestFighterPhysics:
    def test_initial_state(self, fighter: Fighter) -> None:
        assert fighter.state == "idle"
        assert fighter.health == 100.0
        assert fighter.grounded
        assert fighter.vx == 0.0
        assert fighter.vy == 0.0

    def test_walk_right(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.RIGHT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "walk"
        assert fighter.x > 400.0

    def test_walk_left(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.LEFT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "walk"
        assert fighter.x < 400.0

    def test_jump(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "jump"
        assert fighter.vy < 0  # moving up

    def test_one_jump_then_one_air_flip(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.jump_count == 1
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.jump_count == 1  # no second upward jump
        fighter.update(1 / 60, set(), {Actions.SOMERSAULT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.flip_count == 1
        fighter.update(1 / 60, set(), {Actions.SOMERSAULT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.flip_count == 1

    def test_gravity(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.y = FLOOR_Y - 50  # in air
        fighter.vy = 0.0
        fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.vy > 0  # gravity pulling down

    def test_floor_clamp(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.y = FLOOR_Y + 10  # below floor
        fighter.vy = 100.0
        fighter._apply_physics(1 / 60, STAGE_LEFT, STAGE_RIGHT, None)
        assert fighter.y == FLOOR_Y
        assert fighter.vy == 0.0

    def test_stage_bounds_left(self, fighter: Fighter) -> None:
        fighter.x = STAGE_LEFT
        fighter.update(1 / 60, {Actions.LEFT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.x >= STAGE_LEFT + fighter.width / 2

    def test_stage_bounds_right(self, fighter: Fighter) -> None:
        fighter.x = STAGE_RIGHT
        fighter.update(1 / 60, {Actions.RIGHT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.x <= STAGE_RIGHT - fighter.width / 2

    def test_crouch(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.DOWN}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "crouch"
        assert fighter.vx == 0.0

    def test_push_apart(self) -> None:
        f1 = Fighter(400.0, FLOOR_Y, 1)
        f2 = Fighter(410.0, FLOOR_Y, -1)
        f1.update(1 / 60, set(), set(), f2, STAGE_LEFT, STAGE_RIGHT)
        assert f1.x < f2.x


# ─────────────────────────────────────────
# Fighter Combat
# ─────────────────────────────────────────
class TestFighterCombat:
    def test_attack_starts(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "attack"
        assert fighter.current_attack == Actions.LIGHT_PUNCH
        assert not fighter.attack_has_hit

    def test_attack_ends(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "attack"
        # LIGHT_PUNCH: startup=2 + active=2 + recovery=2 = 6 frames at 60fps
        for _ in range(12):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state != "attack"
        assert fighter.current_attack is None

    def test_attack_context_stand(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.attack_context == "stand"

    def test_attack_context_crouch(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.DOWN}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "crouch"
        fighter.update(1 / 60, {Actions.DOWN}, {Actions.LIGHT_KICK}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.attack_context == "crouch"

    def test_attack_context_air(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.attack_context == "air"

    def test_blocking_facing_right(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        assert fighter.is_blocking({Actions.LEFT})
        assert not fighter.is_blocking({Actions.RIGHT})
        assert not fighter.is_blocking(set())

    def test_blocking_facing_left(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, -1)
        assert fighter.is_blocking({Actions.RIGHT})
        assert not fighter.is_blocking({Actions.LEFT})

    def test_apply_hit(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.LIGHT_PUNCH]
        fighter.apply_hit(data, 1.0, 300.0)
        assert fighter.health == 100.0 - 1.0
        assert fighter.state == "hitstun"
        assert fighter.vx > 0  # knocked right (away from attacker at x=300)

    def test_apply_hit_multiplier(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.LIGHT_PUNCH]
        fighter.apply_hit(data, 2.0, 300.0)
        assert fighter.health == 100.0 - 2.0  # 1 * 2x

    def test_apply_block(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.LIGHT_PUNCH]
        fighter.apply_block(data)
        assert fighter.state == "blockstun"
        assert fighter.health == 100.0 - 0.25  # chip damage (1 * 25%)

    def test_stun_recovery(self, fighter: Fighter) -> None:
        fighter.state = "hitstun"
        fighter.stun_frames = 1.0
        for _ in range(5):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "idle"
        assert fighter.stun_frames == 0.0

    def test_attack_events(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert "punch:1" in fighter.events

    def test_kick_events(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HEAVY_KICK}, None, STAGE_LEFT, STAGE_RIGHT)
        assert "kick:4" in fighter.events


# ─────────────────────────────────────────
# Dash
# ─────────────────────────────────────────
class TestFighterDash:
    def test_dash_right(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer > 0
        assert fighter.dash_dir == 1
        assert "dash" in fighter.events

    def test_dash_left(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.DASH_LEFT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer > 0
        assert fighter.dash_dir == -1

    def test_dash_forward(self, fighter: Fighter) -> None:
        # facing = 1 (right), dash forward → dir = 1
        fighter.update(1 / 60, set(), {Actions.DASH_FORWARD}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_dir == 1

    def test_dash_back(self, fighter: Fighter) -> None:
        # facing = 1 (right), dash back → dir = -1
        fighter.update(1 / 60, set(), {Actions.DASH_BACK}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_dir == -1

    def test_dash_cooldown_blocks_second_dash(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_cooldown > 0
        # Let the dash i-frames (0.15s) expire but stay inside the 0.4s cooldown.
        for _ in range(12):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer <= 0
        assert fighter.dash_cooldown > 0
        # A second dash inside the cooldown window is rejected.
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer <= 0

    def test_dash_available_after_cooldown(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        for _ in range(30):  # 0.5s > 0.4s cooldown
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_cooldown <= 0
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer > 0

    def test_dash_speed(self, fighter: Fighter) -> None:
        x_before = fighter.x
        fighter.update(1 / 60, set(), {Actions.DASH_RIGHT}, None, STAGE_LEFT, STAGE_RIGHT)
        x_after = fighter.x
        # Dash is faster than walk
        fighter2 = Fighter(400.0, FLOOR_Y, 1)
        fighter2.update(1 / 60, {Actions.RIGHT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        walk_dist = fighter2.x - 400.0
        dash_dist = x_after - x_before
        assert dash_dist > walk_dist

    def test_somersault(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        # Jump first
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert not fighter.grounded
        # Now somersault
        fighter.update(1 / 60, set(), {Actions.SOMERSAULT}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.is_flipping
        assert fighter.flip_count == 1
        assert "somersault" in fighter.events


# ─────────────────────────────────────────
# Hitbox / Hurtbox
# ─────────────────────────────────────────
class TestHitDetection:
    def test_hurtboxes_exist(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        hurtboxes = fighter.get_hurtboxes()
        assert len(hurtboxes) > 0
        zones = [h.zone for h in hurtboxes]
        assert "head" in zones
        assert "body" in zones
        assert "crotch" in zones
        assert "arm" in zones
        assert "leg" in zones

    def test_hurtbox_multipliers(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        hurtboxes = fighter.get_hurtboxes()
        for hb in hurtboxes:
            if hb.zone == "head":
                assert hb.multiplier == 1.25
            elif hb.zone == "crotch":
                assert hb.multiplier == 1.0
            elif hb.zone == "body":
                assert hb.multiplier == 1.0
            elif hb.zone in ("arm", "leg"):
                assert hb.multiplier == 0.5

    def test_no_hitbox_in_idle(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        assert fighter.get_attack_hitbox() is None

    def test_no_hitbox_during_startup(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        # First frame — should be in startup
        assert fighter.get_attack_hitbox() is None

    def test_hitbox_during_active_frames(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        # Advance through startup (2 frames at 60fps)
        for _ in range(3):
            fighter.update_impact_tracking()
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        hitbox = fighter.get_attack_hitbox()
        assert hitbox is not None

    def test_no_hitbox_after_hit(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        fighter.attack_has_hit = True
        assert fighter.get_attack_hitbox() is None

    def test_rects_overlap(self) -> None:
        a = Rect(0, 0, 10, 10)
        b = Rect(5, 5, 10, 10)
        assert _rects_overlap(a, b)

    def test_rects_no_overlap(self) -> None:
        a = Rect(0, 0, 10, 10)
        b = Rect(20, 20, 10, 10)
        assert not _rects_overlap(a, b)

    def test_impact_tracking(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        assert fighter._prev_impact is None
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        # Startup frames are not tracked — tracking from startup is what
        # inflated the swept hitbox into the "hit without touching" bug.
        fighter.update_impact_tracking()
        assert fighter._prev_impact is None
        # Advance into active frames, then the impact point is recorded.
        for _ in range(3):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
            fighter.update_impact_tracking()
        assert fighter._prev_impact is not None


# ─────────────────────────────────────────
# Game Engine
# ─────────────────────────────────────────
class TestGameEngine:
    def test_initial_state(self, engine: GameEngine) -> None:
        assert not engine.round_over
        assert engine.round_timer == 99.0
        assert engine.p1.health == 100.0
        assert engine.p2.health == 100.0

    def test_facing(self, engine: GameEngine) -> None:
        engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p1.facing == 1
        assert engine.p2.facing == -1

    def test_facing_swaps(self, engine: GameEngine) -> None:
        # Move P1 past P2
        engine.p1.x = 600.0
        engine.p2.x = 400.0
        engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p1.facing == -1
        assert engine.p2.facing == 1

    def test_round_timer(self, engine: GameEngine) -> None:
        engine.tick(1.0, set(), set(), set(), set())
        assert engine.round_timer < 99.0

    def test_round_over_on_timeout(self, engine: GameEngine) -> None:
        engine.round_timer = 0.5
        engine.tick(1.0, set(), set(), set(), set())
        assert engine.round_over

    def test_round_over_on_ko(self, engine: GameEngine) -> None:
        engine.p1.health = 0.0
        engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.round_over

    def test_no_update_after_round_over(self, engine: GameEngine) -> None:
        engine.round_over = True
        old_timer = engine.round_timer
        engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.round_timer == old_timer

    def test_hit_in_game(self, engine: GameEngine) -> None:
        """Verify combat works end-to-end without crashing."""
        engine.p1.x = 400.0
        engine.p2.x = 440.0
        engine.tick(1 / 60, set(), {Actions.LIGHT_PUNCH}, set(), set())
        for _ in range(10):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p2.health <= 100.0

    def test_simultaneous_trades_both_land(self, engine: GameEngine) -> None:
        """Both fighters' attacks landing on the same tick must BOTH count.

        Regression: resolving p1's hit first flipped p2 into hitstun and cleared
        p2.current_attack, silently cancelling p2's simultaneous attack — a
        systematic p1-first trade advantage that cornered p2. Uses punch vs kick
        (different heights, so the hitboxes do NOT clash) to hit that path.
        """
        engine.p1.x = 400.0
        engine.p2.x = 440.0
        engine.tick(1 / 60, set(), {Actions.MEDIUM_PUNCH}, set(), {Actions.MEDIUM_KICK})
        for _ in range(20):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p1.health < 100.0   # p1's attack must not be eaten by p2
        assert engine.p2.health < 100.0

    def test_block_pushes_attacker_back(self, engine: GameEngine) -> None:
        """A blocked hit shoves the attacker away so a cornered defender can't
        be pinned by an infinite blockstring (格挡推开)."""
        engine.p1.x = 400.0
        engine.p2.x = 440.0
        engine.p1.facing = 1
        engine.p2.facing = -1
        result = HitResult(hit_data=ATTACK_DATA[Actions.LIGHT_PUNCH], zone="body", multiplier=1.0)
        engine._apply_hit(engine.p1, engine.p2, {Actions.RIGHT}, result)  # p2 holds back → blocks
        assert engine.p2.health < 100.0      # chip damage still lands through the block
        assert engine.p1.x < 400.0           # attacker shoved away from the corner

    def test_parry_negates_and_counters(self, engine: GameEngine) -> None:
        """A successful parry (防反) negates the hit and counter-stuns the
        attacker for a guaranteed counter (反击硬直)."""
        engine.p2.state = "parry"
        engine.p2.parry_timer = 0.1
        p2_hp_before = engine.p2.health
        result = HitResult(hit_data=ATTACK_DATA[Actions.HEAVY_PUNCH], zone="head", multiplier=2.0)
        engine._apply_hit(engine.p1, engine.p2, set(), result)
        assert engine.p2.health == p2_hp_before   # defender takes no damage
        assert engine.p1.state == "parried"       # attacker counter-stunned
        assert engine.p1.stun_frames > 0.0

    def test_stage_dimensions(self, engine: GameEngine) -> None:
        assert engine.floor_y == 240.0
        assert engine.stage_left == 40.0
        assert engine.stage_right == 760.0


# ─────────────────────────────────────────
# Determinism
# ─────────────────────────────────────────
class TestDeterminism:
    def test_deterministic_fighter_update(self) -> None:
        f1 = Fighter(400.0, FLOOR_Y, 1)
        f2 = Fighter(400.0, FLOOR_Y, 1)

        actions: set[str] = {Actions.RIGHT}
        pressed: set[str] = {Actions.LIGHT_PUNCH}

        f1.update(1 / 60, actions, pressed, None, STAGE_LEFT, STAGE_RIGHT)
        f2.update(1 / 60, actions, pressed, None, STAGE_LEFT, STAGE_RIGHT)

        assert f1.x == f2.x
        assert f1.y == f2.y
        assert f1.vx == f2.vx
        assert f1.vy == f2.vy
        assert f1.state == f2.state
        assert f1.health == f2.health
        assert f1.attack_frame == f2.attack_frame

    def test_deterministic_game_engine(self) -> None:
        e1 = GameEngine()
        e2 = GameEngine()

        inputs: list[tuple[float, set[str], set[str], set[str], set[str]]] = [
            (1 / 60, set(), {Actions.JUMP}, {Actions.LEFT}, set()),
            (1 / 60, {Actions.RIGHT}, set(), {Actions.LEFT}, {Actions.LIGHT_PUNCH}),
            (1 / 60, {Actions.RIGHT}, {Actions.LIGHT_KICK}, set(), set()),
        ]

        for dt, p1a, p1p, p2a, p2p in inputs:
            e1.tick(dt, p1a, p1p, p2a, p2p)
            e2.tick(dt, p1a, p1p, p2a, p2p)

        assert e1.p1.x == e2.p1.x
        assert e1.p1.y == e2.p1.y
        assert e1.p2.x == e2.p2.x
        assert e1.p2.y == e2.p2.y
        assert e1.p1.health == e2.p1.health
        assert e1.p2.health == e2.p2.health
        assert e1.round_timer == e2.round_timer

    def test_deterministic_multi_frame(self) -> None:
        """Run many frames and verify both engines stay in sync."""
        e1 = GameEngine()
        e2 = GameEngine()

        for i in range(120):  # 2 seconds at 60fps
            p1a: set[str] = {Actions.RIGHT} if i % 3 == 0 else set()
            p2a: set[str] = {Actions.LEFT} if i % 4 == 0 else set()
            p1p: set[str] = {Actions.LIGHT_PUNCH} if i == 30 else set()
            p2p: set[str] = {Actions.MEDIUM_KICK} if i == 45 else set()

            e1.tick(1 / 60, p1a, p1p, p2a, p2p)
            e2.tick(1 / 60, p1a, p1p, p2a, p2p)

        assert e1.p1.x == e2.p1.x
        assert e1.p2.x == e2.p2.x
        assert e1.p1.health == e2.p1.health
        assert e1.p2.health == e2.p2.health


# ─────────────────────────────────────────
# State machine transitions
# ─────────────────────────────────────────
class TestStateMachine:
    def test_idle_to_walk(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.RIGHT}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "walk"

    def test_idle_to_jump(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "jump"

    def test_idle_to_crouch(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, {Actions.DOWN}, set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "crouch"

    def test_idle_to_attack(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "attack"

    def test_attack_to_idle(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        for _ in range(12):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "idle"

    def test_attack_to_jump_if_airborne(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.attack_context == "air"
        for _ in range(12):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        # Should return to jump state since airborne
        if not fighter.grounded:
            assert fighter.state == "jump"

    def test_hitstun_to_idle(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.LIGHT_PUNCH]
        fighter.apply_hit(data, 1.0, 300.0)
        assert fighter.state == "hitstun"
        for _ in range(20):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "idle"

    def test_blockstun_to_idle(self, fighter: Fighter) -> None:
        data = ATTACK_DATA[Actions.LIGHT_PUNCH]
        fighter.apply_block(data)
        assert fighter.state == "blockstun"
        for _ in range(20):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "idle"

    def test_no_attack_during_stun(self, fighter: Fighter) -> None:
        fighter.state = "hitstun"
        fighter.stun_frames = 10.0
        fighter.update(1 / 60, set(), {Actions.LIGHT_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "hitstun"  # can't attack during stun

    def test_jump_count_resets_on_land(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.jump_count == 1
        # Let it land
        for _ in range(60):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.grounded
        assert fighter.jump_count == 0


# ─────────────────────────────────────────
# Hadouken Special Move
# ─────────────────────────────────────────
class TestHadoukenFighter:
    def test_hadouken_action_exists(self) -> None:
        assert Actions.HADOUKEN == "hadouken"

    def test_hadouken_data_separate_from_attacks(self) -> None:
        """HADOUKEN should NOT be in ATTACK_ACTIONS (it's a special move)."""
        assert Actions.HADOUKEN not in ATTACK_ACTIONS
        assert HADOUKEN_DATA.damage == 9
        assert HADOUKEN_DATA.startup == 14

    def test_hadouken_enters_attack_state(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state == "attack"
        assert fighter.current_attack == Actions.HADOUKEN

    def test_hadouken_windup_event(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert "hadouken:windup" in fighter.events

    def test_hadouken_fire_event(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        # Advance past startup frames (18 frames at 60fps ≈ 0.3s)
        fired = False
        for _ in range(25):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
            if "hadouken:fire" in fighter.events:
                fired = True
                break
        assert fired

    def test_hadouken_sets_cooldown(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        # Advance past startup to trigger fire event
        for _ in range(25):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.hadouken_cooldown > 0

    def test_hadouken_blocked_during_cooldown(self, fighter: Fighter) -> None:
        fighter.hadouken_cooldown = 1.0
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.state != "attack" or fighter.current_attack != Actions.HADOUKEN

    def test_hadouken_requires_grounded(self) -> None:
        fighter = Fighter(400.0, FLOOR_Y, 1)
        fighter.update(1 / 60, set(), {Actions.JUMP}, None, STAGE_LEFT, STAGE_RIGHT)
        assert not fighter.grounded
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.current_attack != Actions.HADOUKEN

    def test_hadouken_no_melee_hitbox(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        # Even during active frames, no melee hitbox
        for _ in range(25):
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.get_attack_hitbox() is None

    def test_hadouken_get_attack_data(self, fighter: Fighter) -> None:
        fighter.state = "attack"
        fighter.current_attack = Actions.HADOUKEN
        data = fighter.get_attack_data()
        assert data is not None
        assert data.damage == 9

    def test_hadouken_cooldown_ticks_down(self, fighter: Fighter) -> None:
        fighter.hadouken_cooldown = 1.0
        fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.hadouken_cooldown < 1.0

    def test_hadouken_cancels_dash(self, fighter: Fighter) -> None:
        fighter.dash_timer = 0.1
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.dash_timer == 0.0

    def test_hadouken_uses_left_initial(self, fighter: Fighter) -> None:
        assert fighter.hadouken_uses_left == 5

    def test_hadouken_fire_decrements_uses(self, fighter: Fighter) -> None:
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        for _ in range(25):  # advance past startup → fire
            fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.hadouken_uses_left == 4

    def test_hadouken_blocked_when_exhausted(self, fighter: Fighter) -> None:
        fighter.hadouken_uses_left = 0
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.current_attack != Actions.HADOUKEN

    def test_hadouken_capped_at_five_per_match(self, fighter: Fighter) -> None:
        for _ in range(5):
            fighter.hadouken_cooldown = 0.0
            fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
            for _ in range(40):  # let the full move finish and return to idle
                fighter.update(1 / 60, set(), set(), None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.hadouken_uses_left == 0
        assert fighter.state != "attack"  # idle again → the next rejection is the cap
        fighter.hadouken_cooldown = 0.0
        fighter.update(1 / 60, set(), {Actions.HADOUKEN}, None, STAGE_LEFT, STAGE_RIGHT)
        assert fighter.current_attack != Actions.HADOUKEN

    def test_hadouken_priority_over_heavy_punch(self, fighter: Fighter) -> None:
        """When both HADOUKEN and HEAVY_PUNCH are pressed, hadouken wins."""
        fighter.update(
            1 / 60, set(), {Actions.HADOUKEN, Actions.HEAVY_PUNCH}, None, STAGE_LEFT, STAGE_RIGHT,
        )
        assert fighter.current_attack == Actions.HADOUKEN

    def test_hadouken_skeleton_builds(self, fighter: Fighter) -> None:
        """Hadouken skeleton should not crash."""
        fighter.state = "attack"
        fighter.current_attack = Actions.HADOUKEN
        fighter.attack_frame = 0.0
        skeleton = fighter._build_skeleton()
        assert "hand_front" in skeleton
        assert "shoulder" in skeleton


class TestHadoukenProjectile:
    def test_engine_spawns_projectile(self, engine: GameEngine) -> None:
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        # Advance past startup
        for _ in range(25):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert len(engine.projectiles) == 1
        assert engine.projectiles[0].owner == "p1"

    def test_projectile_moves(self, engine: GameEngine) -> None:
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        for _ in range(25):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert len(engine.projectiles) == 1
        x_before = engine.projectiles[0].x
        engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.projectiles[0].x > x_before  # moving right (facing=1)

    def test_projectile_hits_opponent(self, engine: GameEngine) -> None:
        # Place fighters close so projectile hits quickly
        engine.p1.x = 300.0
        engine.p2.x = 350.0
        p2_health_before = engine.p2.health
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        # Advance many frames
        for _ in range(60):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p2.health < p2_health_before

    def test_projectile_damage_amount(self, engine: GameEngine) -> None:
        engine.p1.x = 300.0
        engine.p2.x = 360.0
        p2_initial = engine.p2.health
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        for _ in range(60):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p2.health == p2_initial - 9

    def test_projectile_blocked(self, engine: GameEngine) -> None:
        engine.p1.x = 300.0
        engine.p2.x = 360.0
        engine.p2.facing = -1  # facing left, so blocking = hold RIGHT
        p2_health_before = engine.p2.health
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, {Actions.RIGHT}, set())
        for _ in range(60):
            engine.tick(1 / 60, set(), set(), {Actions.RIGHT}, set())
        # Blocking still takes chip damage (25% of hadouken's 9)
        assert engine.p2.health == pytest.approx(p2_health_before - 9 * 0.25)

    def test_projectile_removed_off_stage(self, engine: GameEngine) -> None:
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        for _ in range(25):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert len(engine.projectiles) == 1
        # Advance enough for projectile to leave stage (760px / 500px/s ≈ 1.5s)
        for _ in range(120):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert len(engine.projectiles) == 0

    def test_one_projectile_per_player(self, engine: GameEngine) -> None:
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        for _ in range(25):
            engine.tick(1 / 60, set(), set(), set(), set())
        assert len(engine.projectiles) == 1
        # Try to fire again immediately (simulate — bypass cooldown for test)
        engine.p1.hadouken_cooldown = 0
        engine.p1.state = "idle"
        engine.p1.current_attack = None
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        for _ in range(25):
            engine.tick(1 / 60, set(), set(), set(), set())
        # Still only one because first is still active
        p1_projs = [p for p in engine.projectiles if p.owner == "p1"]
        assert len(p1_projs) <= 1

    def test_projectile_jumpable(self) -> None:
        """At jump peak, the fighter's body box is above the projectile hitbox.

        Projectile spawns at y≈159 (mid-body height). Its hitbox is 24x24.
        A fighter at jump peak has feet at y=133 (floor_y - 107), body top at y=13.
        The projectile's top edge (147) is above the body's bottom edge (133),
        so there's no overlap — the projectile passes underneath.
        """
        peak_y = FLOOR_Y - 107  # fighter feet at jump peak
        body = Rect(x=380, y=peak_y - 120, w=40, h=120)  # body from head to feet
        proj = Rect(x=380, y=159 - 12, w=24, h=24)  # projectile at mid-body height
        assert not _rects_overlap(proj, body), "Projectile should pass under fighter at jump peak"

    def test_projectile_dataclass(self) -> None:
        p = Projectile(x=100.0, y=160.0, vx=500.0, owner="p1")
        assert p.active
        assert p.x == 100.0


class TestDashIFrames:
    """Dashing grants brief invulnerability (dodge) — game_engine/fighter.py."""

    def _point_blank(self, dashing: bool) -> GameEngine:
        engine = GameEngine()
        engine.p1.x = 400.0
        engine.p2.x = 440.0
        if dashing:
            engine.p2.dash_timer = 0.15  # i-frames active
            engine.p2.dash_dir = 0       # hold still for a deterministic overlap
        engine.tick(1 / 60, set(), {Actions.LIGHT_PUNCH}, set(), set())
        for _ in range(10):
            engine.tick(1 / 60, set(), set(), set(), set())
        return engine

    def test_invulnerable_while_dashing(self) -> None:
        engine = GameEngine()
        assert not engine.p2.is_invulnerable()
        engine.p2.dash_timer = 0.15
        assert engine.p2.is_invulnerable()

    def test_dash_dodges_melee(self) -> None:
        assert self._point_blank(dashing=True).p2.health == 100.0

    def test_no_dash_takes_melee_hit(self) -> None:
        # control: the same point-blank attack lands when not dashing
        assert self._point_blank(dashing=False).p2.health < 100.0

    def test_dash_passes_through_projectile(self) -> None:
        engine = GameEngine()
        engine.p1.x = 300.0
        engine.p2.x = 560.0
        engine.tick(1 / 60, set(), {Actions.HADOUKEN}, set(), set())
        # Keep p2 dashing in place the whole time so the fireball overlaps it.
        for _ in range(90):
            engine.p2.dash_timer = 0.15
            engine.p2.dash_dir = 0
            engine.tick(1 / 60, set(), set(), set(), set())
        assert engine.p2.health == 100.0


# ─────────────────────────────────────────
# Left/right symmetry (locks in the engine is not side-biased)
# ─────────────────────────────────────────
def _mirror_hold(actions: set[str]) -> set[str]:
    out = set()
    for a in actions:
        if a == Actions.LEFT:
            out.add(Actions.RIGHT)
        elif a == Actions.RIGHT:
            out.add(Actions.LEFT)
        else:
            out.add(a)
    return out


def _mirror_press(pressed: set[str]) -> set[str]:
    out = set()
    for a in pressed:
        if a == Actions.DASH_LEFT:
            out.add(Actions.DASH_RIGHT)
        elif a == Actions.DASH_RIGHT:
            out.add(Actions.DASH_LEFT)
        else:
            out.add(a)
    return out


class TestEngineSymmetry:
    def test_mirrored_inputs_yield_mirrored_result(self) -> None:
        """Driving the engine with mirrored inputs must give mirrored results.

        Runs engine B with the world mirrored about x=400 (p1/p2 roles swapped,
        left<->right swapped). If the engine is symmetric, A.p1 mirrors B.p2 and
        A.p2 mirrors B.p1 — health equal, positions symmetric about the midline.
        This locks in the engine's symmetry so any left-vs-right win bias is
        attributed to the LLM's observation, not the physics (see canonical.py).
        """
        A = GameEngine()
        B = GameEngine()
        A.p1.x, A.p2.x = 400.0, 430.0
        B.p1.x, B.p2.x = 800.0 - 430.0, 800.0 - 400.0

        for i in range(240):
            p1a = {Actions.RIGHT} if i < 60 else set()
            p2a = {Actions.LEFT} if i < 60 else set()
            p1p = {Actions.LIGHT_PUNCH} if i in (60, 120) else set()
            p2p = {Actions.MEDIUM_KICK} if i in (80, 140) else set()

            A.tick(1 / 60, p1a, p1p, p2a, p2p)
            B.tick(
                1 / 60,
                _mirror_hold(p2a), _mirror_press(p2p),
                _mirror_hold(p1a), _mirror_press(p1p),
            )

        # combat actually happened (the symmetry check is non-trivial)
        assert A.p1.health < 100.0 and A.p2.health < 100.0

        # A.p1 <-> B.p2 and A.p2 <-> B.p1 under the mirror
        assert A.p1.health == pytest.approx(B.p2.health)
        assert A.p2.health == pytest.approx(B.p1.health)
        assert A.p1.x == pytest.approx(800.0 - B.p2.x, abs=0.01)
        assert A.p2.x == pytest.approx(800.0 - B.p1.x, abs=0.01)
        assert A.p1.y == pytest.approx(B.p2.y, abs=0.01)
        assert A.p2.y == pytest.approx(B.p1.y, abs=0.01)
