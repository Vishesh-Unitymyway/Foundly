from copy import deepcopy

from app.domain.entities.audit import AuditEvent


class InMemoryAuditRepository:
    def __init__(self) -> None:
        self._events: dict[str, AuditEvent] = {}

    def append(self, event: AuditEvent) -> AuditEvent:
        if event.event_id in self._events:
            return deepcopy(self._events[event.event_id])
        self._events[event.event_id] = deepcopy(event)
        return deepcopy(event)

    def list_for_entity(self, entity_id: str) -> list[AuditEvent]:
        events = [
            deepcopy(event) for event in self._events.values() if event.entity_id == entity_id
        ]
        return sorted(events, key=lambda event: event.timestamp)
