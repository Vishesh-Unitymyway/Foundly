from functools import lru_cache

from app.ai.providers.strands_report_provider import StrandsReportUnderstandingProvider
from app.ai.report_understanding_service import ReportUnderstandingService
from app.core.config import get_settings
from app.infrastructure.aws.dynamodb_audit_repository import DynamoDbAuditRepository
from app.infrastructure.aws.dynamodb_match_repository import DynamoDbMatchRepository
from app.infrastructure.aws.dynamodb_report_repository import DynamoDbReportRepository
from app.infrastructure.aws.dynamodb_user_repository import DynamoDbUserRepository
from app.infrastructure.aws.s3_upload_repository import S3UploadRepository
from app.matching.candidate_service import CandidateService
from app.repositories.interfaces.report_repository import ReportRepository
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_claim_repository import InMemoryClaimRepository
from app.repositories.local.in_memory_match_repository import InMemoryMatchRepository
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
from app.repositories.local.in_memory_upload_repository import InMemoryUploadRepository
from app.services.handover_service import HandoverService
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
def get_upload_repository() -> InMemoryUploadRepository:
    return InMemoryUploadRepository()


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
    return ReportService(get_report_repository(), understanding_service)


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
def get_candidate_service() -> CandidateService:
    return CandidateService(get_report_repository())


@lru_cache
def get_claim_repository() -> InMemoryClaimRepository:
    return InMemoryClaimRepository()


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
def get_handover_service() -> HandoverService:
    return HandoverService(
        get_claim_repository(),
        get_report_repository(),
        get_audit_repository(),
    )
