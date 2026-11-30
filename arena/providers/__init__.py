"""AI Arena model providers — API adapters, timeout/cost metering.

API keys live in server env vars only; they are never exposed to the browser.
"""

from arena.providers.base import ModelSpec, Provider
from arena.providers.registry import ModelRegistry
from arena.providers.openai_compat import OpenAICompatProvider

__all__ = ["ModelSpec", "Provider", "ModelRegistry", "OpenAICompatProvider"]
