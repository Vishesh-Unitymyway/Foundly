import logging
import time
from uuid import uuid4

from app.domain.entities.audit import AuditEvent
from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord
from app.domain.entities.user import User
from app.repositories.interfaces.audit_repository import AuditRepository
from app.repositories.interfaces.email_outbox_repository import EmailOutboxRepository
from app.services.email_provider import (
    EmailProvider,
    PermanentEmailDeliveryError,
    TransientEmailDeliveryError,
)

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 8
LEASE_SECONDS = 120


class EmailDeliveryService:
    def __init__(
        self,
        outbox: EmailOutboxRepository,
        provider: EmailProvider,
        audit: AuditRepository,
    ) -> None:
        self._outbox = outbox
        self._provider = provider
        self._audit = audit

    def enqueue_and_deliver(self, notification: EmailNotification) -> bool:
        self._outbox.enqueue(notification)
        return self.deliver(notification.notification_id)

    def deliver(self, notification_id: str) -> bool:
        now_epoch = int(time.time())
        lease_token = str(uuid4())
        if not self._outbox.claim(
            notification_id,
            now_epoch,
            now_epoch + LEASE_SECONDS,
            lease_token,
        ):
            record = self._outbox.get(notification_id)
            return bool(record and record.status == "SENT")

        record = self._outbox.get(notification_id)
        if record is None:
            raise RuntimeError("Claimed email notification no longer exists")
        if (
            record.notification.valid_until_epoch is not None
            and record.notification.valid_until_epoch <= int(time.time())
        ):
            self._outbox.mark_failure(
                notification_id,
                int(time.time()),
                "VerificationLinkExpired",
                None,
                lease_token,
            )
            return False
        try:
            sent = self._provider.send(
                record.notification.recipient,
                record.notification.subject,
                record.notification.text_body,
                record.notification.html_body,
            )
            if not sent:
                raise TransientEmailDeliveryError("Provider did not confirm delivery")
        except TransientEmailDeliveryError as error:
            self._record_failure(
                record,
                str(error) or type(error).__name__,
                transient=True,
                lease_token=lease_token,
            )
            return False
        except PermanentEmailDeliveryError as error:
            self._record_failure(
                record,
                str(error) or type(error).__name__,
                transient=False,
                lease_token=lease_token,
            )
            return False

        self._outbox.mark_sent(notification_id, int(time.time()), lease_token)
        return True

    def process_pending(self, limit: int = 25) -> int:
        now_epoch = int(time.time())
        pending = self._outbox.list_pending(limit, now_epoch)
        delivered = 0
        for record in pending:
            if self.deliver(record.notification.notification_id):
                delivered += 1
        return delivered

    def list_failed(self, limit: int) -> list[EmailNotificationRecord]:
        return self._outbox.list_failed(limit)

    def get(self, notification_id: str) -> EmailNotificationRecord | None:
        return self._outbox.get(notification_id)

    def retry_failed(self, notification_id: str, actor: User) -> bool:
        now_epoch = int(time.time())
        record = self._outbox.get(notification_id)
        if record is None or record.status != "FAILED":
            return False
        if not self._outbox.retry_failed(notification_id, now_epoch):
            return False
        self._audit.append(
            AuditEvent(
                entity_id=notification_id,
                actor_id=actor.user_id,
                event_type="EMAIL_NOTIFICATION_RETRY_REQUESTED",
                previous_status="FAILED",
                new_status="PENDING",
                metadata={"event_type": record.notification.event_type},
            )
        )
        return self.deliver(notification_id)

    def _record_failure(
        self,
        record: EmailNotificationRecord,
        error_code: str,
        transient: bool,
        lease_token: str,
    ) -> None:
        now_epoch = int(time.time())
        attempt = record.attempt_count
        retry_at = None
        expired = (
            record.notification.valid_until_epoch is not None
            and record.notification.valid_until_epoch <= now_epoch
        )
        if transient and attempt < MAX_ATTEMPTS and not expired:
            delay = min(60 * (2 ** max(0, attempt - 1)), 6 * 60 * 60)
            retry_at = now_epoch + delay
        if expired:
            error_code = "VerificationLinkExpired"
        self._outbox.mark_failure(
            record.notification.notification_id,
            now_epoch,
            error_code[:128],
            retry_at,
            lease_token,
        )
        logger.warning(
            "Organization email delivery failed",
            extra={
                "notification_id": record.notification.notification_id,
                "attempt": attempt,
                "retry_scheduled": retry_at is not None,
            },
        )
