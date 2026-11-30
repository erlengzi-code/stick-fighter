"""AI Arena battle orchestration — competitors and the synchronous match loop."""

from arena.battle.competitors import Competitor, LLMCompetitor, RuleBotCompetitor, build_competitor
from arena.battle.orchestrator import BattleOrchestrator

__all__ = [
    "Competitor",
    "LLMCompetitor",
    "RuleBotCompetitor",
    "build_competitor",
    "BattleOrchestrator",
]
