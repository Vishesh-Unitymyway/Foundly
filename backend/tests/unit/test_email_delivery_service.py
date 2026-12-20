from dataclasses import replace
from datetime import UTC, datetime

from app.domain.entities.email_notification import EmailNotification
from app.domain.entities.user import User
from app.infrastructure.aws.dynamodb_email_outbox_repository import (
    DynamoDbEmailOutboxRepository,
)
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_email_outbox_repository import (
    InMemoryEmailOutboxRepository,
)
from app.services.email_delivery_service import EmailDeliveryService
from app.services.email_provider import (
    PermanentEmailDeliveryError,
    TransientEmailDeliveryError,
)


class FakeEmailProvider:
    def __init__(self, outbox, failure=None) -> None:
        self.outbox = outbox
        self.failure = failure
        self.calls = 0

    def send(self, recipient, subject, text_body, html_body):
        record = self.outbox.get("application-1:approved")
        assert record is not None
        assert record.status == "PENDING"
        self.calls += 1
        if self.failure:
            error, self.failure = self.failure, None
            raise error
        return True


def build_delivery():
    timestamp = datetime.fromtimestamp(1000, UTC)
    notification = EmailNotification(
        notification_id="application-1:approved",
        event_type="ORGANIZATION_APPLICATION_DECISION",
        recipient="rep@example.com",
        subject="Approved",
        text_body="Approved.",
        html_body="<p>Approved.</p>",
        created_at=timestamp,
    )
    repository = InMemoryEmailOutboxRepository()
    repository.enqueue(notification)
    provider = FakeEmailProvider(repository)
    audit = InMemoryAuditRepository()
    return EmailDeliveryService(repository, provider, audit), repository, provider, audit


def test_transient_ses_failure_is_durable_and_retried_after_backoff(monkeypatch):
    service, repository, provider, _ = build_delivery()
    provider.failure = TransientEmailDeliveryError("Throttling")
    monkeypatch.setattr("app.services.email_delivery_service.time.time", lambda: 1000)

    assert not service.deliver("application-1:approved")
    pending = repository.get("application-1:approved")
    assert pending is not None
    assert pending.status == "PENDING"
    assert pending.attempt_count == 1
    assert pending.next_attempt_at == 1060

    monkeypatch.setattr("app.services.email_delivery_service.time.time", lambda: 1061)
    assert service.process_pending() == 1
    assert repository.get("application-1:approved").status == "SENT"
    assert provider.calls == 2
    assert service.deliver("application-1:approved")
    assert provider.calls == 2


def test_permanent_failure_can_be_inspected_and_retried_by_platform_admin(monkeypatch):
    service, repository, provider, audit = build_delivery()
    provider.failure = PermanentEmailDeliveryError("MessageRejected")
    monkeypatch.setattr("app.services.email_delivery_service.time.time", lambda: 1000)
    assert not service.deliver("application-1:approved")
    failed = service.list_failed(10)
    assert len(failed) == 1
    assert failed[0].status == "FAILED"
    assert failed[0].last_error == "MessageRejected"

    admin = User(
        user_id="admin-1",
        email="admin@example.com",
        display_name="Platform Admin",
    )
    assert service.retry_failed("application-1:approved", admin)
    assert repository.get("application-1:approved").status == "SENT"
    assert [event.event_type for event in audit.list_for_entity("application-1:approved")] == [
        "EMAIL_NOTIFICATION_RETRY_REQUESTED"
    ]


def test_expired_verification_notification_is_not_sent_and_payload_is_removed(monkeypatch):
    service, repository, provider, _ = build_delivery()
    existing = repository.records["application-1:approved"]
    repository.records["application-1:approved"] = replace(
        existing,
        notification=replace(
            existing.notification,
            event_type="ORGANIZATION_EMAIL_VERIFICATION",
            valid_until_epoch=999,
        ),
    )
    monkeypatch.setattr("app.services.email_delivery_service.time.time", lambda: 1000)

    assert not service.deliver("application-1:approved")

    failed = repository.get("application-1:approved")
    assert failed is not None
    assert failed.status == "FAILED"
    assert failed.last_error == "VerificationLinkExpired"
    assert failed.notification.text_body == ""
    assert failed.notification.html_body == ""
    assert provider.calls == 0


def test_dynamodb_outbox_item_persists_verification_expiry():
    _, repository, _, _ = build_delivery()
    existing = repository.records["application-1:approved"]
    notification = replace(existing.notification, valid_until_epoch=1234567890)

    item = DynamoDbEmailOutboxRepository._item(notification, 1234567000)

    assert item["valid_until_epoch"] == 1234567890
