"""ModelRegistry — the list of selectable competitors (no secrets)."""

from __future__ import annotations

from arena.providers.base import ModelSpec
from arena.providers.custom import custom_store, infer_api_style

# OpenAI-compatible providers first (design doc: "OpenAI-compatible 优先").
# `rulebot` is a deterministic in-process opponent that needs no API key.
MODEL_SPECS: dict[str, ModelSpec] = {
    "rulebot": ModelSpec(
        model_id="rulebot", label="Rule Bot · 均衡 (no API)",
        base_url="", model="rulebot", api_key_env="", is_bot=True,
    ),
    "rulebot:aggressive": ModelSpec(
        model_id="rulebot:aggressive", label="Rule Bot · 进攻 (no API)",
        base_url="", model="rulebot", api_key_env="", is_bot=True,
    ),
    "rulebot:defensive": ModelSpec(
        model_id="rulebot:defensive", label="Rule Bot · 防守 (no API)",
        base_url="", model="rulebot", api_key_env="", is_bot=True,
    ),
    "deepseek:chat": ModelSpec(
        model_id="deepseek:chat", label="DeepSeek V4 Flash (ds)",
        base_url="https://api.deepseek.com/v1", model="deepseek-v4-flash",
        api_key_env="DEEPSEEK_API_KEY",
        extra_body={"thinking": {"type": "disabled"}},
    ),
    "doubao:seed-2-1-turbo": ModelSpec(
        model_id="doubao:seed-2-1-turbo", label="Doubao Seed 2.1 Turbo (ark)",
        base_url="https://ark.cn-beijing.volces.com/api/v3", model="doubao-seed-2-1-turbo-260628",
        api_key_env="ARK_API_KEY",
        extra_body={"thinking": {"type": "disabled"}},
    ),
    "doubao:seed-2-1-pro": ModelSpec(
        model_id="doubao:seed-2-1-pro", label="Doubao Seed 2.1 Pro (ark)",
        base_url="https://ark.cn-beijing.volces.com/api/v3", model="doubao-seed-2-1-pro-260915",
        api_key_env="ARK_API_KEY",
        extra_body={"thinking": {"type": "disabled"}},
    ),
    "openai:gpt-4o-mini": ModelSpec(
        model_id="openai:gpt-4o-mini", label="GPT-4o mini",
        base_url="https://api.openai.com/v1", model="gpt-4o-mini",
        api_key_env="OPENAI_API_KEY",
    ),
    "qwen:plus": ModelSpec(
        model_id="qwen:plus", label="Qwen Plus",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1", model="qwen-plus",
        api_key_env="QWEN_API_KEY",
    ),
}


class ModelRegistry:
    def list(self) -> list[dict]:
        """Public model list for the browser — never includes keys."""
        builtin = [
            {"model_id": s.model_id, "label": s.label, "is_bot": s.is_bot}
            for s in MODEL_SPECS.values()
        ]
        return builtin + custom_store.list()

    def get(self, model_id: str) -> ModelSpec:
        if model_id in MODEL_SPECS:
            return MODEL_SPECS[model_id]
        entry = custom_store.get(model_id)
        if entry is None:
            raise KeyError(f"unknown model_id {model_id!r}")
        return ModelSpec(
            model_id=model_id,
            label=entry.get("label", model_id),
            base_url=entry.get("base_url", ""),
            model=entry.get("model", ""),
            api_key_env="",
            is_bot=False,
            extra_body=entry.get("extra_body") or {},
            api_style=entry.get("api_style") or infer_api_style(entry.get("base_url", "")),
        )

    def api_key(self, model_id: str) -> str | None:
        """Resolved secret for a custom model; built-ins return None (env-based)."""
        entry = custom_store.get(model_id)
        return entry.get("api_key") if entry else None
