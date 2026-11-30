"""StickFighterAdapter — the single authoritative game adapter.

Wraps the upstream `GameEngine` without modifying game rules. It exposes the
AI Arena interface (reset / snapshot / step_both / result) and translates
engine state into AI Arena schemas and combat events.
"""

from __future__ import annotations

from game_engine import GameEngine
from arena.schemas import (
    CombatEvent, FighterSnapshot, GameSnapshot, MatchResult, ProjectileSnapshot,
)


def _fighter_snapshot(f) -> FighterSnapshot:
    return FighterSnapshot(
        hp=f.health,
        x=f.x,
        y=f.y,
        facing=f.facing,
        grounded=f.grounded,
        state=f.state,
        current_attack=f.current_attack,
        attack_frame=f.attack_frame,
        attack_has_hit=f.attack_has_hit,
        stun_frames=f.stun_frames,
        dash_timer=f.dash_timer,
        dash_cooldown=f.dash_cooldown,
        hadouken_cooldown=f.hadouken_cooldown,
        hadouken_uses_left=f.hadouken_uses_left,
        super_uses_left=f.super_uses_left,
        super_cooldown=f.super_cooldown,
        ultimate_uses_left=f.ultimate_uses_left,
        ultimate_cooldown=f.ultimate_cooldown,
        parry_cooldown=f.parry_cooldown,
    )


def _fighter_dict(f) -> dict:
    """Rich per-frame state for the spectator player."""
    return {
        "hp": f.health,
        "x": f.x,
        "y": f.y,
        "facing": f.facing,
        "grounded": f.grounded,
        "state": f.state,
        "current_attack": f.current_attack,
        "attack_frame": f.attack_frame,
        "attack_has_hit": f.attack_has_hit,
        "stun_frames": f.stun_frames,
        "attack_context": f.attack_context,
        "super_uses_left": f.super_uses_left,
        "super_cooldown": f.super_cooldown,
        "ultimate_uses_left": f.ultimate_uses_left,
        "ultimate_cooldown": f.ultimate_cooldown,
        "is_flipping": f.is_flipping,
        "flip_angle": f.flip_angle,
    }


