from typing import Protocol

from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord


class EmailOutboxRepository(Protocol):
    def enqueue(self, notification: EmailNotification) -> None: ...

    def get(self, notification_id: str) -> EmailNotificationRecord | None: ...

    def claim(
        self,
        notification_id: str,
        now_epoch: int,
        lease_until: int,
        lease_token: str,
    ) -> bool: ...

    def mark_sent(self, notification_id: str, now_epoch: int, lease_token: str) -> None: ...

    def mark_failure(
        self,
        notification_id: str,
        now_epoch: int,
        error_code: str,
        retry_at: int | None,
        lease_token: str,
    ) -> None: ...

    def list_failed(self, limit: int) -> list[EmailNotificationRecord]: ...

    def list_pending(self, limit: int, now_epoch: int) -> list[EmailNotificationRecord]: ...

    def retry_failed(self, notification_id: str, now_epoch: int) -> bool: ...
