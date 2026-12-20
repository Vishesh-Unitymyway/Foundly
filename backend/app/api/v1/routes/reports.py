from fastapi import APIRouter, Depends, Header, Query

from app.api.v1.container import (
    get_candidate_service,
    get_match_notification_service,
    get_match_repository,
    get_report_repository,
    get_report_service,
    get_s3_upload_repository,
    get_upload_service,
)
from app.api.v1.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.entities.user import User
from app.domain.enums import FoundReportStatus, LostReportStatus, MatchStatus, ReportType
from app.matching.explanations import (
    POSSIBLE_MATCH_THRESHOLD,
    matching_label,
    suggested_next_action,
)
from app.schemas.match import MatchNotificationResponse, MatchResponse
from app.schemas.report import (
    CreateReportRequest,
    PaginatedReportsResponse,
    ReportResponse,
)

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("", response_model=ReportResponse, status_code=201)
async def create_report(
    request: CreateReportRequest,
    actor: User = Depends(get_current_user),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=255,
    ),
) -> ReportResponse:
    report_service = get_report_service()
    settings = get_settings()
    if settings.environment != "local":
        for object_key in request.image_object_keys:
            get_s3_upload_repository().validate_completed_upload(object_key, actor.user_id)
    else:
        upload_service = get_upload_service()
        upload_service.require_completed_uploads(request.image_object_keys, actor)
    report = report_service.create_report(request, actor, idempotency_key)
    matches = get_candidate_service().find_matches(report)
    get_match_repository().replace_for_report(report.report_id, matches)
    for match in matches:
        lost = get_report_repository().get_by_id(match.lost_report_id)
        found = get_report_repository().get_by_id(match.found_report_id)
        if lost is not None and found is not None:
            get_match_notification_service().notify_match(match, lost, found)
    return report_service.public_response(report)


@router.get("/mine", response_model=PaginatedReportsResponse)
async def list_my_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(get_current_user),
) -> PaginatedReportsResponse:
    report_service = get_report_service()
    reports = report_service.list_mine(actor)
    page = reports[offset : offset + limit]
    return PaginatedReportsResponse(
        items=[report_service.public_response(report) for report in page],
        limit=limit,
        offset=offset,
        has_more=offset + limit < len(reports),
    )


@router.get("/matches/mine", response_model=list[MatchNotificationResponse])
async def list_my_match_notifications(
    actor: User = Depends(get_current_user),
) -> list[MatchNotificationResponse]:
    report_service = get_report_service()
    own_reports = report_service.list_mine(actor)
    report_repository = get_report_repository()
    matches_by_id = {}

    for own_report in own_reports:
        for match in get_match_repository().list_for_report(own_report.report_id):
            if (
                match.score < POSSIBLE_MATCH_THRESHOLD
                or match.match_status != MatchStatus.SUGGESTED
                or match.match_id in matches_by_id
            ):
                continue
            counterpart_id = (
                match.found_report_id
                if match.lost_report_id == own_report.report_id
                else match.lost_report_id
            )
            counterpart = report_repository.get_by_id(counterpart_id)
            if counterpart is None or counterpart.organization_id != own_report.organization_id:
                continue
            own_status_is_open = (
                own_report.status == LostReportStatus.ACTIVE
                if own_report.report_type == ReportType.LOST
                else own_report.status in {FoundReportStatus.REPORTED, FoundReportStatus.IN_CUSTODY}
            )
            counterpart_status_is_open = (
                counterpart.status == LostReportStatus.ACTIVE
                if counterpart.report_type == ReportType.LOST
                else counterpart.status
                in {FoundReportStatus.REPORTED, FoundReportStatus.IN_CUSTODY}
            )
            if not own_status_is_open or not counterpart_status_is_open:
                continue
            matches_by_id[match.match_id] = MatchNotificationResponse(
                match_id=match.match_id,
                report_id=own_report.report_id,
                counterpart_report_id=counterpart_id,
                counterpart_report_type=counterpart.report_type,
                counterpart_category=counterpart.category,
                score=match.score,
                label=matching_label(match.score),
                created_at=match.created_at,
            )

    return sorted(matches_by_id.values(), key=lambda item: item.created_at, reverse=True)


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: str,
    actor: User = Depends(get_current_user),
) -> ReportResponse:
    report_service = get_report_service()
    report = report_service.get_report(report_id, actor)
    return report_service.public_response(report)


@router.get("/{report_id}/matches", response_model=list[MatchResponse])
async def list_report_matches(
    report_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    actor: User = Depends(get_current_user),
) -> list[MatchResponse]:
    report_service = get_report_service()
    report = report_service.get_report(report_id, actor)
    own_report_is_active = (
        report.status == LostReportStatus.ACTIVE
        if report.report_type == ReportType.LOST
        else report.status in {FoundReportStatus.REPORTED, FoundReportStatus.IN_CUSTODY}
    )
    if not own_report_is_active or report.organization_id is None:
        return []

    reports_repository = get_report_repository()
    responses = []
    for match in get_match_repository().list_for_report(report.report_id):
        if match.match_status != MatchStatus.SUGGESTED or match.score < POSSIBLE_MATCH_THRESHOLD:
            continue
        counterpart_id = (
            match.found_report_id
            if match.lost_report_id == report.report_id
            else match.lost_report_id
        )
        counterpart = reports_repository.get_by_id(counterpart_id)
        if (
            counterpart is None
            or counterpart.organization_id != report.organization_id
            or counterpart.status
            not in {
                LostReportStatus.ACTIVE,
                FoundReportStatus.REPORTED,
                FoundReportStatus.IN_CUSTODY,
            }
        ):
            continue
        public_counterpart = report_service.public_response(counterpart)
        responses.append(
            MatchResponse(
                match_id=match.match_id,
                lost_report_id=match.lost_report_id,
                found_report_id=match.found_report_id,
                score=match.score,
                score_breakdown=match.score_breakdown,
                explanation=match.explanation,
                matching_reasons=list(match.matching_reasons),
                conflicting_attributes=list(match.conflicting_attributes),
                missing_information=list(match.missing_information),
                matching_method=match.matching_method,
                label=matching_label(match.score),
                suggested_next_action=suggested_next_action(
                    match.score,
                    list(match.conflicting_attributes),
                ),
                match_status=match.match_status,
                created_at=match.created_at,
                counterpart_report=public_counterpart,
            )
        )
        if len(responses) >= limit:
            break
    return responses


@router.post("/{report_id}/cancel", response_model=ReportResponse)
async def cancel_report(
    report_id: str,
    actor: User = Depends(get_current_user),
) -> ReportResponse:
    report_service = get_report_service()
    report = report_service.cancel_report(report_id, actor)
    return report_service.public_response(report)
