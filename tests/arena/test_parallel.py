"""Regression for simultaneous background model calls at a 0.15 s window."""

import asyncio

from arena.actions.validator import neutral_plan
from arena.agents.schemas import TacticOutput
from arena.battle.orchestrator import BattleOrchestrator
from arena.config import ArenaConfig
from arena.schemas import CompetitorConfig, MatchConfig


def test_both_phases_start_together_and_simulation_waits_for_both():
    orch = BattleOrchestrator(
        MatchConfig(
            match_id="parallel-window",
            competitor_a=CompetitorConfig(model_id="rulebot"),
            competitor_b=CompetitorConfig(model_id="rulebot"),
        ),
        ArenaConfig(),
    )
    assert orch.config.decision_window_ticks == 3

    async def exercise():
        entered = {"tactic": set(), "action": set()}
        both_entered = {phase: asyncio.Event() for phase in entered}
        release = {phase: asyncio.Event() for phase in entered}

        class WaitingModel:
            is_bot = False

            def __init__(self, side):
                self.side = side
                self.model_id = side
                self.label = side

            async def decide_tactic(self, view):
                entered["tactic"].add(self.side)
                if len(entered["tactic"]) == 2:
                    both_entered["tactic"].set()
                await release["tactic"].wait()
                return TacticOutput(tactic="observe", goal="wait", reason="test")

            async def decide_action(self, view, snapshot_id):
                entered["action"].add(self.side)
                if len(entered["action"]) == 2:
                    both_entered["action"].set()
                await release["action"].wait()
                return neutral_plan(snapshot_id, orch.config.decision_window_ticks)

        orch.competitors = {side: WaitingModel(side) for side in ("p1", "p2")}
        task = asyncio.create_task(orch._run_window())
        await asyncio.wait_for(both_entered["tactic"].wait(), timeout=2)
        assert orch.adapter.tick == 0
        release["tactic"].set()
        await asyncio.wait_for(both_entered["action"].wait(), timeout=2)
        assert orch.adapter.tick == 0
        release["action"].set()
        await asyncio.wait_for(task, timeout=2)

    asyncio.run(exercise())
    assert orch.adapter.tick == 3
    assert len(orch.replay.decisions) == 2
    for side in ("p1", "p2"):
        stats = orch.stats.final()[side]
        assert stats["model_action_attempts"] == 1
        assert stats["model_tactic_attempts"] == 1
        assert stats["model_total_attempts"] == 2
