"""EventCollector — append-only buffer of combat and decision events."""

from __future__ import annotations

from arena.schemas import CombatEvent


class EventCollector:
    def __init__(self) -> None:
        self.events: list[CombatEvent] = []

    def add_combat(self, event_dicts: list[dict]) -> list[CombatEvent]:
        """Rehydrate and append combat events; returns the new objects."""
        evs = [CombatEvent.model_validate(d) for d in event_dicts]
        self.events.extend(evs)
        return evs

    def add_decision(
        self,
        type: str,
        tick: int,
        *,
        actor: str = "",
        target: str = "",
        reason: str = "",
    ) -> CombatEvent:
        """Record a decision/protocol event (inferred, not engine-native)."""
        ev = CombatEvent(type=type, tick=tick, actor=actor, target=target,
                         reason=reason, inferred=True)
        self.events.append(ev)
        return ev

    def recent(self, n: int) -> list[CombatEvent]:
        return self.events[-n:]

    def serialized(self) -> list[dict]:
        return [e.model_dump() for e in self.events]
