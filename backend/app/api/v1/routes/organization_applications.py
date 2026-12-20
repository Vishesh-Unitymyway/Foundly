from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.container import get_organization_application_service
from app.api.v1.dependencies import get_current_user
from app.core.exceptions import (
    OrganizationEmailVerificationRequiredError,
    PlatformAdminAccessRequiredError,
)
from app.domain.entities.organization_application import OrganizationApplication
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole
from app.schemas.organization_application import (
    FailedEmailNotificationResponse,
    OrganizationApplicationCreateRequest,
    OrganizationApplicationPageResponse,
    OrganizationApplicationResponse,
    OrganizationApplicationStatusResponse,
    OrganizationApplicationSubmissionResponse,
    OrganizationDocumentPresignRequest,
    OrganizationDocumentPresignResponse,
    OrganizationDocumentPreviewResponse,
    RejectOrganizationApplicationRequest,
    RetryEmailNotificationResponse,
    VerifyOrganizationEmailRequest,
)

router = APIRouter(tags=["organization-applications"])
admin_router = APIRouter(
    prefix="/platform-admin/organization-applications",
    tags=["platform-admin-organizations"],
)


@admin_router.get(
    "/notifications/failed",
    response_model=list[FailedEmailNotificationResponse],
)
async def list_failed_email_notifications(
    limit: int = Query(default=25, ge=1, le=100),
    actor: User = Depends(get_current_user),
) -> list[FailedEmailNotificationResponse]:
    _require_platform_admin(actor)
    records = get_organization_application_service().list_failed_notifications(actor, limit)
    return [
        FailedEmailNotificationResponse(
            notification_id=record.notification.notification_id,
            event_type=record.notification.event_type,
            recipient=record.notification.recipient,
            subject=record.notification.subject,
            status=record.status,
            attempt_count=record.attempt_count,
            last_error=record.last_error,
            created_at=record.notification.created_at,
            updated_at=record.updated_at,
        )
        for record in records
    ]


@admin_router.post(
    "/notifications/{notification_id}/retry",
    response_model=RetryEmailNotificationResponse,
)
async def retry_failed_email_notification(
    notification_id: str,
    actor: User = Depends(get_current_user),
) -> RetryEmailNotificationResponse:
    _require_platform_admin(actor)
    record = get_organization_application_service().retry_failed_notification(
        notification_id,
        actor,
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Failed email notification was not found.",
        )
    return RetryEmailNotificationResponse(
        notification_id=notification_id,
        status=record.status,
        delivered=record.status == "SENT",
    )


