from dataclasses import replace
from datetime import UTC, datetime

from app.domain.entities.notification import Notification


class InMemoryNotificationRepository:
    def __init__(self) -> None:
        self._notifications: dict[tuple[str, str], Notification] = {}

    def create(self, notification: Notification) -> Notification:
        key = (notification.recipient_user_id, notification.notification_id)
        return self._notifications.setdefault(key, notification)

    def list_for_user(
        self,
        user_id: str,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Notification], str | None]:
        items = sorted(
            (
                item
                for (recipient_id, _), item in self._notifications.items()
                if recipient_id == user_id
            ),
            key=lambda item: (item.created_at, item.notification_id),
            reverse=True,
        )
        offset = int(next_token) if next_token else 0
        page = items[offset : offset + limit]
        next_offset = offset + len(page)
        return page, str(next_offset) if next_offset < len(items) else None

    def mark_read(self, user_id: str, notification_id: str) -> Notification | None:
        key = (user_id, notification_id)
        current = self._notifications.get(key)
        if current is None:
            return None
        updated = current if current.read_at else replace(current, read_at=datetime.now(UTC))
        self._notifications[key] = updated
        return updated
