from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class Notification:
    notification_id: str
    recipient_user_id: str
    event_type: str
    title: str
    body: str
    resource_path: str
    related_entity_id: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    read_at: datetime | None = None
