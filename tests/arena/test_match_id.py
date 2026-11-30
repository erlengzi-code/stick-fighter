"""Match ids must be safe replay filenames and cannot replace past matches."""

import pytest
from litestar.exceptions import HTTPException

from arena.api.routes import MatchStore
from arena.storage.repo import ArenaRepo


def test_match_id_is_safe_and_unique(tmp_path):
    store = MatchStore(repo=ArenaRepo(tmp_path / "arena.db"))
    body = {"competitor_a": "rulebot", "competitor_b": "rulebot"}
    for bad in ("../outside", r"..\outside", "space name", "", "x" * 65):
        if not bad:
            continue  # empty ids intentionally request a generated id
        with pytest.raises(HTTPException) as caught:
            store.create({**body, "match_id": bad})
        assert caught.value.status_code == 400

    store.create({**body, "match_id": "safe-match_1"})
    with pytest.raises(HTTPException) as duplicate:
        store.create({**body, "match_id": "safe-match_1"})
    assert duplicate.value.status_code == 409