def _response(application: OrganizationApplication) -> OrganizationApplicationResponse:
    return OrganizationApplicationResponse(
        application_id=application.application_id,
        organization_name=application.organization_name,
        organization_type=application.organization_type,
        official_email=application.official_email,
        representative_name=application.representative_name,
        designation=application.designation,
        contact_phone=application.contact_phone,
        address=application.address,
        city=application.city,
        state=application.state,
        website=application.website,
        description=application.description,
        documents=[
            {
                "document_id": document.document_id,
                "filename": document.filename,
                "content_type": document.content_type,
                "size_bytes": document.size_bytes,
            }
            for document in application.documents
        ],
        status=application.status,
        verified_email=application.verified_email,
        email_verified_at=application.email_verified_at,
        reviewed_by=application.reviewed_by,
        reviewed_at=application.reviewed_at,
        rejection_reason=application.rejection_reason,
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def _require_platform_admin(actor: User) -> None:
    if actor.application_role != ApplicationRole.PLATFORM_ADMIN:
        raise PlatformAdminAccessRequiredError


@router.post("/organization-applications/documents/presign")
async def presign_organization_document(
    request: OrganizationDocumentPresignRequest,
    actor: User = Depends(get_current_user),
) -> OrganizationDocumentPresignResponse:
    if not actor.email_verified:
        raise OrganizationEmailVerificationRequiredError
    object_key, upload_url, expires_at = (
        get_organization_application_service().presign_document_upload(
            request.content_type,
            request.size_bytes,
            actor,
        )
    )
    return OrganizationDocumentPresignResponse(
        object_key=object_key,
        upload_url=upload_url,
        expires_at=expires_at,
    )


@router.post(
    "/organization-applications",
    response_model=OrganizationApplicationSubmissionResponse,
)
async def submit_organization_application(
    request: OrganizationApplicationCreateRequest,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationSubmissionResponse:
    application, email_sent = get_organization_application_service().submit(request, actor)
    return OrganizationApplicationSubmissionResponse(
        application=_response(application),
        verification_email_sent=email_sent,
    )


@router.get(
    "/organization-applications/{application_id}",
    response_model=OrganizationApplicationResponse,
)
async def get_organization_application(
    application_id: str,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationResponse:
    application = get_organization_application_service().get_for_applicant(
        application_id,
        actor,
    )
    return _response(application)


@router.post(
    "/organization-applications/{application_id}/resend-verification",
    response_model=OrganizationApplicationStatusResponse,
)
async def resend_organization_email_verification(
    application_id: str,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationStatusResponse:
    application, email_sent = get_organization_application_service().resend_verification(
        application_id, actor
    )
    return OrganizationApplicationStatusResponse(
        application_id=application.application_id,
        status=application.status,
        verification_email_sent=email_sent,
    )


@router.post(
    "/organization-applications/{application_id}/verify-email",
    response_model=OrganizationApplicationStatusResponse,
)
async def verify_organization_email(
    application_id: str,
    request: VerifyOrganizationEmailRequest,
) -> OrganizationApplicationStatusResponse:
    application, admin_notification_sent = get_organization_application_service().verify_email(
        application_id,
        request.token,
    )
    return OrganizationApplicationStatusResponse(
        application_id=application.application_id,
        status=application.status,
        admin_notification_sent=admin_notification_sent,
    )


@admin_router.get("", response_model=OrganizationApplicationPageResponse)
async def list_pending_organization_applications(
    limit: int = Query(default=25, ge=1, le=100),
    next_token: str | None = None,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationPageResponse:
    _require_platform_admin(actor)
    applications, token = get_organization_application_service().list_pending(
        actor,
        limit,
        next_token,
    )
    return OrganizationApplicationPageResponse(
        applications=[_response(application) for application in applications],
        next_token=token,
    )


@admin_router.get("/{application_id}", response_model=OrganizationApplicationResponse)
async def get_pending_organization_application(
    application_id: str,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationResponse:
    _require_platform_admin(actor)
    application = get_organization_application_service().get_for_review(
        application_id,
        actor,
    )
    return _response(application)


@admin_router.post(
    "/{application_id}/documents/{document_id}/preview",
    response_model=OrganizationDocumentPreviewResponse,
)
async def preview_organization_document(
    application_id: str,
    document_id: str,
    actor: User = Depends(get_current_user),
) -> OrganizationDocumentPreviewResponse:
    _require_platform_admin(actor)
    url, expires_at = get_organization_application_service().presign_document_preview(
        application_id,
        document_id,
        actor,
    )
    return OrganizationDocumentPreviewResponse(url=url, expires_at=expires_at)


@admin_router.post(
    "/{application_id}/approve",
    response_model=OrganizationApplicationStatusResponse,
)
async def approve_organization_application(
    application_id: str,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationStatusResponse:
    _require_platform_admin(actor)
    application, email_sent = get_organization_application_service().approve(
        application_id,
        actor,
    )
    return OrganizationApplicationStatusResponse(
        application_id=application.application_id,
        status=application.status,
        representative_notification_sent=email_sent,
    )


@admin_router.post(
    "/{application_id}/reject",
    response_model=OrganizationApplicationStatusResponse,
)
async def reject_organization_application(
    application_id: str,
    request: RejectOrganizationApplicationRequest,
    actor: User = Depends(get_current_user),
) -> OrganizationApplicationStatusResponse:
    _require_platform_admin(actor)
    application, email_sent = get_organization_application_service().reject(
        application_id,
        actor,
        request.reason,
    )
    return OrganizationApplicationStatusResponse(
        application_id=application.application_id,
        status=application.status,
        representative_notification_sent=email_sent,
    )
