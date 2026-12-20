import asyncio

import pytest

from app.api.v1.routes import notifications as notification_routes
from app.core.exceptions import NotificationNotFoundError
from app.domain.entities.match import Match
from app.domain.entities.notification import Notification
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole, FoundReportStatus, LostReportStatus, ReportType
from app.repositories.local.in_memory_notification_repository import (
    InMemoryNotificationRepository,
)
from app.services.match_notification_service import MatchNotificationService


class FakeEmailDelivery:
    def __init__(self) -> None:
        self.notifications = []

    def enqueue_and_deliver(self, notification) -> bool:
        self.notifications.append(notification)
        return True


class FakeUserRepository:
    def get_by_id(self, user_id: str) -> User | None:
        if user_id != "owner-1":
            return None
        return User(
            user_id=user_id,
            email="owner@example.com",
            display_name="Owner",
            application_role=ApplicationRole.MEMBER,
        )


def test_match_notifications_are_stable_private_safe_and_scoped_per_recipient() -> None:
    repository = InMemoryNotificationRepository()
    service = MatchNotificationService(repository)
    match = Match(
        match_id="match-1",
        lost_report_id="lost-1",
        found_report_id="found-1",
        score=0.82,
        score_breakdown={"category": 1.0},
        matching_reasons=("matching category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic",
    )
    lost = Report(
        report_id="lost-1",
        venue_id="venue-1",
        organization_id="org-1",
        report_type=ReportType.LOST,
        public_description="A backpack",
        normalised_attributes=NormalisedAttributes("backpack", "A backpack"),
        private_attributes={"serial_number": "PRIVATE-SERIAL"},
        created_by="owner-1",
        status=LostReportStatus.ACTIVE,
    )
    found = Report(
        report_id="found-1",
        venue_id="venue-1",
        organization_id="org-1",
        report_type=ReportType.FOUND,
        public_description="A backpack",
        normalised_attributes=NormalisedAttributes("backpack", "A backpack"),
        private_attributes={"contents": "PRIVATE-CONTENTS"},
        created_by="owner-2",
        status=FoundReportStatus.REPORTED,
    )

    service.notify_match(match, lost, found)
    service.notify_match(match, lost, found)

    owner_items, _ = repository.list_for_user("owner-1", 10, None)
    other_owner_items, _ = repository.list_for_user("owner-2", 10, None)
    assert len(owner_items) == len(other_owner_items) == 1
    assert owner_items[0].related_entity_id == "match-1"
    assert owner_items[0].resource_path == "/reports/lost-1"
    assert "PRIVATE-SERIAL" not in owner_items[0].body
    assert "PRIVATE-CONTENTS" not in other_owner_items[0].body
    assert repository.mark_read("owner-2", owner_items[0].notification_id) is None


def test_claim_notification_email_uses_event_copy_and_stable_outbox_identity() -> None:
    repository = InMemoryNotificationRepository()
    email_delivery = FakeEmailDelivery()
    service = MatchNotificationService(
        repository,
        email_delivery=email_delivery,
        user_repository=FakeUserRepository(),
        frontend_base_url="https://foundly.example",
    )

    service.notify_user(
        "owner-1",
        "claim-1",
        "CLAIM_SUBMITTED",
        "An item has an ownership claim",
        "Organization staff can review the submitted claim.",
        "/admin",
    )
    service.notify_user(
        "owner-1",
        "claim-1",
        "CLAIM_SUBMITTED",
        "An item has an ownership claim",
        "Organization staff can review the submitted claim.",
        "/admin",
    )

    items, _ = repository.list_for_user("owner-1", 10, None)
    assert len(items) == 1
    assert items[0].related_entity_id == "claim-1"
    assert email_delivery.notifications[0].subject == "An item has an ownership claim"
    assert "potential Lost & Found match" not in email_delivery.notifications[0].text_body
    assert "https://foundly.example/admin" in email_delivery.notifications[0].text_body
    assert email_delivery.notifications[0].notification_id == (
        email_delivery.notifications[1].notification_id
    )


def test_notification_routes_only_return_or_mark_the_authenticated_recipient(
    monkeypatch,
) -> None:
    repository = InMemoryNotificationRepository()
    item = Notification(
        notification_id="notification-1",
        recipient_user_id="owner-1",
        event_type="POTENTIAL_MATCH_FOUND",
        title="A match is ready",
        body="Review the public details.",
        resource_path="/reports/report-1",
        related_entity_id="match-1",
    )
    repository.create(item)
    monkeypatch.setattr(
        notification_routes,
        "get_notification_repository",
        lambda: repository,
    )
    other_user = User(
        user_id="other-user",
        email="other@example.com",
        display_name="Other",
        application_role=ApplicationRole.MEMBER,
    )
    owner = User(
        user_id="owner-1",
        email="owner@example.com",
        display_name="Owner",
        application_role=ApplicationRole.MEMBER,
    )

    other_page = asyncio.run(
        notification_routes.list_notifications(
            limit=25,
            next_token=None,
            actor=other_user,
        )
    )
    with pytest.raises(NotificationNotFoundError):
        asyncio.run(notification_routes.mark_notification_read("notification-1", actor=other_user))
    marked_read = asyncio.run(
        notification_routes.mark_notification_read("notification-1", actor=owner)
    )

    assert other_page.items == []
    assert marked_read.read_at is not None
