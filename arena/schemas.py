"""Unified, versioned AI Arena data structures (design doc section 10.1).

`GameSnapshot` is the referee-internal authoritative view. The
permission-filtered model input lives in `arena.observation`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class FighterSnapshot(BaseModel):
    hp: float
    x: float
    y: float
    facing: int = Field(description="1 right, -1 left")
    grounded: bool
    state: str
    current_attack: str | None = None
    attack_frame: float = 0.0
    attack_has_hit: bool = False
    stun_frames: float = 0.0
    dash_timer: float = 0.0
    dash_cooldown: float = 0.0
    hadouken_cooldown: float = 0.0
    hadouken_uses_left: int = 5   # mirrors game_engine HADOUKEN_MAX_USES
    super_uses_left: int = 3
    super_cooldown: float = 0.0  # retired moves, old replay compatibility
    ultimate_uses_left: int = 2
    ultimate_cooldown: float = 0.0
    parry_cooldown: float = 0.0


class ProjectileSnapshot(BaseModel):
    x: float
    y: float
    vx: float
    owner: str


class GameSnapshot(BaseModel):
    schema_version: str = "1.0"
    match_id: str
    round: int = 1
    tick: int
    remaining_ticks: int
    round_timer: float
    round_over: bool = False
    p1: FighterSnapshot
    p2: FighterSnapshot
    projectiles: list[ProjectileSnapshot] = Field(default_factory=list)


class CombatEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    tick: int
    actor: str = ""            # "p1" | "p2" | ""
    target: str = ""           # "p1" | "p2" | ""
    damage: float | None = None
    attack: str | None = None
    reason: str = ""
    inferred: bool = False     # True when derived from state diff, not engine-native
    substep: int = 0           # 60Hz substep inside the 20Hz Arena tick
    other_attack: str | None = None  # second move involved in a clash
    x: float | None = None    # impact point in world coordinates
    y: float | None = None
    substep: int = 0           # 60Hz substep inside the 20Hz Arena tick
    other_attack: str | None = None  # second move involved in a clash
    x: float | None = None    # impact point in world coordinates
    y: float | None = None


class CompetitorConfig(BaseModel):
    """One competitor's model/bot config. Never stores a plaintext API key."""
    model_id: str              # registry key, e.g. "rulebot", "deepseek:chat", "openai:gpt-4o-mini"
    label: str = ""


class MatchConfig(BaseModel):
    match_id: str
    competitor_a: CompetitorConfig
    competitor_b: CompetitorConfig
    seed: int = 0
    round: int = 1
    engine_commit: str = ""


class MatchResult(BaseModel):
    match_id: str
    winner: str                # "p1" | "p2" | "draw"
    end_reason: str            # "ko" | "timeout" | "error" | "cancelled"
    rounds: list[dict] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
