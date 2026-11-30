"""Keep a missing model credential from producing a full idle replay."""

import pytest
from litestar.exceptions import HTTPException

from arena.api.routes import MatchStore
from arena.events.stats import Stats
from arena.schemas import CombatEvent
from arena.storage.repo import ArenaRepo


def test_missing_model_key_is_reported_before_match_creation(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    store = MatchStore(repo=ArenaRepo(tmp_path / "arena.db"))
    with pytest.raises(HTTPException) as caught:
        store.create({"competitor_a": "openai:gpt-4o-mini", "competitor_b": "rulebot"})
    assert caught.value.status_code == 400
    assert "missing API key" in caught.value.detail
    assert store.list() == []
    assert store.repo.list_matches() == []


def test_attack_start_and_hit_rates_have_distinct_meanings():
    stats = Stats()
    stats.record_decision("p1", True)
    stats.record_decision("p1", True)
    stats.record_event(CombatEvent(type="attack_started", tick=1, actor="p1"))
    side = stats.final()["p1"]
    assert side["attack_start_rate"] == 0.5
    assert side["attack_hit_rate"] == 0
