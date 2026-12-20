from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime

from app.core.exceptions import (
    OrganizationApplicationConflictError,
    OrganizationApplicationNotFoundError,
)
from app.domain.entities.audit import AuditEvent
from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord
from app.domain.entities.organization import Organization
from app.domain.entities.organization_application import OrganizationApplication
from app.domain.enums import OrganizationApplicationStatus
from app.repositories.interfaces.audit_repository import AuditRepository


class InMemoryOrganizationApplicationRepository:
    def __init__(
        self,
        audit: AuditRepository,
    ) -> None:
        self._applications: dict[str, OrganizationApplication] = {}
        self._audit = audit
        self.organizations: dict[str, Organization] = {}
        self.outbox: dict[str, EmailNotificationRecord] = {}
        self.provisioned_user_organizations: dict[str, set[str]] = {}

    def create(
        self,
        application: OrganizationApplication,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        if application.application_id in self._applications:
            raise OrganizationApplicationConflictError
        self._applications[application.application_id] = deepcopy(application)
        self._audit.append(
            AuditEvent(
                entity_id=application.application_id,
                actor_id=application.applicant_user_id,
                event_type="ORGANIZATION_APPLICATION_SUBMITTED",
                previous_status=None,
                new_status=application.status.value,
                metadata={"organization_name": application.organization_name},
                timestamp=application.created_at,
            )
        )
        self._enqueue(notification)
        return deepcopy(application)

    def get_by_id(self, application_id: str) -> OrganizationApplication | None:
        application = self._applications.get(application_id)
        return deepcopy(application) if application else None

    def list_by_status(
        self,
        status: OrganizationApplicationStatus,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[OrganizationApplication], str | None]:
        applications = sorted(
            (
                application
                for application in self._applications.values()
                if application.status == status
            ),
            key=lambda application: (application.created_at, application.application_id),
        )
        offset = int(next_token) if next_token else 0
        page = applications[offset : offset + limit]
        next_offset = offset + len(page)
        token = str(next_offset) if next_offset < len(applications) else None
        return deepcopy(page), token

    def rotate_verification_token(
        self,
        application_id: str,
        token_hash: str,
        expires_at: int,
        sent_at: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_status(
            application_id,
            OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION,
        )
        if (
            application.verification_last_sent_at is not None
            and sent_at - application.verification_last_sent_at < 60
        ):
            raise OrganizationApplicationConflictError
        updated = replace(
            application,
            verification_token_hash=token_hash,
            verification_token_expires_at=expires_at,
            verification_last_sent_at=sent_at,
        )
        self._applications[application_id] = updated
        self._audit.append(
            AuditEvent(
                entity_id=application_id,
                actor_id=application.applicant_user_id,
                event_type="ORGANIZATION_EMAIL_VERIFICATION_RESENT",
                previous_status=application.status.value,
                new_status=application.status.value,
                timestamp=datetime.fromtimestamp(sent_at, UTC),
            )
        )
        self._enqueue(notification)
        return deepcopy(updated)

    def verify_email(
        self,
        application_id: str,
        token_hash: str,
        verified_at: str,
        now_epoch: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_status(
            application_id,
            OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION,
        )
        if (
            application.verification_token_hash != token_hash
            or application.verification_token_expires_at is None
            or application.verification_token_expires_at <= now_epoch
        ):
            raise OrganizationApplicationConflictError
        updated = replace(
            application,
            status=OrganizationApplicationStatus.PENDING_VERIFICATION,
            verified_email=application.official_email,
            email_verified_at=datetime.fromisoformat(verified_at),
            verification_token_hash=None,
            verification_token_expires_at=None,
            updated_at=datetime.fromisoformat(verified_at),
        )
        self._applications[application_id] = updated
        self._audit.append(
            AuditEvent(
                entity_id=application_id,
                actor_id=application.applicant_user_id,
                event_type="ORGANIZATION_EMAIL_VERIFIED",
                previous_status=application.status.value,
                new_status=updated.status.value,
                metadata={"verified_email": application.official_email},
                timestamp=updated.email_verified_at or updated.updated_at,
            )
        )
        self._enqueue(notification)
        return deepcopy(updated)

    def approve(
        self,
        application_id: str,
        reviewer_id: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_status(
            application_id,
            OrganizationApplicationStatus.PENDING_VERIFICATION,
        )
        if application.verified_email != application.official_email:
            raise OrganizationApplicationConflictError
        updated = replace(
            application,
            status=OrganizationApplicationStatus.VERIFIED,
            reviewed_by=reviewer_id,
            reviewed_at=datetime.fromisoformat(reviewed_at),
            updated_at=datetime.fromisoformat(reviewed_at),
        )
        self._applications[application_id] = updated
        organization = Organization(
            organization_id=application.application_id,
            name=application.organization_name,
            organization_type=application.organization_type,
            official_email=application.official_email,
            representative_user_id=application.applicant_user_id,
            representative_name=application.representative_name,
            designation=application.designation,
            contact_phone=application.contact_phone,
            address=application.address,
            city=application.city,
            state=application.state,
            website=application.website,
            description=application.description,
            created_at=updated.reviewed_at or updated.updated_at,
            updated_at=updated.reviewed_at or updated.updated_at,
        )
        self.organizations[organization.organization_id] = organization
        self.provisioned_user_organizations.setdefault(
            application.applicant_user_id,
            set(),
        ).add(application.application_id)
        self._audit.append(
            AuditEvent(
                entity_id=application_id,
                actor_id=reviewer_id,
                event_type="ORGANIZATION_APPLICATION_APPROVED",
                previous_status=application.status.value,
                new_status=updated.status.value,
                metadata={
                    "organization_id": application.application_id,
                    "representative_user_id": application.applicant_user_id,
                },
                timestamp=updated.reviewed_at or updated.updated_at,
            )
        )
        self._enqueue(notification)
        return deepcopy(updated)

    def reject(
        self,
        application_id: str,
        reviewer_id: str,
        reason: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_status(
            application_id,
            OrganizationApplicationStatus.PENDING_VERIFICATION,
        )
        updated = replace(
            application,
            status=OrganizationApplicationStatus.REJECTED,
            reviewed_by=reviewer_id,
            rejection_reason=reason,
            reviewed_at=datetime.fromisoformat(reviewed_at),
            updated_at=datetime.fromisoformat(reviewed_at),
        )
        self._applications[application_id] = updated
        self._audit.append(
            AuditEvent(
                entity_id=application_id,
                actor_id=reviewer_id,
                event_type="ORGANIZATION_APPLICATION_REJECTED",
                previous_status=application.status.value,
                new_status=updated.status.value,
                metadata={"reason": reason},
                timestamp=updated.reviewed_at or updated.updated_at,
            )
        )
        self._enqueue(notification)
        return deepcopy(updated)

    def _enqueue(self, notification: EmailNotification | None) -> None:
        if notification is None:
            return
        self.outbox.setdefault(
            notification.notification_id,
            EmailNotificationRecord(
                notification=notification,
                next_attempt_at=int(notification.created_at.timestamp()),
                updated_at=notification.created_at,
            ),
        )

    def _require_status(
        self,
        application_id: str,
        expected_status: OrganizationApplicationStatus,
    ) -> OrganizationApplication:
        application = self._applications.get(application_id)
        if application is None:
            raise OrganizationApplicationNotFoundError
        if application.status != expected_status:
            raise OrganizationApplicationConflictError
        return application
