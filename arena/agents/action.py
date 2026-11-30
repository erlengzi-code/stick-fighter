"""ActionAgent — high-frequency action-layer decisions (design doc section 6.2)."""

from __future__ import annotations

import json

from arena.actions.schema import ActionPlan
from arena.agents.prompts import ACTION_SYSTEM, ACTION_USER
from arena.providers.base import Provider


class ActionAgent:
    def __init__(
        self,
        provider: Provider,
        *,
        timeout_s: float,
        max_tokens: int,
        window_ticks: int = 10,
        max_segments: int = 6,
    ) -> None:
        self.provider = provider
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.system = (
            ACTION_SYSTEM
            .replace("__WINDOW_TICKS__", str(window_ticks))
            .replace("__MAX_SEGMENTS__", str(max_segments))
        )

    async def decide(self, view: dict, snapshot_id: str) -> ActionPlan:
        user = ACTION_USER.format(view_json=json.dumps(view, ensure_ascii=False))
        data = await self.provider.complete_json(
            self.system, user,
            timeout_s=self.timeout_s,
            max_tokens=self.max_tokens,
        )
        plan = ActionPlan.model_validate(data)
        # Authoritative snapshot id always wins — the model's echo is untrusted.
        plan.snapshot_id = snapshot_id
        return plan
