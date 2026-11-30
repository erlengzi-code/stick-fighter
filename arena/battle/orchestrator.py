"""BattleOrchestrator — the authoritative synchronous match loop.

Lifecycle CREATED → PREPARING → RUNNING → FINISHED (FAILED / CANCELLED on
error). The inner RUNNING loop is DECIDING → SIMULATING → PUBLISHING per
decision window (design doc section 4, Appendix A).

Fairness invariants enforced here:
  * one snapshot per window, both views derived from it,
  * both action decisions collected before any tick is simulated,
  * both plans submitted to `GameEngine.tick` in the SAME tick,
  * a model's latency never lets it act before its opponent.
"""

from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable

from pydantic import ValidationError as PydanticValidationError

from arena.actions.executor import simulate_window
from arena.actions.schema import ActionPlan
from arena.actions.validator import ActionValidator, ValidationError, neutral_plan
from arena.adapters.stick_fighter import StickFighterAdapter
from arena.battle.competitors import Competitor, build_competitor
from arena.config import ArenaConfig, DEFAULT_CONFIG
from arena.events.collector import EventCollector
from arena.events.replay import ReplayWriter
from arena.events.stats import Stats
from arena.memory.tactical import TacticalMemory
from arena.observation.builder import ObservationBuilder
from arena.observation.canonical import canonicalize_view, decanonicalize_plan
from arena.providers.base import ProviderError
from arena.schemas import MatchConfig, MatchResult

Subscriber = Callable[[dict], Awaitable[None]]


