"""User-configured model store (name / wire model / base URL / API key).

Persisted to a gitignored JSON file so secrets never enter the repo and are
never exposed to the browser — `list()` returns `has_key`, not the key itself.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_PATH = _DATA_DIR / "custom_models.json"


class CustomModelStore:
    """In-memory + on-disk store of user-added OpenAI-compatible models.

    Each entry: {model_id, label, model, base_url, api_key, extra_body?}.
    `api_key` lives only here (gitignored) and is never serialized outward.
    """

    def __init__(self, path: Path = _PATH) -> None:
        self.path = path
        self._models: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._models = data
        except (json.JSONDecodeError, OSError):
            self._models = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._models, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def list(self) -> list[dict]:
        """Public entries for the browser — never include the API key."""
        return [
            {
                "model_id": mid,
                "label": m.get("label", mid),
                "model": m.get("model", ""),
                "base_url": m.get("base_url", ""),
                "custom": True,
                "has_key": bool(m.get("api_key")),
                "api_style": m.get("api_style") or infer_api_style(m.get("base_url", "")),
            }
            for mid, m in self._models.items()
        ]

    def get(self, model_id: str) -> dict | None:
        return self._models.get(model_id)

    def upsert(
        self,
        model_id: str,
        label: str,
        model: str,
        base_url: str,
        api_key: str | None,
        extra_body: dict | None = None,
        api_style: str = "chat",
    ) -> dict:
        entry = self._models.get(model_id, {})
        entry["label"] = label or model
        entry["model"] = model
        entry["base_url"] = base_url
        entry["api_style"] = api_style if api_style in ("chat", "responses") else "chat"
        if api_key:  # blank on edit keeps the existing key
            entry["api_key"] = api_key
        if extra_body:
            entry["extra_body"] = extra_body
        else:
            entry.pop("extra_body", None)
        self._models[model_id] = entry
        self._save()
        return entry

    def remove(self, model_id: str) -> bool:
        if model_id not in self._models:
            return False
        del self._models[model_id]
        self._save()
        return True


def slugify(text: str) -> str:
    """Safe model_id component from a wire model name."""
    slug = re.sub(r"[^a-z0-9\-]+", "-", text.lower()).strip("-")
    return slug or "model"


def infer_api_style(base_url: str) -> str:
    """Guess the endpoint style from the URL suffix (no explicit flag needed)."""
    return "responses" if (base_url or "").rstrip("/").endswith("/responses") else "chat"


custom_store = CustomModelStore()
