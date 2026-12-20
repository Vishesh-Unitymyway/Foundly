from html import escape
from typing import Protocol
from uuid import UUID, uuid5

from app.domain.entities.email_notification import EmailNotification
from app.domain.entities.match import Match
from app.domain.entities.notification import Notification
from app.domain.entities.report import Report
from app.domain.entities.user import User
from app.repositories.interfaces.notification_repository import NotificationRepository
from app.services.email_delivery_service import EmailDeliveryService

NOTIFICATION_NAMESPACE = UUID("a495fe57-58a4-4a2b-89a8-30318fead48c")
MATCH_THRESHOLD = 0.45


class UserEmailLookup(Protocol):
    def get_by_id(self, user_id: str) -> User | None: ...


class MatchNotificationService:
    def __init__(
        self,
        notifications: NotificationRepository,
        email_delivery: EmailDeliveryService | None = None,
        user_repository: UserEmailLookup | None = None,
        frontend_base_url: str = "",
    ) -> None:
        self._notifications = notifications
        self._email_delivery = email_delivery
        self._users = user_repository
        self._frontend_base_url = frontend_base_url.rstrip("/")

    def notify_match(
        self,
        match: Match,
        lost_report: Report,
        found_report: Report,
    ) -> None:
        if match.score < MATCH_THRESHOLD:
            return
        for owner_id, report in {
            lost_report.created_by: lost_report,
            found_report.created_by: found_report,
        }.items():
            self.notify_user(
                owner_id,
                match.match_id,
                "POTENTIAL_MATCH_FOUND",
                "A potential Lost & Found match is ready",
                (
                    "Foundly found a candidate from your organization. "
                    "Review the public details; a match is not proof of ownership."
                ),
                f"/reports/{report.report_id}",
            )

    def notify_user(
        self,
        user_id: str,
        event_id: str,
        event_type: str,
        title: str,
        body: str,
        resource_path: str,
    ) -> None:
        notification_id = str(uuid5(NOTIFICATION_NAMESPACE, f"{event_id}#{user_id}#{event_type}"))
        notification = Notification(
            notification_id=notification_id,
            recipient_user_id=user_id,
            event_type=event_type,
            title=title,
            body=body,
            resource_path=resource_path,
            related_entity_id=event_id,
        )
        self._notifications.create(notification)
        self._queue_email(notification)

    def _queue_email(self, notification: Notification) -> None:
        if self._email_delivery is None or self._users is None:
            return
        user = self._users.get_by_id(notification.recipient_user_id)
        if user is None or not user.email:
            return
        link = f"{self._frontend_base_url}{notification.resource_path}"
        text_body = f"{notification.body}\nReview securely in Foundly: {link}"
        html_body = (
            f"<p>{escape(notification.body)}</p>"
            f'<p><a href="{escape(link, quote=True)}">Review in Foundly</a></p>'
        )
        email_notification = EmailNotification(
            notification_id=f"notification-{notification.notification_id}",
            event_type=notification.event_type,
            recipient=user.email,
            subject=notification.title,
            text_body=text_body,
            html_body=html_body,
            created_at=notification.created_at,
        )
        self._email_delivery.enqueue_and_deliver(email_notification)
