"""Integration tests — headless rule-bot matches and fairness guarantees."""

import asyncio

from arena.battle.orchestrator import BattleOrchestrator
from arena.config import ArenaConfig
from arena.schemas import CompetitorConfig, MatchConfig


def _mk(mid, a="rulebot", b="rulebot:aggressive", seed=0, **kw):
    return BattleOrchestrator(
        MatchConfig(
            match_id=mid,
            competitor_a=CompetitorConfig(model_id=a),
            competitor_b=CompetitorConfig(model_id=b),
            seed=seed,
        ),
        ArenaConfig(**kw),
    )


def _run(orch):
    return asyncio.run(orch.run())


def test_resolve_back_toward_directions():
    """Semantic back/toward resolve to absolute left/right from facing."""
    from arena.adapters.stick_fighter import StickFighterAdapter

    assert StickFighterAdapter._resolve_dir({"back"}, 1) == {"left"}
    assert StickFighterAdapter._resolve_dir({"toward"}, 1) == {"right"}
    assert StickFighterAdapter._resolve_dir({"back"}, -1) == {"right"}
    assert StickFighterAdapter._resolve_dir({"toward"}, -1) == {"left"}
    # Absolute directions pass through untouched
    assert StickFighterAdapter._resolve_dir({"left", "down"}, 1) == {"left", "down"}


def test_full_rulebot_match_completes():
    orch = _mk("m1")
    result = _run(orch)
    assert orch.status == "FINISHED"
    assert result.winner in ("p1", "p2", "draw")
    assert result.end_reason in ("ko", "timeout")
    assert result.stats
    assert orch.window_count > 0
    assert orch.events.events       # real combat events collected
    assert orch.replay.frames       # per-tick frames recorded


def test_match_is_deterministic():
    r1 = _run(_mk("m1", seed=123))
    r2 = _run(_mk("m1", seed=123))
    assert r1.winner == r2.winner
    assert r1.end_reason == r2.end_reason
    assert r1.stats == r2.stats
    assert r1.rounds == r2.rounds


def test_tick_budget_timeout_ends_match():
    orch = _mk("m2", max_round_ticks=40)
    result = _run(orch)
    # Decision windows are atomic, so the loop may overshoot the budget by less
    # than one full window before is_over() trips.
    assert orch.adapter.tick <= 40 + orch.config.decision_window_ticks
    assert result.end_reason in ("ko", "timeout")


def test_20_matches_no_deadlock():
    for i in range(20):
        result = _run(_mk(f"m{i}"))
        assert result.winner in ("p1", "p2", "draw")


def test_invalid_plan_neutralized():
    from arena.actions.schema import ActionPlan, ActionSegment
    from arena.agents.schemas import MemoryPatch, TacticOutput

    class Broken:
        model_id = "broken"
        label = "broken"
        is_bot = True

        async def decide_action(self, view, snapshot_id):
            return ActionPlan(snapshot_id=snapshot_id, actions=[
                ActionSegment(hold=["left", "right"], ticks=5)])

        async def decide_tactic(self, view):
            return TacticOutput(tactic="x", goal="", reason="", memory_patch=MemoryPatch())

    orch = _mk("m9")
    orch.competitors["p1"] = Broken()
    plan, ok, _ = asyncio.run(orch._decide_action("p1", {}, "sid"))
    assert ok is False
    assert plan.actions[0].hold == []      # neutralized
    assert plan.actions[0].press == []


def _drive(adapter, dist, a1, a2, frames=25):
    adapter.engine.p1.x = 400.0
    adapter.engine.p2.x = 400.0 + dist
    kinds: list[str] = []
    frame = adapter.step_both(1 / 60, {a1}, {a1}, {a2}, {a2})
    kinds += [e["type"] for e in frame["events"]]
    for _ in range(frames):
        frame = adapter.step_both(1 / 60, set(), set(), set(), set())
        kinds += [e["type"] for e in frame["events"]]
    return kinds


def test_clash_vs_simultaneous_trade_are_distinguished():
    """Both fighters damaging each other on the same tick is a *clash* only when
    their attack hitboxes actually collide; a punch-vs-kick trade (different
    heights, no overlap) must be recorded as two hits, not one clash."""
    from arena.adapters.stick_fighter import StickFighterAdapter

    # Hitboxes collide → clash.
    assert "clash" in _drive(StickFighterAdapter("m"), 40, "lightPunch", "lightPunch")
    # No overlap → a genuine trade → two landed hits, no clash.
    trade = _drive(StickFighterAdapter("m"), 40, "mediumPunch", "mediumKick")
    assert "clash" not in trade
    assert trade.count("attack_hit") == 2


def test_20hz_replay_subframes_preserve_short_attack_pose_and_source():
    """A 0.15s decision window must retain 60Hz hit frames for replay rendering."""
    from arena.adapters.stick_fighter import StickFighterAdapter

    adapter = StickFighterAdapter("subframe-replay")
    adapter.engine.p1.x = 400.0
    adapter.engine.p2.x = 440.0
    adapter.step_both(0.05, set(), {"mediumPunch"}, set(), {"mediumKick"})
    frame = adapter.step_both(0.05, set(), set(), set(), set())

    assert len(frame["subframes"]) == 3
    hits = [event for event in frame["events"] if event["type"] == "attack_hit"]
    assert {(event["actor"], event["attack"]) for event in hits} == {
        ("p1", "mediumPunch"), ("p2", "mediumKick")
    }
    hit_substeps = {event["substep"] for event in hits}
    for subframe in frame["subframes"]:
        if subframe["substep"] not in hit_substeps:
            continue
        # Resolution clears current_attack immediately; the replay visual must
        # still show the exact attack pose that caused the recorded hit.
        assert subframe["visual"]["p1"]["current_attack"] == "mediumPunch"
        assert subframe["visual"]["p2"]["current_attack"] == "mediumKick"


def test_p2_tactic_hp_baseline_uses_own_hp_first():
    orch = _mk("tactic-hp-baseline")
    orch.adapter.engine.p1.health = 95.0
    orch.adapter.engine.p2.health = 60.0
    snapshot = orch.adapter.snapshot(300)
    asyncio.run(orch._do_tactic_refresh("p2", snapshot, []))
    assert orch._tactic_hp["p2"] == (60.0, 95.0)
    assert orch._tactic_refresh_count["p2"] == 1
    asyncio.run(orch._refresh_tactics(snapshot, []))
    assert orch._tactic_refresh_count["p2"] == 1
