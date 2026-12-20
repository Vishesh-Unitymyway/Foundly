from typing import Protocol

from app.domain.entities.notification import Notification


class NotificationRepository(Protocol):
    def create(self, notification: Notification) -> Notification: ...

    def list_for_user(
        self,
        user_id: str,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Notification], str | None]: ...

    def mark_read(self, user_id: str, notification_id: str) -> Notification | None: ...
