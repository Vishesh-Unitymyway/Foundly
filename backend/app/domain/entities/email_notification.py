from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class EmailNotification:
    notification_id: str
    event_type: str
    recipient: str
    subject: str
    text_body: str
    html_body: str
    created_at: datetime
    valid_until_epoch: int | None = None


@dataclass(frozen=True, slots=True)
class EmailNotificationRecord:
    notification: EmailNotification
    status: str = "PENDING"
    attempt_count: int = 0
    next_attempt_at: int = 0
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_error: str | None = None
    expires_at: int | None = None
