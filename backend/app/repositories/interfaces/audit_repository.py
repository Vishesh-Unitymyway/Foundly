from typing import Protocol

from app.domain.entities.audit import AuditEvent


class AuditRepository(Protocol):
    def append(self, event: AuditEvent) -> AuditEvent: ...

    def list_for_entity(self, entity_id: str) -> list[AuditEvent]: ...
