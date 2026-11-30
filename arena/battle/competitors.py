"""Competitor wrappers — uniform decision interface over bots and LLMs.

Both expose the same two async methods so the orchestrator treats every
competitor identically:

    decide_action(view, snapshot_id) -> ActionPlan
    decide_tactic(view) -> TacticOutput
"""

from __future__ import annotations

from arena.actions.schema import ActionPlan
from arena.agents.action import ActionAgent
from arena.agents.rulebot import RuleBot
from arena.agents.schemas import TacticOutput
from arena.agents.tactical import TacticalAgent
from arena.config import ArenaConfig
from arena.providers.base import ModelSpec
from arena.providers.openai_compat import OpenAICompatProvider, ResponsesProvider


class Competitor:
    model_id: str = ""
    label: str = ""
    is_bot: bool = False

    async def decide_action(self, view: dict, snapshot_id: str) -> ActionPlan:  # pragma: no cover
        raise NotImplementedError

    async def decide_tactic(self, view: dict) -> TacticOutput:  # pragma: no cover
        raise NotImplementedError


class RuleBotCompetitor(Competitor):
    def __init__(self, style: str = "balanced", window_ticks: int = 10) -> None:
        self.model_id = "rulebot" if style == "balanced" else f"rulebot:{style}"
        self.label = f"RuleBot ({style})"
        self.is_bot = True
        self._bot = RuleBot(style=style, window_ticks=window_ticks)

    async def decide_action(self, view: dict, snapshot_id: str) -> ActionPlan:
        return await self._bot.decide_action(view, snapshot_id)

    async def decide_tactic(self, view: dict) -> TacticOutput:
        return await self._bot.decide_tactic(view)


class LLMCompetitor(Competitor):
    def __init__(self, spec: ModelSpec, config: ArenaConfig, api_key: str | None = None) -> None:
        self.model_id = spec.model_id
        self.label = spec.label
        self.is_bot = spec.is_bot
        provider = (
            ResponsesProvider(spec, api_key)
            if spec.api_style == "responses"
            else OpenAICompatProvider(spec, api_key)
        )
        self.has_api_key = bool(provider.api_key)
        self._action = ActionAgent(
            provider,
            timeout_s=config.llm_action_timeout_s,
            max_tokens=config.max_output_tokens_action,
            window_ticks=config.decision_window_ticks,
            max_segments=config.max_segments_per_plan,
        )
        self._tactical = TacticalAgent(
            provider,
            timeout_s=config.llm_tactic_timeout_s,
            max_tokens=config.max_output_tokens_tactic,
        )

    async def decide_action(self, view: dict, snapshot_id: str) -> ActionPlan:
        return await self._action.decide(view, snapshot_id)

    async def decide_tactic(self, view: dict) -> TacticOutput:
        return await self._tactical.decide(view)


def build_competitor(model_id: str, config: ArenaConfig) -> Competitor:
    """Build a competitor from a registry key. `rulebot[:style]` needs no API key."""
    if model_id == "rulebot" or model_id.startswith("rulebot:"):
        style = model_id.split(":", 1)[1] if ":" in model_id else "balanced"
        return RuleBotCompetitor(style=style, window_ticks=config.decision_window_ticks)

    from arena.providers.registry import ModelRegistry
    reg = ModelRegistry()
    spec = reg.get(model_id)
    return LLMCompetitor(spec, config, api_key=reg.api_key(model_id))
