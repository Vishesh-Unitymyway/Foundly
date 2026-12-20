from dataclasses import replace
from datetime import UTC, datetime

from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord


class InMemoryEmailOutboxRepository:
    def __init__(
        self,
        records: dict[str, EmailNotificationRecord] | None = None,
    ) -> None:
        self.records = records if records is not None else {}
        self._leases: dict[str, str] = {}

    def enqueue(self, notification: EmailNotification) -> None:
        self.records.setdefault(
            notification.notification_id,
            EmailNotificationRecord(
                notification=notification,
                next_attempt_at=int(notification.created_at.timestamp()),
                updated_at=notification.created_at,
            ),
        )

    def get(self, notification_id: str) -> EmailNotificationRecord | None:
        return self.records.get(notification_id)

    def claim(
        self,
        notification_id: str,
        now_epoch: int,
        lease_until: int,
        lease_token: str,
    ) -> bool:
        record = self.records.get(notification_id)
        if (
            record is None
            or record.status != "PENDING"
            or record.next_attempt_at > now_epoch
            or notification_id in self._leases
        ):
            return False
        self._leases[notification_id] = lease_token
        self.records[notification_id] = replace(
            record,
            attempt_count=record.attempt_count + 1,
            updated_at=datetime.fromtimestamp(now_epoch, UTC),
        )
        return True

    def mark_sent(self, notification_id: str, now_epoch: int, lease_token: str) -> None:
        record = self._require_lease(notification_id, lease_token)
        self.records[notification_id] = replace(
            record,
            notification=replace(
                record.notification,
                text_body="",
                html_body="",
            ),
            status="SENT",
            last_error=None,
            updated_at=datetime.fromtimestamp(now_epoch, UTC),
            expires_at=now_epoch + 90 * 24 * 60 * 60,
        )
        self._leases.pop(notification_id)

    def mark_failure(
        self,
        notification_id: str,
        now_epoch: int,
        error_code: str,
        retry_at: int | None,
        lease_token: str,
    ) -> None:
        record = self._require_lease(notification_id, lease_token)
        status = "PENDING" if retry_at is not None else "FAILED"
        notification = record.notification
        if error_code == "VerificationLinkExpired":
            notification = replace(notification, text_body="", html_body="")
        self.records[notification_id] = replace(
            record,
            notification=notification,
            status=status,
            next_attempt_at=retry_at or now_epoch,
            last_error=error_code[:128],
            updated_at=datetime.fromtimestamp(now_epoch, UTC),
            expires_at=(now_epoch + 90 * 24 * 60 * 60) if status == "FAILED" else None,
        )
        self._leases.pop(notification_id)

    def list_failed(self, limit: int) -> list[EmailNotificationRecord]:
        records = [record for record in self.records.values() if record.status == "FAILED"]
        return sorted(records, key=lambda record: record.updated_at)[:limit]

    def list_pending(self, limit: int, now_epoch: int) -> list[EmailNotificationRecord]:
        records = [
            record
            for record in self.records.values()
            if record.status == "PENDING" and record.next_attempt_at <= now_epoch
        ]
        return sorted(records, key=lambda record: record.next_attempt_at)[:limit]

    def retry_failed(self, notification_id: str, now_epoch: int) -> bool:
        record = self.records.get(notification_id)
        if record is None or record.status != "FAILED":
            return False
        self.records[notification_id] = replace(
            record,
            status="PENDING",
            next_attempt_at=now_epoch,
            updated_at=datetime.fromtimestamp(now_epoch, UTC),
            last_error=None,
            expires_at=None,
        )
        return True

    def _require_lease(
        self,
        notification_id: str,
        lease_token: str,
    ) -> EmailNotificationRecord:
        if self._leases.get(notification_id) != lease_token:
            raise RuntimeError("Notification is not leased for delivery")
        record = self.records.get(notification_id)
        if record is None:
            raise RuntimeError("Leased notification is missing")
        return record
