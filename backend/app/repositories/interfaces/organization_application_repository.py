from typing import Protocol

from app.domain.entities.email_notification import EmailNotification
from app.domain.entities.organization_application import OrganizationApplication
from app.domain.enums import OrganizationApplicationStatus


class OrganizationApplicationRepository(Protocol):
    def create(
        self,
        application: OrganizationApplication,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication: ...

    def get_by_id(self, application_id: str) -> OrganizationApplication | None: ...

    def list_by_status(
        self,
        status: OrganizationApplicationStatus,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[OrganizationApplication], str | None]: ...

    def rotate_verification_token(
        self,
        application_id: str,
        token_hash: str,
        expires_at: int,
        sent_at: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication: ...

    def verify_email(
        self,
        application_id: str,
        token_hash: str,
        verified_at: str,
        now_epoch: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication: ...

    def approve(
        self,
        application_id: str,
        reviewer_id: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication: ...

    def reject(
        self,
        application_id: str,
        reviewer_id: str,
        reason: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication: ...
