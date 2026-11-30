"""A displayed replay must match the authoritative input sequence."""

import asyncio
import copy

from arena.adapters.stick_fighter import StickFighterAdapter
from arena.battle.orchestrator import BattleOrchestrator
from arena.config import ArenaConfig
from arena.events.verify import verify_replay
from arena.schemas import CompetitorConfig, MatchConfig


def test_saved_replay_recomputes_and_detects_tampering(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    orch = BattleOrchestrator(
        MatchConfig(
            match_id="verified-match",
            competitor_a=CompetitorConfig(model_id="rulebot"),
            competitor_b=CompetitorConfig(model_id="rulebot:aggressive"),
        ),
        ArenaConfig(max_round_ticks=30),
    )
    asyncio.run(orch.run())
    replay = orch.replay.to_dict()
    assert replay["simulation"]["decision_window_ticks"] == 3
    assert replay["simulation"]["ruleset_version"] == 4
    assert verify_replay(replay)

    damaged = copy.deepcopy(replay)
    damaged["frames"][0]["p1"]["hp"] -= 1
    assert not verify_replay(damaged)

    wrong_winner = copy.deepcopy(replay)
    wrong_winner["result"]["winner"] = "p1" if replay["result"]["winner"] != "p1" else "p2"
    assert not verify_replay(wrong_winner)


def test_replay_recorded_before_ultimate_resource_still_verifies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    orch = BattleOrchestrator(
        MatchConfig(
            match_id="legacy-replay",
            competitor_a=CompetitorConfig(model_id="rulebot"),
            competitor_b=CompetitorConfig(model_id="rulebot:aggressive"),
        ),
        ArenaConfig(max_round_ticks=30),
    )
    orch.adapter = StickFighterAdapter("legacy-replay", ruleset_version=1)
    orch.replay.simulation.pop("ruleset_version")
    asyncio.run(orch.run())
    replay = orch.replay.to_dict()
    for frame in replay["frames"]:
        for side in ("p1", "p2"):
            frame[side].pop("ultimate_uses_left")
            frame[side].pop("ultimate_cooldown")
    assert verify_replay(replay)

    replay["frames"][0]["p1"]["hp"] -= 1
    assert not verify_replay(replay)
