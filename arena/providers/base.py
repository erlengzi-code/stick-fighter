"""Provider abstractions and model specs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ModelSpec:
    model_id: str        # registry key, e.g. "deepseek:chat"
    label: str
    base_url: str
    model: str           # wire model name sent to the provider
    api_key_env: str     # env var holding the secret
    is_bot: bool = False
    extra_body: dict = field(default_factory=dict)  # provider-specific params (e.g. disable thinking)
    api_style: str = "chat"  # "chat" -> /chat/completions, "responses" -> /responses


@dataclass
class ModelCallUsage:
    model_id: str
    start_ms: float
    end_ms: float
    ok: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str = ""


class ProviderError(Exception):
    pass


class Provider(ABC):
    """A raw model/bot call. Returns parsed JSON (dict) or raises ProviderError."""

    @abstractmethod
    async def complete_json(
        self,
        system: str,
        user: str,
        *,
        timeout_s: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        raise NotImplementedError
