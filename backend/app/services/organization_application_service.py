import hashlib
import html
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.exceptions import (
    OrganizationApplicationAccessDeniedError,
    OrganizationApplicationConflictError,
    OrganizationApplicationNotFoundError,
    OrganizationEmailVerificationRequiredError,
    PlatformAdminAccessRequiredError,
)
from app.domain.entities.audit import AuditEvent
from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord
from app.domain.entities.organization_application import (
    OrganizationApplication,
    OrganizationDocument,
)
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole, OrganizationApplicationStatus
from app.repositories.interfaces.audit_repository import AuditRepository
from app.repositories.interfaces.organization_application_repository import (
    OrganizationApplicationRepository,
)
from app.repositories.interfaces.organization_document_storage import (
    OrganizationDocumentStorage,
)
from app.schemas.organization_application import OrganizationApplicationCreateRequest
from app.services.email_delivery_service import EmailDeliveryService

VERIFICATION_TOKEN_TTL = timedelta(hours=1)
VERIFICATION_RESEND_COOLDOWN_SECONDS = 60
DOCUMENT_PREVIEW_TTL_SECONDS = 300


class OrganizationApplicationService:
    def __init__(
        self,
        applications: OrganizationApplicationRepository,
        uploads: OrganizationDocumentStorage,
        audit: AuditRepository,
        delivery: EmailDeliveryService,
        platform_admin_email: str,
        frontend_base_url: str,
    ) -> None:
        secure_frontend = frontend_base_url.startswith("https://") or frontend_base_url.startswith(
            "http://localhost:"
        )
        if not platform_admin_email.strip() or not secure_frontend:
            raise RuntimeError(
                "Platform admin email and HTTPS frontend URL are required "
                "for organization onboarding"
            )
        self._applications = applications
        self._uploads = uploads
        self._audit = audit
        self._delivery = delivery
        self._platform_admin_email = platform_admin_email
        self._frontend_base_url = frontend_base_url.rstrip("/")

    def submit(
        self,
        request: OrganizationApplicationCreateRequest,
        actor: User,
    ) -> tuple[OrganizationApplication, bool]:
        official_email = actor.email.strip().casefold()
        if not actor.email_verified or request.official_email.strip().casefold() != official_email:
            raise OrganizationEmailVerificationRequiredError
        now = datetime.now(UTC)
        now_epoch = int(now.timestamp())
        raw_token = secrets.token_urlsafe(32)
        documents = self._validate_documents(request, actor.user_id)
        application = OrganizationApplication(
            application_id=str(uuid4()),
            applicant_user_id=actor.user_id,
            organization_name=request.organization_name,
            organization_type=request.organization_type,
            official_email=official_email,
            representative_name=request.representative_name,
            designation=request.designation,
            contact_phone=request.contact_phone,
            address=request.address,
            city=request.city,
            state=request.state,
            website=request.website,
            description=request.description,
            documents=documents,
            verification_token_hash=self._hash_token(raw_token),
            verification_token_expires_at=int((now + VERIFICATION_TOKEN_TTL).timestamp()),
            verification_last_sent_at=now_epoch,
            created_at=now,
            updated_at=now,
        )
        notification = self._verification_notification(application, raw_token)
        self._uploads.set_organization_document_retention(
            [document.object_key for document in documents],
            "submitted",
        )
        self._applications.create(application, notification)
        return application, self._delivery.deliver(notification.notification_id)

    def get_for_applicant(
        self,
        application_id: str,
        actor: User,
    ) -> OrganizationApplication:
        application = self._get(application_id)
        if application.applicant_user_id != actor.user_id:
            raise OrganizationApplicationAccessDeniedError
        return application

    def resend_verification(
        self,
        application_id: str,
        actor: User,
    ) -> tuple[OrganizationApplication, bool]:
        application = self.get_for_applicant(application_id, actor)
        if application.status != OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION:
            raise OrganizationApplicationConflictError
        now = datetime.now(UTC)
        if (
            application.verification_last_sent_at is not None
            and int(now.timestamp()) - application.verification_last_sent_at
            < VERIFICATION_RESEND_COOLDOWN_SECONDS
        ):
            raise OrganizationApplicationConflictError
        raw_token = secrets.token_urlsafe(32)
        notification = self._verification_notification(
            application,
            raw_token,
            valid_until_epoch=int((now + VERIFICATION_TOKEN_TTL).timestamp()),
            notification_id=(
                f"{application.application_id}:verification:{self._hash_token(raw_token)[:16]}"
            ),
        )
        updated = self._applications.rotate_verification_token(
            application_id,
            self._hash_token(raw_token),
            int((now + VERIFICATION_TOKEN_TTL).timestamp()),
            int(now.timestamp()),
            notification,
        )
        return updated, self._delivery.deliver(notification.notification_id)

    def verify_email(
        self,
        application_id: str,
        raw_token: str,
    ) -> tuple[OrganizationApplication, bool]:
        now = datetime.now(UTC)
        current = self._get(application_id)
        notification = self._admin_review_notification(current)
        application = self._applications.verify_email(
            application_id,
            self._hash_token(raw_token),
            now.isoformat(),
            int(now.timestamp()),
            notification,
        )
        return application, self._delivery.deliver(notification.notification_id)

    def list_pending(
        self,
        reviewer: User,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[OrganizationApplication], str | None]:
        self._require_platform_admin(reviewer)
        return self._applications.list_by_status(
            OrganizationApplicationStatus.PENDING_VERIFICATION,
            limit,
            next_token,
        )

    def get_for_review(
        self,
        application_id: str,
        reviewer: User,
    ) -> OrganizationApplication:
        self._require_platform_admin(reviewer)
        application = self._get(application_id)
        if application.status == OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION:
            raise OrganizationApplicationConflictError
        return application

    def approve(
        self,
        application_id: str,
        reviewer: User,
    ) -> tuple[OrganizationApplication, bool]:
        self._require_platform_admin(reviewer)
        now = datetime.now(UTC)
        current = self._get(application_id)
        notification = self._representative_notification(
            current,
            "Your Foundly organization has been approved",
            (
                f"Your organization, {current.organization_name}, is verified. "
                "Sign in with your verified organization email to open its dashboard."
            ),
            f"{application_id}:approved",
        )
        application = self._applications.approve(
            application_id,
            reviewer.user_id,
            now.isoformat(),
            notification,
        )
        self._uploads.set_organization_document_retention(
            [document.object_key for document in application.documents],
            "approved",
        )
        sent = self._delivery.deliver(notification.notification_id)
        return application, sent

    def reject(
        self,
        application_id: str,
        reviewer: User,
        reason: str,
    ) -> tuple[OrganizationApplication, bool]:
        self._require_platform_admin(reviewer)
        now = datetime.now(UTC)
        current = self._get(application_id)
        reason = reason.strip()
        notification = self._representative_notification(
            current,
            "Update on your Foundly organization application",
            f"Your application was not approved. Review reason: {reason}",
            f"{application_id}:rejected",
        )
        application = self._applications.reject(
            application_id,
            reviewer.user_id,
            reason,
            now.isoformat(),
            notification,
        )
        self._uploads.set_organization_document_retention(
            [document.object_key for document in application.documents],
            "rejected",
        )
        sent = self._delivery.deliver(notification.notification_id)
        return application, sent

    def list_failed_notifications(
        self,
        reviewer: User,
        limit: int,
    ) -> list[EmailNotificationRecord]:
        self._require_platform_admin(reviewer)
        return self._delivery.list_failed(limit)

    def retry_failed_notification(
        self,
        notification_id: str,
        reviewer: User,
    ) -> EmailNotificationRecord | None:
        self._require_platform_admin(reviewer)
        current = self._delivery.get(notification_id)
        if current is None or current.status != "FAILED":
            return None
        self._delivery.retry_failed(notification_id, reviewer)
        return self._delivery.get(notification_id)

    def presign_document_preview(
        self,
        application_id: str,
        document_id: str,
        reviewer: User,
    ) -> tuple[str, datetime]:
        self._require_platform_admin(reviewer)
        application = self._get(application_id)
        if application.status != OrganizationApplicationStatus.PENDING_VERIFICATION:
            raise OrganizationApplicationConflictError
        document = next(
            (item for item in application.documents if item.document_id == document_id),
            None,
        )
        if document is None:
            raise OrganizationApplicationNotFoundError
        url, expires_at = self._uploads.presign_organization_document_download(
            document.object_key,
            DOCUMENT_PREVIEW_TTL_SECONDS,
        )
        self._audit.append(
            AuditEvent(
                entity_id=application_id,
                actor_id=reviewer.user_id,
                event_type="ORGANIZATION_DOCUMENT_PREVIEW_ISSUED",
                previous_status=application.status.value,
                new_status=application.status.value,
                metadata={"document_id": document_id},
            )
        )
        return url, expires_at

    def presign_document_upload(
        self,
        mime_type: str,
        size_bytes: int,
        actor: User,
    ) -> tuple[str, str, datetime]:
        if not actor.email_verified:
            raise OrganizationEmailVerificationRequiredError
        return self._uploads.presign_organization_document(
            actor.user_id,
            mime_type,
            size_bytes,
        )

    def _validate_documents(
        self,
        request: OrganizationApplicationCreateRequest,
        user_id: str,
    ) -> tuple[OrganizationDocument, ...]:
        documents = []
        seen_keys: set[str] = set()
        for document in request.documents:
            if document.object_key in seen_keys:
                raise OrganizationApplicationConflictError
            seen_keys.add(document.object_key)
            content_type, size_bytes = self._uploads.validate_organization_document(
                document.object_key,
                user_id,
            )
            documents.append(
                OrganizationDocument(
                    document_id=hashlib.sha256(document.object_key.encode()).hexdigest()[:24],
                    object_key=document.object_key,
                    filename=document.filename,
                    content_type=content_type,
                    size_bytes=size_bytes,
                )
            )
        return tuple(documents)

    def _verification_notification(
        self,
        application: OrganizationApplication,
        raw_token: str,
        valid_until_epoch: int | None = None,
        notification_id: str | None = None,
    ) -> EmailNotification:
        link = (
            f"{self._frontend_base_url}/organizations/verify-email"
            f"?application_id={application.application_id}&token={raw_token}"
        )
        safe_name = html.escape(application.organization_name)
        return self._notification(
            application,
            "ORGANIZATION_EMAIL_VERIFICATION",
            application.official_email,
            "Verify your Foundly organization email",
            (
                f"Verify the official email for {application.organization_name} "
                f"within one hour: {link}"
            ),
            (
                f"<p>Verify the official email for <strong>{safe_name}</strong>.</p>"
                f'<p><a href="{html.escape(link, quote=True)}">Verify email</a></p>'
                "<p>This link expires in one hour and can only be used once.</p>"
            ),
            notification_id,
            valid_until_epoch=(valid_until_epoch or application.verification_token_expires_at),
        )

    def _admin_review_notification(self, application: OrganizationApplication) -> EmailNotification:
        review_link = (
            f"{self._frontend_base_url}/platform-admin/organizations/{application.application_id}"
        )
        safe_name = html.escape(application.organization_name)
        safe_email = html.escape(application.official_email)
        safe_representative = html.escape(application.representative_name)
        safe_designation = html.escape(application.designation)
        documents = "".join(
            f"<li>{html.escape(document.filename)}</li>" for document in application.documents
        )
        document_names = ", ".join(document.filename for document in application.documents)
        registered_at = application.created_at.isoformat()
        html_body = (
            f"<h1>Organization application ready for review</h1>"
            f"<p><strong>Organization:</strong> {safe_name}</p>"
            f"<p><strong>Application ID:</strong> {application.application_id}</p>"
            f"<p><strong>Official email:</strong> {safe_email}</p>"
            f"<p><strong>Representative:</strong> {safe_representative} "
            f"({safe_designation})</p>"
            f"<p><strong>Phone:</strong> {html.escape(application.contact_phone)}</p>"
            f"<p><strong>Location:</strong> {html.escape(application.city)}, "
            f"{html.escape(application.state)}</p>"
            f"<p><strong>Registered:</strong> {registered_at}</p>"
            f"<ul>{documents}</ul>"
            f'<p><a href="{html.escape(review_link, quote=True)}" '
            'style="display:inline-block;padding:12px 20px;background:#0891b2;'
            'color:#ffffff;text-decoration:none;font-weight:bold">REVIEW ORGANIZATION</a></p>'
            "<p>This link does not approve the application. Sign in to Foundly "
            "and explicitly complete the review.</p>"
        )
        text_body = (
            f"Organization: {application.organization_name}\n"
            f"Application ID: {application.application_id}\n"
            f"Official email: {application.official_email}\n"
            f"Representative: {application.representative_name} ({application.designation})\n"
            f"Phone: {application.contact_phone}\n"
            f"Location: {application.city}, {application.state}\n"
            f"Registered: {registered_at}\n"
            f"Documents: {document_names}\n"
            f"Review organization: {review_link}\n"
            "This link does not approve the application. Sign in and explicitly review it."
        )
        return self._notification(
            application,
            "ORGANIZATION_REVIEW_READY",
            self._platform_admin_email,
            f"Organization application ready for review: {application.organization_name}",
            text_body,
            html_body,
        )

    def _representative_notification(
        self,
        application: OrganizationApplication,
        subject: str,
        message: str,
        notification_id: str,
    ) -> EmailNotification:
        safe_message = html.escape(message)
        return self._notification(
            application,
            "ORGANIZATION_APPLICATION_DECISION",
            application.official_email,
            subject,
            message,
            f"<p>{safe_message}</p>",
            notification_id,
        )

    @staticmethod
    def _notification(
        application: OrganizationApplication,
        event_type: str,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        notification_id: str | None = None,
        valid_until_epoch: int | None = None,
    ) -> EmailNotification:
        now = datetime.now(UTC)
        return EmailNotification(
            notification_id=notification_id or f"{application.application_id}:{event_type}",
            event_type=event_type,
            recipient=recipient,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            created_at=now,
            valid_until_epoch=valid_until_epoch,
        )

    def _get(self, application_id: str) -> OrganizationApplication:
        application = self._applications.get_by_id(application_id)
        if application is None:
            raise OrganizationApplicationNotFoundError
        return application

    @staticmethod
    def _require_platform_admin(actor: User) -> None:
        if actor.application_role != ApplicationRole.PLATFORM_ADMIN:
            raise PlatformAdminAccessRequiredError

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
