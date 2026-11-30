"""ObservationBuilder tests — mirror swap and opponent information hiding."""

from arena.actions.schema import ActionPlan, ActionSegment
from arena.observation.builder import ObservationBuilder
from arena.observation.canonical import canonicalize_view, decanonicalize_plan
from arena.schemas import CombatEvent, FighterSnapshot, GameSnapshot, ProjectileSnapshot


def _snap(p1_state="idle", p2_state="idle", p1_x=300.0, p2_x=500.0):
    return GameSnapshot(
        match_id="m1", tick=100, remaining_ticks=1000, round_timer=50.0,
        p1=FighterSnapshot(hp=100.0, x=p1_x, y=240.0, facing=1, grounded=True, state=p1_state),
        p2=FighterSnapshot(hp=80.0, x=p2_x, y=240.0, facing=-1, grounded=True, state=p2_state),
    )


def _b():
    return ObservationBuilder(tick_rate=20.0, recent_events_n=12)


def test_self_opponent_mirror_swap():
    b = _b()
    va = b.build_action_view(_snap(), "p1", [], None, "")
    vb = b.build_action_view(_snap(), "p2", [], None, "")
    assert va["self"]["position"]["x"] == 300.0
    assert va["opponent"]["position"]["x"] == 500.0
    assert vb["self"]["position"]["x"] == 500.0
    assert vb["opponent"]["position"]["x"] == 300.0


def test_opponent_internal_state_hidden():
    b = _b()
    va = b.build_action_view(_snap(p1_state="attack"), "p1", [], None, "")
    opp = va["opponent"]
    # opponent exposes only coarse visible signals, never precise internals
    assert "state" not in opp
    assert "remaining_recovery_ticks" not in opp
    assert "visible_action" in opp
    # coarse attack phase (startup/active/recovery) IS visible, but not frame-precise
    assert "attack_phase" in opp
    # the opponent's attack identity/height IS visible (needed to crouch/jump/block)
    assert "current_attack" in opp
    assert "attack_height" in opp
    # self gets the detailed fields
    assert "state" in va["self"]
    assert "remaining_recovery_ticks" in va["self"]


def test_events_visible_only_to_involved_side():
    b = _b()
    events = [
        CombatEvent(type="attack_miss", tick=5, actor="p1"),  # only p1
        CombatEvent(type="attack_hit", tick=6, actor="p2", target="p1", damage=5.0),
    ]
    va = b.build_action_view(_snap(), "p1", events, None, "")
    vb = b.build_action_view(_snap(), "p2", events, None, "")
    assert len(va["recent_events"]) == 2
    assert len(vb["recent_events"]) == 1


def test_idle_fighter_has_null_attack_phase():
    b = _b()
    va = b.build_action_view(_snap(p1_state="idle"), "p1", [], None, "")
    assert va["self"]["attack_phase"] is None
    assert va["self"]["remaining_recovery_ticks"] is None


# ── Canonical-frame normalization ───────────────────────────────

def test_canonicalize_p1_is_noop():
    b = _b()
    va = b.build_action_view(_snap(), "p1", [], None, "")
    out = canonicalize_view(va, "p1", 800.0)
    assert out is va
    assert out["self"]["position"]["x"] == 300.0
    assert out["relative"]["dx"] == 200.0


def test_canonicalize_p2_matches_p1_view():
    """p2's canonicalized view must equal p1's view of the mirror world."""
    b = _b()
    snap = GameSnapshot(
        match_id="m1", tick=100, remaining_ticks=1000, round_timer=50.0,
        p1=FighterSnapshot(hp=100.0, x=300.0, y=240.0, facing=1, grounded=True, state="idle"),
        p2=FighterSnapshot(hp=80.0, x=500.0, y=240.0, facing=-1, grounded=True, state="idle"),
        projectiles=[ProjectileSnapshot(x=400.0, y=240.0, vx=30.0, owner="p1")],
    )
    va = b.build_action_view(snap, "p1", [], None, "")
    vb = canonicalize_view(b.build_action_view(snap, "p2", [], None, ""), "p2", 800.0)

    # self position mirrored to the left side, matching p1's
    assert vb["self"]["position"]["x"] == va["self"]["position"]["x"] == 300.0
    assert vb["opponent"]["position"]["x"] == va["opponent"]["position"]["x"] == 500.0
    # facing and semantic directions flipped so "toward" means toward the opponent
    assert vb["self"]["facing"] == va["self"]["facing"] == "right"
    assert vb["self"]["toward_direction"] == va["self"]["toward_direction"] == "right"
    assert vb["self"]["back_direction"] == va["self"]["back_direction"] == "left"
    assert vb["opponent"]["facing"] == va["opponent"]["facing"] == "left"
    # relative dx is now positive (opponent on the right) for BOTH sides
    assert vb["relative"]["dx"] == va["relative"]["dx"] == 200.0
    assert vb["relative"]["opponent_direction"] == "right"
    # projectile mirrored about the midline, velocity negated
    assert vb["projectiles"][0]["x"] == 400.0
    assert vb["projectiles"][0]["vx"] == -30.0


def test_canonicalize_round_trip_identity():
    b = _b()
    snap = _snap()
    vb = canonicalize_view(b.build_action_view(snap, "p2", [], None, ""), "p2", 800.0)
    # mirror twice == original view
    vb2 = canonicalize_view(vb, "p2", 800.0)
    va = b.build_action_view(snap, "p2", [], None, "")
    assert vb2["self"]["position"]["x"] == va["self"]["position"]["x"]
    assert vb2["relative"]["dx"] == va["relative"]["dx"]
    assert vb2["self"]["facing"] == va["self"]["facing"]


def test_decanonicalize_plan_swaps_absolute_directions():
    plan = ActionPlan(actions=[ActionSegment(hold=["left"], press=["dashRight", "jump"], ticks=2)])
    out = decanonicalize_plan(plan, "p2")
    assert out.actions[0].hold == ["right"]
    assert out.actions[0].press == ["dashLeft", "jump"]  # jump (non-directional) untouched


def test_decanonicalize_plan_p1_noop_and_semantic_untouched():
    plan = ActionPlan(actions=[ActionSegment(hold=["back", "down"], press=["dashForward"], ticks=1)])
    p1 = decanonicalize_plan(plan, "p1")
    assert p1.actions[0].hold == ["back", "down"]  # back/toward are semantic, never mirrored
    assert p1.actions[0].press == ["dashForward"]
    # dashForward is relative-to-facing (semantic), so p2 must NOT flip it either
    p2 = decanonicalize_plan(plan, "p2")
    assert p2.actions[0].press == ["dashForward"]