class StickFighterAdapter:
    def __init__(self, match_id: str, width: float = 800.0, height: float = 400.0, ruleset_version: int = 4) -> None:
        self.match_id = match_id
        self.width = width
        self.height = height
        self.ruleset_version = ruleset_version
        self.tick = 0
        self.engine = GameEngine(width, height, ruleset_version=ruleset_version)
        self._prev = self._capture()
        # True while a player's current attack has been blocked (used to avoid
        # double-counting a block as a miss when the attack ends).
        self._attack_blocked = {"p1": False, "p2": False}

    def reset(self, seed: int = 0) -> None:
        # The engine is fully deterministic (no RNG), seed kept for the interface.
        self.tick = 0
        self.engine = GameEngine(self.width, self.height, ruleset_version=self.ruleset_version)
        self._prev = self._capture()
        self._attack_blocked = {"p1": False, "p2": False}

    # ── State capture ──────────────────────────────────────────
    def _capture(self) -> dict:
        return {
            "p1": _fighter_dict(self.engine.p1),
            "p2": _fighter_dict(self.engine.p2),
        }

    def snapshot(self, remaining_ticks: int) -> GameSnapshot:
        e = self.engine
        return GameSnapshot(
            match_id=self.match_id,
            tick=self.tick,
            remaining_ticks=remaining_ticks,
            round_timer=e.round_timer,
            round_over=e.round_over,
            p1=_fighter_snapshot(e.p1),
            p2=_fighter_snapshot(e.p2),
            projectiles=[
                ProjectileSnapshot(x=p.x, y=p.y, vx=p.vx, owner=p.owner)
                for p in e.projectiles
            ],
        )

    # ── Core stepping ──────────────────────────────────────────
    @staticmethod
    def _resolve_dir(actions: set[str], facing: int) -> set[str]:
        """Translate semantic back/toward into absolute left/right for one fighter.

        `back` = away from the opponent, `toward` = toward the opponent. Both are
        resolved against the fighter's facing (which the engine auto-sets toward
        the opponent), matching `is_blocking`'s "hold away from opponent" rule.
        """
        out = set(actions)
        if "back" in out:
            out.discard("back")
            out.add("left" if facing == 1 else "right")
        if "toward" in out:
            out.discard("toward")
            out.add("right" if facing == 1 else "left")
        return out

    def step_both(self, dt, a_actions, a_pressed, b_actions, b_pressed) -> dict:
        """Step both sides together and retain each 60Hz combat substep."""
        p1_facing = 1 if self.engine.p1.x < self.engine.p2.x else -1
        a_actions = self._resolve_dir(a_actions, p1_facing)
        b_actions = self._resolve_dir(b_actions, -p1_facing)
        self.tick += 1
        steps = max(1, round(dt * 60)) if self.ruleset_version >= 2 else 1
        sub_dt = dt / steps
        microframes, all_events = [], []

        for i in range(steps):
            prev_p1 = _fighter_dict(self.engine.p1)
            prev_p2 = _fighter_dict(self.engine.p2)
            pose_before = {"p1": prev_p1, "p2": prev_p2}
            self.engine.tick(
                sub_dt, a_actions, a_pressed if i == 0 else set(),
                b_actions, b_pressed if i == 0 else set(),
            )
            now_p1 = _fighter_dict(self.engine.p1)
            now_p2 = _fighter_dict(self.engine.p2)
            events = self._detect_events(prev_p1, prev_p2, now_p1, now_p2, substep=i)

            # Keep the attack pose from the instant before resolution. A trade
            # clears both current_attack values before the frame is recorded.
            visual = {"p1": now_p1, "p2": now_p2}
            for event in events:
                if event.type == "clash":
                    for side in ("p1", "p2"):
                        if pose_before[side].get("current_attack"):
                            visual[side] = pose_before[side]
                elif event.type in ("attack_hit", "attack_blocked", "projectile_hit") and event.actor in ("p1", "p2"):
                    if pose_before[event.actor].get("current_attack"):
                        visual[event.actor] = pose_before[event.actor]

            event_dicts = [event.model_dump(exclude_none=True) for event in events]
            all_events.extend(event_dicts)
            microframes.append({
                "tick": self.tick, "substep": i,
                "match_over": self.engine.round_over,
                "round_timer": self.engine.round_timer,
                "p1": now_p1, "p2": now_p2, "visual": visual,
                "events": event_dicts,
                "projectiles": [
                    {"x": p.x, "y": p.y, "vx": p.vx, "owner": p.owner}
                    for p in self.engine.projectiles if p.active
                ],
            })
            self._prev = {"p1": now_p1, "p2": now_p2}
            if self.engine.round_over:
                break

        return {
            "tick": self.tick, "match_over": self.engine.round_over,
            "round_timer": self.engine.round_timer,
            "p1": _fighter_dict(self.engine.p1),
            "p2": _fighter_dict(self.engine.p2),
            "events": all_events, "subframes": microframes,
            "projectiles": [
                {"x": p.x, "y": p.y, "vx": p.vx, "owner": p.owner}
                for p in self.engine.projectiles if p.active
            ],
        }

    # ── Event detection (state-diff; `inferred` flags where not engine-native) ──
    def _detect_events(self, prev_p1, prev_p2, now_p1, now_p2, substep: int = 0) -> list[CombatEvent]:
        events: list[CombatEvent] = []
        tick = self.tick

        def add(e: CombatEvent) -> None:
            if e.type == "clash":
                x = (prev_p1["x"] + prev_p2["x"] + now_p1["x"] + now_p2["x"]) / 4
                y = min(now_p1["y"], now_p2["y"]) - 92
            elif e.target in ("p1", "p2"):
                before = prev_p1 if e.target == "p1" else prev_p2
                after = now_p1 if e.target == "p1" else now_p2
                x = (before["x"] + after["x"]) / 2
                y = (before["y"] + after["y"]) / 2
            else:
                x = y = None
            events.append(e.model_copy(update={"substep": substep, "x": x, "y": y}))

        # Attack started (state -> attack)
        for side, prev, now in (("p1", prev_p1, now_p1), ("p2", prev_p2, now_p2)):
            if now["state"] == "attack" and prev["state"] != "attack" and now["current_attack"]:
                self._attack_blocked[side] = False
                add(CombatEvent(type="attack_started", tick=tick, actor=side, attack=now["current_attack"]))

        # Block (entered blockstun) — the blocker is the other player
        if now_p1["state"] == "blockstun" and prev_p1["state"] != "blockstun":
            self._attack_blocked["p2"] = True
            add(CombatEvent(type="attack_blocked", tick=tick, actor="p2", target="p1",
                            attack=now_p2["current_attack"] or prev_p2.get("current_attack"), inferred=True))
        if now_p2["state"] == "blockstun" and prev_p2["state"] != "blockstun":
            self._attack_blocked["p1"] = True
            add(CombatEvent(type="attack_blocked", tick=tick, actor="p1", target="p2",
                            attack=now_p1["current_attack"] or prev_p1.get("current_attack"), inferred=True))

        # Parry (防反) — attacker entered "parried": the defender caught the hit
        # with a parry and counter-stunned them (defender took no damage).
        if now_p1["state"] == "parried" and prev_p1["state"] != "parried":
            add(CombatEvent(type="parry", tick=tick, actor="p2", target="p1", inferred=True))
        if now_p2["state"] == "parried" and prev_p2["state"] != "parried":
            add(CombatEvent(type="parry", tick=tick, actor="p1", target="p2", inferred=True))

        # Damage (health decreased) — hit, clash, or a genuine trade
        d_p1 = prev_p1["hp"] - now_p1["hp"]
        d_p2 = prev_p2["hp"] - now_p2["hp"]
        if d_p1 > 0 and d_p2 > 0:
            if self.engine.clash_this_tick:
                # Both attack hitboxes collided -> clash (0.5x each).
                add(CombatEvent(type="clash", tick=tick, attack=prev_p1.get("current_attack") or now_p1.get("current_attack"), other_attack=prev_p2.get("current_attack") or now_p2.get("current_attack"), inferred=True))
            else:
                # Both attacks landed on the body in the same tick (no clash) —
                # a real trade. Record each side's hit so damage is counted.
                a1 = now_p1["current_attack"] or prev_p1.get("current_attack")
                a2 = now_p2["current_attack"] or prev_p2.get("current_attack")
                if a1 == "hadouken":
                    add(CombatEvent(type="projectile_hit", tick=tick, actor="p1", target="p2",
                                    damage=round(d_p2, 4), attack=a1, inferred=True))
                elif a1:
                    add(CombatEvent(type="attack_hit", tick=tick, actor="p1", target="p2",
                                    damage=round(d_p2, 4), attack=a1))
                else:
                    add(CombatEvent(type="projectile_hit", tick=tick, actor="p1", target="p2",
                                    damage=round(d_p2, 4), attack="hadouken", inferred=True))
                if a2 == "hadouken":
                    add(CombatEvent(type="projectile_hit", tick=tick, actor="p2", target="p1",
                                    damage=round(d_p1, 4), attack=a2, inferred=True))
                elif a2:
                    add(CombatEvent(type="attack_hit", tick=tick, actor="p2", target="p1",
                                    damage=round(d_p1, 4), attack=a2))
                else:
                    add(CombatEvent(type="projectile_hit", tick=tick, actor="p2", target="p1",
                                    damage=round(d_p1, 4), attack="hadouken", inferred=True))
        elif d_p2 > 0 and now_p2["state"] in ("hitstun", "knockdown"):
            # Chip from a block still lowers hp, but a blockstun target is a
            # block (already recorded above), not a hit — only count hitstun.
            attack = now_p1["current_attack"] or prev_p1.get("current_attack")
            if attack == "hadouken":
                add(CombatEvent(type="projectile_hit", tick=tick, actor="p1", target="p2",
                                damage=round(d_p2, 4), attack=attack, inferred=True))
            elif attack:
                add(CombatEvent(type="attack_hit", tick=tick, actor="p1", target="p2",
                                damage=round(d_p2, 4), attack=attack))
            else:
                # No active melee attack on the attacker → projectile (hadouken) damage.
                add(CombatEvent(type="projectile_hit", tick=tick, actor="p1", target="p2",
                                damage=round(d_p2, 4), attack="hadouken", inferred=True))
        elif d_p1 > 0 and now_p1["state"] in ("hitstun", "knockdown"):
            attack = now_p2["current_attack"] or prev_p2.get("current_attack")
            if attack == "hadouken":
                add(CombatEvent(type="projectile_hit", tick=tick, actor="p2", target="p1",
                                damage=round(d_p1, 4), attack=attack, inferred=True))
            elif attack:
                add(CombatEvent(type="attack_hit", tick=tick, actor="p2", target="p1",
                                damage=round(d_p1, 4), attack=attack))
            else:
                add(CombatEvent(type="projectile_hit", tick=tick, actor="p2", target="p1",
                                damage=round(d_p1, 4), attack="hadouken", inferred=True))

        # Attack ended — classify hit / blocked / miss exactly once each.
        for side, prev, now in (("p1", prev_p1, now_p1), ("p2", prev_p2, now_p2)):
            if prev["state"] != "attack" or now["state"] == "attack":
                continue
            if now["attack_has_hit"]:
                continue                      # landed — already recorded as attack_hit/clash
            if self._attack_blocked[side]:
                self._attack_blocked[side] = False   # blocked — already recorded as attack_blocked
                continue
            if prev.get("current_attack") == "hadouken":
                continue  # projectile handles damage; no melee hit/miss to record
            add(CombatEvent(type="attack_miss", tick=tick, actor=side,
                            attack=prev.get("current_attack")))

        # KO
        if self.engine.round_over:
            if now_p1["hp"] <= 0:
                add(CombatEvent(type="ko", tick=tick, target="p1", actor="p2"))
            elif now_p2["hp"] <= 0:
                add(CombatEvent(type="ko", tick=tick, target="p2", actor="p1"))

        return events

    # ── Match-level helpers ────────────────────────────────────
    def is_match_over(self) -> bool:
        return self.engine.round_over

    def result(self, end_reason: str = "ko") -> MatchResult:
        e = self.engine
        if e.p1.health <= 0 and e.p2.health <= 0:
            winner = "draw"
        elif e.p1.health > e.p2.health:
            winner = "p1"
        elif e.p2.health > e.p1.health:
            winner = "p2"
        else:
            winner = "draw"
        return MatchResult(
            match_id=self.match_id,
            winner=winner,
            end_reason=end_reason,
        )
