"""Tactical-layer output schemas (design doc sections 6.1 and 8.1)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MemoryOp(BaseModel):
    model_config = ConfigDict(extra="ignore")
    op: str  # add | update | remove | merge
    id: str | None = None
    observation: str | None = None
    hypothesis: str | None = None
    confidence: str | None = None  # low | medium | high
    merge_with: str | None = None  # for op="merge"


class MemoryPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ops: list[MemoryOp] = Field(default_factory=list)
    summary: str | None = None


class TacticOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    tactic: str
    goal: str
    reason: str
    memory_patch: MemoryPatch = Field(default_factory=MemoryPatch)
