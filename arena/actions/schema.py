"""Action-layer protocol schema (design doc section 6.2).

Uses Pydantic for structural validation; semantic whitelist rules live in
`ActionValidator`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActionSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hold: list[str] = Field(default_factory=list)
    press: list[str] = Field(default_factory=list)
    ticks: int = Field(default=1, gt=0)


class ActionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    # The server overwrites this with the authoritative snapshot id (the model's
    # echo is untrusted), so a missing/null echo must not fail the whole plan.
    snapshot_id: str = ""
    actions: list[ActionSegment] = Field(default_factory=list)
    request_tactic_refresh: bool = False
    reason: str = ""

    @field_validator("snapshot_id", mode="before")
    @classmethod
    def _coerce_missing_snapshot_id(cls, v: object) -> object:
        return "" if v is None else v
