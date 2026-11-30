"""OpenAI-compatible provider (DeepSeek / OpenAI / Qwen / …) via httpx.

Requests JSON output, extracts it robustly, and meters usage.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from arena.providers.base import ModelSpec, Provider, ProviderError


def _extract_json(text: str) -> dict[str, Any]:
    """Parse JSON from a model reply, tolerating fenced code blocks."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [line for line in lines if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise ProviderError("model output is not JSON")


def _resolve_url(base_url: str, style: str) -> str:
    """Full endpoint URL. Accepts a bare base (``.../api/v3``) or a full URL
    (``.../api/v3/responses``); the latter is used as-is."""
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions") or base.endswith("/responses"):
        return base
    suffix = "/responses" if style == "responses" else "/chat/completions"
    return base + suffix


class OpenAICompatProvider(Provider):
    def __init__(self, spec: ModelSpec, api_key: str | None = None) -> None:
        self.spec = spec
        self.api_key = api_key or os.environ.get(spec.api_key_env, "")

    async def complete_json(
        self,
        system: str,
        user: str,
        *,
        timeout_s: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise ProviderError(f"missing API key for {self.spec.model_id} (env {self.spec.api_key_env})")

        payload = {
            "model": self.spec.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.5,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        payload.update(self.spec.extra_body)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    _resolve_url(self.spec.base_url, "chat"),
                    json=payload,
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {timeout_s}s") from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"HTTP {exc.response.status_code}: {exc.response.text[:200]}") from exc

        content = data["choices"][0]["message"]["content"]
        return _extract_json(content)


def _extract_responses_text(data: dict[str, Any]) -> str:
    """Collect the assistant text from an OpenAI Responses API reply.

    The Responses API nests the answer under ``output[].content[]`` items of
    type ``output_text`` (thinking models also emit ``reasoning`` items, which
    we skip).
    """
    parts: list[str] = []
    for item in data.get("output", []):
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") in ("output_text", "text"):
                    parts.append(c.get("text", ""))
    return "\n".join(p for p in parts if p)


class ResponsesProvider(Provider):
    """OpenAI Responses API adapter (``/responses``, ``input``/``output`` shape)."""

    def __init__(self, spec: ModelSpec, api_key: str | None = None) -> None:
        self.spec = spec
        self.api_key = api_key or os.environ.get(spec.api_key_env, "")

    async def complete_json(
        self,
        system: str,
        user: str,
        *,
        timeout_s: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise ProviderError(f"missing API key for {self.spec.model_id} (env {self.spec.api_key_env})")

        payload = {
            "model": self.spec.model,
            "input": [
                {"role": "system", "content": [{"type": "input_text", "text": system}]},
                {"role": "user", "content": [{"type": "input_text", "text": user}]},
            ],
            "max_output_tokens": max_tokens,
            "text": {"format": {"type": "json_object"}},
        }
        payload.update(self.spec.extra_body)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    _resolve_url(self.spec.base_url, "responses"),
                    json=payload,
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout after {timeout_s}s") from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"HTTP {exc.response.status_code}: {exc.response.text[:200]}") from exc

        return _extract_json(_extract_responses_text(data))
