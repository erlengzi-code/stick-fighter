"""TacticalMemory — per-match subjective insights (design doc section 8).

Three sources stay separate: `recent_events` (factual), `battle_summary`
(computed), and this memory (the model's subjective read of opponent habits).
Updated only on tactical refresh, via an atomic per-op patch: every op is
applied to a copy, validated, then the copy replaces the original — any
failure rejects the whole patch and leaves the old memory untouched.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from arena.agents.schemas import MemoryPatch

CONFIDENCE_VALUES: frozenset[str] = frozenset({"low", "medium", "high"})


class Insight(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    observation: str = ""
    hypothesis: str = ""
    confidence: str = "medium"   # low | medium | high
    status: str = "active"
    updated_at_tick: int = 0


class TacticalMemory:
    def __init__(self, max_insights: int = 6, summary_max_chars: int = 240) -> None:
        self.max_insights = max_insights
        self.summary_max_chars = summary_max_chars
        self.version = 0
        self.summary = ""
        self.insights: list[Insight] = []
        self._next_id = 0

    # ── Read ──────────────────────────────────────────────────
    def snapshot(self) -> dict:
        return {
            "version": self.version,
            "summary": self.summary,
            "insights": [i.model_dump() for i in self.insights],
        }

    def summary_text(self) -> str:
        return self.summary

    # ── Atomic patch ──────────────────────────────────────────
    def apply_patch(self, patch: MemoryPatch, tick: int) -> tuple[bool, str]:
        """Apply a MemoryPatch atomically. Returns (ok, error)."""
        working = [i.model_dump() for i in self.insights]
        ids = {i["id"] for i in working}
        next_id = self._next_id
        new_summary = self.summary

        for op in patch.ops:
            if op.op == "add":
                if not (op.observation or op.hypothesis):
                    return False, "add requires observation or hypothesis"
                if op.confidence is not None and op.confidence not in CONFIDENCE_VALUES:
                    return False, f"bad confidence {op.confidence!r}"
                next_id += 1
                working.append({
                    "id": f"mi_{next_id:02d}",
                    "observation": op.observation or "",
                    "hypothesis": op.hypothesis or "",
                    "confidence": op.confidence or "medium",
                    "status": "active",
                    "updated_at_tick": tick,
                })
            elif op.op == "update":
                if op.id is None or op.id not in ids:
                    return False, f"update targets unknown id {op.id!r}"
                if op.confidence is not None and op.confidence not in CONFIDENCE_VALUES:
                    return False, f"bad confidence {op.confidence!r}"
                for ins in working:
                    if ins["id"] == op.id:
                        if op.observation is not None:
                            ins["observation"] = op.observation
                        if op.hypothesis is not None:
                            ins["hypothesis"] = op.hypothesis
                        if op.confidence is not None:
                            ins["confidence"] = op.confidence
                        ins["updated_at_tick"] = tick
            elif op.op == "remove":
                if op.id is None or op.id not in ids:
                    return False, f"remove targets unknown id {op.id!r}"
                working = [i for i in working if i["id"] != op.id]
            elif op.op == "merge":
                if op.id is None or op.id not in ids:
                    return False, f"merge source unknown id {op.id!r}"
                if op.merge_with is None or op.merge_with not in ids:
                    return False, f"merge target unknown id {op.merge_with!r}"
                if op.id == op.merge_with:
                    return False, "merge cannot target itself"
                src = next(i for i in working if i["id"] == op.id)
                dst = next(i for i in working if i["id"] == op.merge_with)
                if src["observation"] and src["observation"] not in dst["observation"]:
                    dst["observation"] = f"{dst['observation']}；{src['observation']}".strip("；")
                if src["hypothesis"] and src["hypothesis"] not in dst["hypothesis"]:
                    dst["hypothesis"] = f"{dst['hypothesis']}；{src['hypothesis']}".strip("；")
                dst["updated_at_tick"] = tick
                working = [i for i in working if i["id"] != op.id]
            else:
                return False, f"unknown op {op.op!r}"

        if len(working) > self.max_insights:
            return False, f"insights exceed limit {self.max_insights}"

        if patch.summary is not None:
            if len(patch.summary) > self.summary_max_chars:
                return False, f"summary exceeds {self.summary_max_chars} chars"
            new_summary = patch.summary

        # Commit — everything validated
        self.insights = [Insight.model_validate(i) for i in working]
        self.summary = new_summary
        self.version += 1
        self._next_id = next_id
        return True, ""