class BattleOrchestrator:
    def __init__(self, match_config: MatchConfig, config: ArenaConfig | None = None) -> None:
        self.match = match_config
        self.config = config or DEFAULT_CONFIG
        self.match_id = match_config.match_id

        self.status = "CREATED"
        self.adapter = StickFighterAdapter(self.match_id, self.config.width, self.config.height)
        self.validator = ActionValidator(self.config.decision_window_ticks, self.config.max_segments_per_plan)
        self.obs = ObservationBuilder(self.config.tick_rate, self.config.recent_events_n, self.config.width)

        self.competitors: dict[str, Competitor] = {
            "p1": build_competitor(match_config.competitor_a.model_id, self.config),
            "p2": build_competitor(match_config.competitor_b.model_id, self.config),
        }

        self.events = EventCollector()
        self.stats = Stats()
        self.replay = ReplayWriter(self.match_id)
        self.replay.simulation = {
            "ruleset_version": 4,
            "tick_rate": self.config.tick_rate,
            "decision_window_ticks": self.config.decision_window_ticks,
            "width": self.config.width,
            "height": self.config.height,
            "render_rate": 60,
            "event_source": "substep_state",
        }

        self.memories: dict[str, TacticalMemory] = {
            side: TacticalMemory(self.config.max_insights, self.config.tactic_summary_max_chars)
            for side in ("p1", "p2")
        }
        self.tactics: dict[str, dict | None] = {"p1": None, "p2": None}
        self._tactic_age: dict[str, int] = {"p1": 0, "p2": 0}
        self._tactic_refresh_count: dict[str, int] = {"p1": 0, "p2": 0}
        self._pending_refresh: dict[str, bool] = {"p1": False, "p2": False}
        # (self_hp, opp_hp) at the last tactic commit — used to trigger a refresh
        # when HP shifts materially, so the goal adapts to the fight, not just time.
        self._tactic_hp: dict[str, tuple[float, float] | None] = {"p1": None, "p2": None}

        self.result: MatchResult | None = None
        self._cancel = False
        self._paused = False
        self._pause_event = asyncio.Event()
        self._pause_event.set()  # not paused initially
        self._subscribers: list[Subscriber] = []
        self._seq = 0
        self.window_count = 0

    # ── Subscription (spectators) ─────────────────────────────
    def subscribe(self, sink: Subscriber) -> None:
        if sink not in self._subscribers:
            self._subscribers.append(sink)

    def unsubscribe(self, sink: Subscriber) -> None:
        if sink in self._subscribers:
            self._subscribers.remove(sink)

    async def _publish(self, message: dict) -> None:
        message.setdefault("match_id", self.match_id)
        message["seq"] = self._seq
        self._seq += 1
        for sink in list(self._subscribers):
            try:
                await sink(message)
            except Exception:
                pass  # a dead spectator must not break the match

    async def broadcast_state(self) -> None:
        """Send the current authoritative state to all spectators (with seq)."""
        await self._publish(self.state_message())

    # ── Lifecycle ─────────────────────────────────────────────
    def cancel(self) -> None:
        self._cancel = True
        self._pause_event.set()  # wake a paused loop so it can finish cancelling

    def pause(self) -> None:
        """Stop the loop at the next window boundary; resume continues where it left off."""
        if self.status == "RUNNING" and not self._paused:
            self._paused = True
            self._pause_event.clear()
            self.status = "PAUSED"

    def resume(self) -> None:
        """Continue a paused match from its current tick."""
        if self._paused:
            self._paused = False
            self._pause_event.set()
            self.status = "RUNNING"

    def is_over(self) -> bool:
        return self.is_ko() or self.adapter.tick >= self.config.max_round_ticks

    def is_ko(self) -> bool:
        return self.adapter.engine.p1.health <= 0 or self.adapter.engine.p2.health <= 0

    async def run(self) -> MatchResult:
        if self.result is not None:
            return self.result
        self.status = "PREPARING"
        self.adapter.reset(self.match.seed)
        try:
            self.status = "RUNNING"
            await self._publish(self.state_message())
            while not self.is_over():
                if self._cancel:
                    return await self._finish("cancelled")
                await self._pause_event.wait()  # blocks while paused
                if self._cancel:
                    return await self._finish("cancelled")
                await self._run_window()
            # Distinguish KO (health hit 0) from the tick-budget timeout. The
            # engine's own `round_timer <= 0` is unreliable due to float drift
            # and would otherwise mislabel a timeout as a KO.
            end_reason = "ko" if self.is_ko() else "timeout"
            return await self._finish(end_reason)
        except Exception as exc:  # engine error / unexpected
            self.status = "FAILED"
            self.events.add_decision("ENGINE_ERROR", self.adapter.tick, reason=str(exc)[:200])
            return await self._finish("error")

    async def _finish(self, end_reason: str) -> MatchResult:
        result = self._finalize(end_reason)
        await self._publish({
            "type": "match_finished",
            "tick": self.adapter.tick,
            "payload": self.result_message(),
        })
        return result

    def _finalize(self, end_reason: str) -> MatchResult:
        if self.result is not None:
            return self.result
        self.status = {
            "ko": "FINISHED", "timeout": "FINISHED",
            "cancelled": "CANCELLED", "error": "FAILED",
        }[end_reason]
        self.result = self.adapter.result(end_reason)
        self.result.rounds = [{
            "round": 1, "winner": self.result.winner,
            "end_reason": end_reason, "tick": self.adapter.tick,
        }]
        self.result.stats = self.stats.final()
        self.replay.finalize(self.match, self.result, self.stats.final())
        try:
            self.replay.save()
        except OSError:
            pass
        return self.result

    # ── One decision window ───────────────────────────────────
    async def _run_window(self) -> None:
        cfg = self.config
        remaining = max(0, cfg.max_round_ticks - self.adapter.tick)
        snapshot = self.adapter.snapshot(remaining)
        snapshot_id = f"{self.match_id}:r{snapshot.round}:t{snapshot.tick}"
        self.window_count += 1
        recent = self.events.recent(cfg.recent_events_n)

        # 1. tactical refresh (initial + periodic + action-layer request)
        await self._refresh_tactics(snapshot, recent)

        # 2. build both action views from the SAME snapshot
        view_a = self.obs.build_action_view(
            snapshot, "p1", recent, self.tactics["p1"], self.memories["p1"].summary_text())
        view_b = self.obs.build_action_view(
            snapshot, "p2", recent, self.tactics["p2"], self.memories["p2"].summary_text())
        # Canonical frame: mirror p2's view so BOTH sides see the same frame
        # (self on the left, opponent on the right, dx > 0). The model then makes
        # the same decision on both sides; we mirror the absolute directions in
        # p2's output back below. Fixes the "left side always wins" LLM bias.
        view_b = canonicalize_view(view_b, "p2", cfg.width)

        # 3. collect both action plans in parallel — no one acts first
        (a_plan, a_ok, a_lat), (b_plan, b_ok, b_lat) = await asyncio.gather(
            self._decide_action("p1", view_a, snapshot_id),
            self._decide_action("p2", view_b, snapshot_id),
        )
        # Mirror p2's absolute directional output back to the real world
        # (left<->right in hold, dashLeft<->dashRight in press). `back`/`toward`
        # are semantic and stay as-is; swapping only whitelisted tokens keeps the
        # plan valid, so this runs after validation without re-checking.
        b_plan = decanonicalize_plan(b_plan, "p2")

        if a_plan.request_tactic_refresh:
            self._pending_refresh["p1"] = True
        if b_plan.request_tactic_refresh:
            self._pending_refresh["p2"] = True

        # 4. simulate the window — both plans enter the engine tick-by-tick
        frames = simulate_window(self.adapter, a_plan, b_plan, cfg.tick_dt, cfg.decision_window_ticks)

        # 5. collect events/stats/replay
        for frame in frames:
            for ev in self.events.add_combat(frame["events"]):
                self.stats.record_event(ev)
        self.replay.add_frames(frames)
        # 决策时双方血量（模型做决策时看到的值），供观战页逐条展示
        hp = {"p1": round(snapshot.p1.hp, 1), "p2": round(snapshot.p2.hp, 1)}
        self.replay.add_decision("p1", a_plan.model_dump(), a_ok, a_lat, snapshot.tick, hp)
        self.replay.add_decision("p2", b_plan.model_dump(), b_ok, b_lat, snapshot.tick, hp)

        # 6. publish
        await self._publish({
            "type": "frame_batch",
            "tick": snapshot.tick,
            "payload": {"frames": frames},
        })
        await self._publish({
            "type": "decision_status",
            "tick": snapshot.tick,
            "payload": {
                "p1": {"ok": a_ok, "reason": a_plan.reason, "latency_ms": a_lat},
                "p2": {"ok": b_ok, "reason": b_plan.reason, "latency_ms": b_lat},
            },
        })
        await self._publish(self.state_message())

    # ── Decisions with fair timeout / neutral fallback ────────
    async def _decide_action(self, side: str, view: dict, snapshot_id: str) -> tuple[ActionPlan, bool, float]:
        comp = self.competitors[side]
        start = time.monotonic()
        if not comp.is_bot:
            self.stats.record_model_attempt(side, "action")
        try:
            plan = await asyncio.wait_for(
                comp.decide_action(view, snapshot_id),
                timeout=self.config.llm_action_timeout_s,
            )
            self.validator.validate(plan)
            plan.snapshot_id = snapshot_id
            self.stats.record_decision(side, True)
            return plan, True, round((time.monotonic() - start) * 1000, 1)
        except asyncio.TimeoutError:
            self.stats.record_timeout(side)
            self.stats.record_decision(side, False)
            self.events.add_decision("MODEL_TIMEOUT", self.adapter.tick, actor=side, reason="action timeout")
        except (ValidationError, PydanticValidationError) as exc:
            self.stats.record_decision(side, False)
            self.events.add_decision("INVALID_ACTION_PLAN", self.adapter.tick, actor=side, reason=str(exc)[:200])
        except ProviderError as exc:
            self.stats.record_decision(side, False)
            self.events.add_decision("INVALID_JSON", self.adapter.tick, actor=side, reason=str(exc)[:200])
        except Exception as exc:
            self.stats.record_decision(side, False)
            self.events.add_decision("MODEL_ERROR", self.adapter.tick, actor=side, reason=str(exc)[:200])
        return neutral_plan(snapshot_id, self.config.decision_window_ticks), False, round((time.monotonic() - start) * 1000, 1)

    # ── Tactical refresh ──────────────────────────────────────
    async def _refresh_tactics(self, snapshot, recent) -> None:
        # A side's own HP is the other side's opponent HP, so the snapshot-level
        # HP pair drives the "material change" check for both sides.
        refreshes = []
        for side in ("p1", "p2"):
            me = snapshot.p1 if side == "p1" else snapshot.p2
            opp = snapshot.p2 if side == "p1" else snapshot.p1
            last = self._tactic_hp[side]
            hp_changed = (
                last is not None
                and (abs(me.hp - last[0]) >= self.config.tactic_hp_change_threshold
                     or abs(opp.hp - last[1]) >= self.config.tactic_hp_change_threshold)
            )
            self._tactic_age[side] += 1
            need = (
                self.tactics[side] is None
                or self._pending_refresh[side]
                or hp_changed
                or self._tactic_age[side] >= self.config.max_tactic_age_windows
            )
            self._pending_refresh[side] = False
            if need and self._tactic_refresh_count[side] < self.config.max_tactic_refresh_per_round:
                refreshes.append(self._do_tactic_refresh(side, snapshot, recent))
        if refreshes:
            await asyncio.gather(*refreshes)

    async def _do_tactic_refresh(self, side: str, snapshot, recent) -> None:
        view = self.obs.build_tactical_view(
            snapshot, side, recent,
            self.stats.battle_summary(side),
            self.tactics[side],
            self.memories[side].snapshot(),
        )
        view = canonicalize_view(view, side, self.config.width)
        comp = self.competitors[side]
        if not comp.is_bot:
            self.stats.record_model_attempt(side, "tactic")
        try:
            out = await asyncio.wait_for(
                comp.decide_tactic(view),
                timeout=self.config.llm_tactic_timeout_s,
            )
        except Exception as exc:
            self.events.add_decision(
                "TACTIC_REFRESH_FAILED", snapshot.tick, actor=side, reason=str(exc)[:200])
            return

        # Atomic boundary: tactic + memory commit together (design doc 8.2).
        ok, err = self.memories[side].apply_patch(out.memory_patch, snapshot.tick)
        if not ok:
            self.events.add_decision(
                "MEMORY_PATCH_REJECTED", snapshot.tick, actor=side, reason=err)
            return  # keep old tactic AND old memory

        self.tactics[side] = {"tactic": out.tactic, "goal": out.goal, "reason": out.reason}
        # Record the tactic commit in the replay timeline so spectators can
        # show per-tick tactic name + goal (pure additive, no logic change).
        self.replay.add_tactic(side, snapshot.tick, out.tactic, out.goal, out.reason)
        self._tactic_age[side] = 0
        self._tactic_refresh_count[side] += 1
        # Remember the HP at commit so the next material shift re-triggers a refresh.
        self._tactic_hp[side] = (snapshot.p1.hp, snapshot.p2.hp) if side == "p1" else (snapshot.p2.hp, snapshot.p1.hp)
        self.stats.record_tactic_refresh(side)
        await self._publish({
            "type": "decision_status",
            "tick": snapshot.tick,
            "payload": {side: {"ok": True, "reason": out.reason, "tactic": out.tactic}},
        })

    # ── Messages for spectators ───────────────────────────────
    def state_message(self) -> dict:
        e = self.adapter.engine
        return {
            "type": "match_state",
            "tick": self.adapter.tick,
            "payload": {
                "status": self.status,
                "tick": self.adapter.tick,
                "round_timer": e.round_timer,
                "p1": {"hp": e.p1.health, "x": e.p1.x, "y": e.p1.y, "facing": e.p1.facing,
                       "state": e.p1.state, "current_attack": e.p1.current_attack},
                "p2": {"hp": e.p2.health, "x": e.p2.x, "y": e.p2.y, "facing": e.p2.facing,
                       "state": e.p2.state, "current_attack": e.p2.current_attack},
                "tactics": self.tactics,
                "models": {
                    "p1": {"model_id": self.competitors["p1"].model_id, "label": self.competitors["p1"].label},
                    "p2": {"model_id": self.competitors["p2"].model_id, "label": self.competitors["p2"].label},
                },
            },
        }

    def result_message(self) -> dict:
        if self.result is None:
            return {}
        return {
            "winner": self.result.winner,
            "end_reason": self.result.end_reason,
            "rounds": self.result.rounds,
            "stats": self.result.stats,
        }
