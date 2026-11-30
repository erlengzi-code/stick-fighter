"""Arena REST + WebSocket route handlers and in-memory MatchStore."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from litestar import MediaType, Router, delete, get, post, websocket
from litestar.connection import WebSocket
from litestar.exceptions import HTTPException
from litestar.response import Response
from litestar.static_files import create_static_files_router

from arena.battle.orchestrator import BattleOrchestrator
from arena.providers.custom import custom_store, slugify
from arena.providers.registry import ModelRegistry
from arena.schemas import CompetitorConfig, MatchConfig
from arena.storage.repo import ArenaRepo


_MATCH_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def _valid_match_id(match_id: str) -> bool:
    return bool(_MATCH_ID_RE.fullmatch(match_id))


class MatchStore:
    """In-memory registry of running/finished orchestrators + SQLite persistence."""

    def __init__(self, repo: ArenaRepo | None = None) -> None:
        self._matches: dict[str, BattleOrchestrator] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self.repo = repo or ArenaRepo()

    def create(self, body: dict) -> MatchConfig:
        if "competitor_a" not in body or "competitor_b" not in body:
            raise HTTPException(status_code=400, detail="competitor_a and competitor_b are required")
        # Reject unknown model ids early (except rulebot styles)
        _validate_model_id(body["competitor_a"])
        _validate_model_id(body["competitor_b"])

        match_id = body.get("match_id") or f"m{uuid4().hex[:12]}"
        if not isinstance(match_id, str) or not _valid_match_id(match_id):
            raise HTTPException(status_code=400, detail="invalid match_id")
        if match_id in self._matches or self.repo.get_match(match_id) is not None:
            raise HTTPException(status_code=409, detail="match_id already exists")
        cfg = MatchConfig(
            match_id=match_id,
            competitor_a=CompetitorConfig(model_id=body["competitor_a"], label=body.get("label_a", "")),
            competitor_b=CompetitorConfig(model_id=body["competitor_b"], label=body.get("label_b", "")),
            seed=int(body.get("seed", 0)),
            engine_commit=body.get("engine_commit", ""),
        )
        orch = BattleOrchestrator(cfg)
        missing_keys = sorted({
            comp.model_id for comp in orch.competitors.values()
            if not comp.is_bot and not comp.has_api_key
        })
        if missing_keys:
            raise HTTPException(status_code=400, detail="missing API key for " + ", ".join(missing_keys))
        self._matches[match_id] = orch
        self.repo.insert_match(cfg)
        return cfg

    def get(self, match_id: str) -> BattleOrchestrator | None:
        return self._matches.get(match_id)

    def start(self, match_id: str) -> BattleOrchestrator:
        orch = self._matches.get(match_id)
        if orch is None:
            raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
        task = self._tasks.get(match_id)
        if task is None or task.done():
            self._tasks[match_id] = asyncio.create_task(self._run_and_persist(orch))
        return orch

    async def _run_and_persist(self, orch: BattleOrchestrator) -> None:
        result = await orch.run()
        self.repo.set_status(orch.match_id, orch.status)
        self.repo.finalize_match(orch.match_id, result)
        self.repo.insert_events(orch.match_id, orch.events.serialized())

    def list(self) -> list[dict]:
        return [
            {
                "match_id": o.match_id,
                "status": o.status,
                "config": o.match.model_dump(),
                "result": o.result.model_dump() if o.result else None,
            }
            for o in self._matches.values()
        ]


def _validate_model_id(model_id: str) -> None:
    if model_id == "rulebot" or model_id.startswith("rulebot:"):
        return
    try:
        ModelRegistry().get(model_id)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"unknown model_id {model_id!r}") from exc


# Shared store instance (the standalone app and server.py wiring both use this).
store = MatchStore()


# ── REST handlers ─────────────────────────────────────────────
@get("/api/arena/models")
async def arena_models() -> dict:
    return {"models": ModelRegistry().list()}


@post("/api/arena/models")
async def arena_upsert_model(data: dict[str, Any]) -> dict:
    model = (data.get("model") or "").strip()
    base_url = (data.get("base_url") or "").strip()
    label = (data.get("label") or "").strip()
    api_key = (data.get("api_key") or "").strip()
    model_id = (data.get("model_id") or "").strip()

    if not model or not base_url:
        raise HTTPException(status_code=400, detail="model and base_url are required")

    if model_id:
        if not model_id.startswith("custom-"):
            raise HTTPException(status_code=400, detail="only custom models can be edited")
        if custom_store.get(model_id) is None:
            raise HTTPException(status_code=404, detail=f"model {model_id!r} not found")
    else:
        if not api_key:
            raise HTTPException(status_code=400, detail="api_key is required for a new model")
        model_id = f"custom-{slugify(model)}"

    extra_body = {"thinking": {"type": "disabled"}} if data.get("disable_thinking") else None
    api_style = data.get("api_style") or "chat"
    custom_store.upsert(model_id, label, model, base_url, api_key or None, extra_body, api_style=api_style)

    # Return the public view (never the API key).
    public = next((m for m in custom_store.list() if m["model_id"] == model_id), None)
    return {"model_id": model_id, "model": public or {"model_id": model_id, "label": label or model}}


@delete("/api/arena/models/{model_id:str}", status_code=200)
async def arena_delete_model(model_id: str) -> dict:
    if not model_id.startswith("custom-"):
        raise HTTPException(status_code=400, detail="only custom models can be deleted")
    if not custom_store.remove(model_id):
        raise HTTPException(status_code=404, detail=f"model {model_id!r} not found")
    return {"ok": True}


@get("/api/arena/matches")
async def arena_list() -> dict:
    return {"matches": store.list()}


@post("/api/arena/matches")
async def arena_create(data: dict[str, Any]) -> dict:
    cfg = store.create(data)
    return {"match_id": cfg.match_id, "config": cfg.model_dump()}


@post("/api/arena/matches/{match_id:str}/start")
async def arena_start(match_id: str) -> dict:
    orch = store.start(match_id)
    return {"match_id": match_id, "status": orch.status, "tick": orch.adapter.tick}


@post("/api/arena/matches/{match_id:str}/cancel")
async def arena_cancel(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    orch.cancel()
    return {"match_id": match_id, "status": "CANCELLING"}


@post("/api/arena/matches/{match_id:str}/pause")
async def arena_pause(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    orch.pause()
    return {"match_id": match_id, "status": orch.status}


@post("/api/arena/matches/{match_id:str}/resume")
async def arena_resume(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    orch.resume()
    return {"match_id": match_id, "status": orch.status}


@get("/api/arena/matches/{match_id:str}")
async def arena_get(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    return {
        "match_id": match_id,
        "status": orch.status,
        "tick": orch.adapter.tick,
        "max_tick": orch.config.max_round_ticks,
        "round_timer": orch.adapter.engine.round_timer,
        "config": orch.match.model_dump(),
        "result": orch.result.model_dump() if orch.result else None,
        "tactics": orch.tactics,
        "decisions": [
            {
                "side": d["side"],
                "tick": d.get("tick"),
                "ok": d["ok"],
                "latency_ms": d.get("latency_ms"),
                "reason": (d.get("plan") or {}).get("reason", ""),
                "hp": d.get("hp"),
            }
            for d in orch.replay.decisions
        ],
    }


@get("/api/arena/matches/{match_id:str}/events")
async def arena_events(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    return {"events": orch.events.serialized()}


@get("/api/arena/matches/{match_id:str}/replay")
async def arena_replay(match_id: str) -> dict:
    orch = store.get(match_id)
    if orch is None:
        raise HTTPException(status_code=404, detail=f"match {match_id!r} not found")
    return orch.replay.to_dict()


# ── Saved history (persisted across server restarts) ─────────
@get("/api/arena/history")
async def arena_history() -> dict:
    replay_dir = Path("replays")
    matches = []
    for m in store.repo.list_matches(limit=200):
        mid = m.get("match_id")
        m["has_replay"] = (replay_dir / f"{mid}.json").exists()
        matches.append(m)
    return {"matches": matches}


@get("/api/arena/history/{match_id:str}")
async def arena_history_replay(match_id: str) -> dict:
    if not _valid_match_id(match_id):
        raise HTTPException(status_code=400, detail="invalid match_id")
    path = Path("replays") / f"{match_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"replay {match_id!r} not found")
    return json.loads(path.read_text(encoding="utf-8"))


# ── WebSocket ─────────────────────────────────────────────────
@websocket("/ws/arena/matches/{match_id:str}")
async def arena_ws(socket: WebSocket, match_id: str) -> None:
    await socket.accept()
    orch = store.get(match_id)
    if orch is None:
        await socket.send_json({"type": "error", "match_id": match_id,
                                "payload": {"reason": "not found"}})
        await socket.close()
        return

    async def sink(message: dict) -> None:
        await socket.send_json(message)

    orch.subscribe(sink)
    # Snapshot the current state through the normal publish path (gets seq).
    await orch.broadcast_state()
    if orch.result is not None:
        await socket.send_json({
            "type": "match_finished",
            "match_id": match_id,
            "seq": orch._seq,
            "tick": orch.adapter.tick,
            "payload": orch.result_message(),
        })
    try:
        while True:
            await socket.receive()  # hold until client disconnects
    except Exception:
        pass
    finally:
        orch.unsubscribe(sink)


arena_router = Router(
    path="",
    route_handlers=[
        arena_models,
        arena_upsert_model,
        arena_delete_model,
        arena_list,
        arena_create,
        arena_start,
        arena_cancel,
        arena_pause,
        arena_resume,
        arena_get,
        arena_events,
        arena_replay,
        arena_history,
        arena_history_replay,
        arena_ws,
    ],
)


# ── Spectator page ─────────────────────────────────────────────
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_SPECTATOR_PATH = _STATIC_DIR / "index.html"

# Serve arena static assets (background / character PNGs) at /arena/static/*.
arena_static_router = create_static_files_router(path="/arena/static", directories=[_STATIC_DIR])


def spectator_html() -> str:
    return _SPECTATOR_PATH.read_text(encoding="utf-8")


@get("/arena", media_type=MediaType.HTML)
async def arena_index() -> Response:
    return Response(
        content=spectator_html(),
        media_type=MediaType.HTML,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )
