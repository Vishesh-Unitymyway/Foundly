from functools import lru_cache

from app.ai.embeddings.bedrock import BedrockEmbeddingProvider
from app.ai.providers.strands_report_provider import StrandsReportUnderstandingProvider
from app.ai.report_understanding_service import ReportUnderstandingService
from app.core.config import get_settings
from app.domain.entities.organization import Organization
from app.domain.enums import OrganizationStatus
from app.infrastructure.aws.dynamodb_audit_repository import DynamoDbAuditRepository
from app.infrastructure.aws.dynamodb_claim_repository import DynamoDbClaimRepository
from app.infrastructure.aws.dynamodb_email_outbox_repository import (
    DynamoDbEmailOutboxRepository,
)
from app.infrastructure.aws.dynamodb_match_repository import DynamoDbMatchRepository
from app.infrastructure.aws.dynamodb_notification_repository import (
    DynamoDbNotificationRepository,
)
from app.infrastructure.aws.dynamodb_organization_application_repository import (
    DynamoDbOrganizationApplicationRepository,
)
from app.infrastructure.aws.dynamodb_organization_repository import (
    DynamoDbOrganizationRepository,
)
from app.infrastructure.aws.dynamodb_report_repository import DynamoDbReportRepository
from app.infrastructure.aws.dynamodb_user_repository import DynamoDbUserRepository
from app.infrastructure.aws.dynamodb_venue_repository import DynamoDbVenueRepository
from app.infrastructure.aws.s3_upload_repository import S3UploadRepository
from app.matching.candidate_service import CandidateService
from app.repositories.interfaces.claim_repository import ClaimRepository
from app.repositories.interfaces.email_outbox_repository import EmailOutboxRepository
from app.repositories.interfaces.organization_application_repository import (
    OrganizationApplicationRepository,
)
from app.repositories.interfaces.organization_repository import OrganizationRepository
from app.repositories.interfaces.report_repository import ReportRepository
from app.repositories.interfaces.venue_repository import VenueRepository
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_claim_repository import InMemoryClaimRepository
from app.repositories.local.in_memory_email_outbox_repository import (
    InMemoryEmailOutboxRepository,
)
from app.repositories.local.in_memory_match_repository import InMemoryMatchRepository
from app.repositories.local.in_memory_notification_repository import (
    InMemoryNotificationRepository,
)
from app.repositories.local.in_memory_organization_application_repository import (
    InMemoryOrganizationApplicationRepository,
)
from app.repositories.local.in_memory_organization_repository import (
    InMemoryOrganizationRepository,
)
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
from app.repositories.local.in_memory_upload_repository import InMemoryUploadRepository
from app.repositories.local.in_memory_venue_repository import InMemoryVenueRepository
from app.services.email_delivery_service import EmailDeliveryService
from app.services.email_provider import SesEmailProvider, UnconfiguredEmailProvider
from app.services.handover_service import HandoverService
from app.services.match_notification_service import MatchNotificationService
from app.services.organization_application_service import OrganizationApplicationService
from app.services.report_service import ReportService
from app.services.upload_service import UploadService


