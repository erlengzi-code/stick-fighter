"""TacticalAgent — low-frequency tactic + memory updates (design doc section 6.1)."""

from __future__ import annotations

import json

from arena.agents.prompts import TACTIC_SYSTEM, TACTIC_USER
from arena.agents.schemas import TacticOutput
from arena.providers.base import Provider


class TacticalAgent:
    def __init__(self, provider: Provider, *, timeout_s: float, max_tokens: int) -> None:
        self.provider = provider
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens

    async def decide(self, view: dict) -> TacticOutput:
        user = TACTIC_USER.format(view_json=json.dumps(view, ensure_ascii=False))
        data = await self.provider.complete_json(
            TACTIC_SYSTEM, user,
            timeout_s=self.timeout_s,
            max_tokens=self.max_tokens,
        )
        return TacticOutput.model_validate(data)