@lru_cache
def get_report_repository() -> ReportRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.reports_table_name:
            raise RuntimeError("REPORTS_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbReportRepository(settings.reports_table_name, settings.aws_region)
    return InMemoryReportRepository()


@lru_cache
def get_user_repository() -> DynamoDbUserRepository:
    settings = get_settings()
    if settings.data_backend != "dynamodb" or not settings.users_table_name:
        raise RuntimeError("USERS_TABLE_NAME is required for DynamoDB authorization")
    return DynamoDbUserRepository(settings.users_table_name, settings.aws_region)


@lru_cache
def get_venue_repository() -> VenueRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.venues_table_name:
            raise RuntimeError("VENUES_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbVenueRepository(settings.venues_table_name, settings.aws_region)
    return InMemoryVenueRepository()


@lru_cache
def get_upload_repository() -> InMemoryUploadRepository:
    return InMemoryUploadRepository()


@lru_cache
def get_upload_service() -> UploadService:
    return UploadService(get_upload_repository())


@lru_cache
def get_s3_upload_repository() -> S3UploadRepository:
    settings = get_settings()
    if not settings.uploads_bucket_name:
        raise RuntimeError("UPLOADS_BUCKET_NAME is required for S3 mode")
    return S3UploadRepository(settings.uploads_bucket_name, settings.aws_region)


@lru_cache
def get_match_repository() -> InMemoryMatchRepository | DynamoDbMatchRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.matches_table_name:
            raise RuntimeError("MATCHES_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbMatchRepository(settings.matches_table_name, settings.aws_region)
    return InMemoryMatchRepository()


@lru_cache
def get_notification_repository():
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.notifications_table_name:
            raise RuntimeError("NOTIFICATIONS_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbNotificationRepository(
            settings.notifications_table_name,
            settings.aws_region,
        )
    return InMemoryNotificationRepository()


@lru_cache
def get_match_notification_service() -> MatchNotificationService:
    settings = get_settings()
    email_delivery = None
    user_repository = None
    if settings.data_backend == "dynamodb" and settings.ses_from_email:
        email_delivery = get_email_delivery_service()
        user_repository = get_user_repository()
    return MatchNotificationService(
        get_notification_repository(),
        email_delivery,
        user_repository,
        settings.frontend_base_url,
    )


@lru_cache
def get_candidate_service() -> CandidateService:
    settings = get_settings()
    embedding_provider = None
    if settings.ai_provider == "bedrock" and settings.bedrock_model_id:
        embedding_provider = BedrockEmbeddingProvider(
            settings.bedrock_model_id,
            settings.bedrock_region or settings.aws_region,
        )
    return CandidateService(
        get_report_repository(),
        embedding_provider=embedding_provider,
        venue_repository=get_venue_repository(),
        organization_repository=get_organization_repository(),
    )


@lru_cache
def get_claim_repository() -> ClaimRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if (
            not settings.claims_table_name
            or not settings.reports_table_name
            or not settings.matches_table_name
        ):
            raise RuntimeError(
                "CLAIMS_TABLE_NAME, REPORTS_TABLE_NAME, and MATCHES_TABLE_NAME are required"
            )
        return DynamoDbClaimRepository(
            settings.claims_table_name,
            settings.reports_table_name,
            settings.aws_region,
            matches_table_name=settings.matches_table_name,
        )
    if settings.environment != "local":
        raise RuntimeError("Non-local environments must use DynamoDB claims persistence")
    return InMemoryClaimRepository(get_report_repository())


@lru_cache
def get_audit_repository() -> InMemoryAuditRepository | DynamoDbAuditRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.audit_events_table_name:
            raise RuntimeError("AUDIT_EVENTS_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbAuditRepository(
            settings.audit_events_table_name,
            settings.aws_region,
        )
    return InMemoryAuditRepository()


@lru_cache
def get_organization_application_repository() -> OrganizationApplicationRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        required = (
            settings.organization_applications_table_name,
            settings.organizations_table_name,
            settings.users_table_name,
            settings.audit_events_table_name,
            settings.email_outbox_table_name,
        )
        if not all(required):
            raise RuntimeError("Organization application and authorization tables are required")
        return DynamoDbOrganizationApplicationRepository(
            settings.organization_applications_table_name,
            settings.organizations_table_name,
            settings.users_table_name,
            settings.audit_events_table_name,
            settings.email_outbox_table_name,
            settings.aws_region,
        )
    if settings.environment != "local":
        raise RuntimeError("Non-local environments must use DynamoDB organization applications")
    return InMemoryOrganizationApplicationRepository(get_audit_repository())


@lru_cache
def get_organization_repository() -> OrganizationRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.organizations_table_name:
            raise RuntimeError("ORGANIZATIONS_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbOrganizationRepository(
            settings.organizations_table_name,
            settings.aws_region,
        )
    if settings.environment != "local":
        raise RuntimeError("Non-local environments must use DynamoDB organizations")
    applications = get_organization_application_repository()
    organizations = getattr(applications, "organizations", None)
    if organizations is None:
        raise RuntimeError("Local organization repository is unavailable")
    if not organizations:
        organizations["demo-parul-university"] = Organization(
            organization_id="demo-parul-university",
            name="Parul University — DEMO",
            organization_type="UNIVERSITY",
            official_email="parul-demo@example.com",
            representative_user_id="demo-seed-no-login",
            representative_name="Parul Demo Representative",
            designation="Demo Organization Coordinator",
            contact_phone="+1-202-555-0101",
            address="100 Demo Avenue",
            city="Example City",
            state="Test State",
            website="https://parul-demo.example.com",
            description=(
                "Fictional Foundly development demo; not affiliated with any real university."
            ),
            status=OrganizationStatus.VERIFIED,
        )
    return InMemoryOrganizationRepository(organizations)


@lru_cache
def get_report_service() -> ReportService:
    settings = get_settings()
    understanding_service = ReportUnderstandingService(max_retries=1)
    if settings.ai_provider == "strands" and settings.bedrock_model_id:
        understanding_service = ReportUnderstandingService(
            provider=StrandsReportUnderstandingProvider(
                model_id=settings.bedrock_model_id,
                region_name=settings.bedrock_region or settings.aws_region,
            ),
            max_retries=1,
        )
    return ReportService(
        get_report_repository(),
        understanding_service,
        get_venue_repository(),
        get_organization_repository(),
    )


@lru_cache
def get_email_outbox_repository() -> EmailOutboxRepository:
    settings = get_settings()
    if settings.data_backend == "dynamodb":
        if not settings.email_outbox_table_name:
            raise RuntimeError("EMAIL_OUTBOX_TABLE_NAME is required for DynamoDB mode")
        return DynamoDbEmailOutboxRepository(
            settings.email_outbox_table_name,
            settings.aws_region,
        )
    applications = get_organization_application_repository()
    records = getattr(applications, "outbox", None)
    if records is None:
        raise RuntimeError("Local email outbox is unavailable")
    return InMemoryEmailOutboxRepository(records)


@lru_cache
def get_email_provider():
    settings = get_settings()
    if settings.ses_from_email:
        return SesEmailProvider(settings.ses_from_email, settings.aws_region)
    if settings.environment == "local":
        return UnconfiguredEmailProvider()
    raise RuntimeError("SES_FROM_EMAIL is required for organization email notifications")


@lru_cache
def get_email_delivery_service() -> EmailDeliveryService:
    return EmailDeliveryService(
        get_email_outbox_repository(),
        get_email_provider(),
        get_audit_repository(),
    )


@lru_cache
def get_organization_application_service() -> OrganizationApplicationService:
    settings = get_settings()
    return OrganizationApplicationService(
        get_organization_application_repository(),
        get_s3_upload_repository(),
        get_audit_repository(),
        get_email_delivery_service(),
        settings.platform_admin_verification_email,
        settings.frontend_base_url,
    )


@lru_cache
def get_handover_service() -> HandoverService:
    return HandoverService(
        get_claim_repository(),
        get_report_repository(),
        get_audit_repository(),
        get_match_repository(),
        get_match_notification_service(),
    )
