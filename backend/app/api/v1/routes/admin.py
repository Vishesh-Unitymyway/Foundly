from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.v1.container import (
    get_audit_repository,
    get_claim_repository,
    get_handover_service,
    get_match_repository,
    get_report_repository,
    get_report_service,
    get_s3_upload_repository,
)
from app.api.v1.dependencies import get_current_user
from app.api.v1.routes.claims import claim_response
from app.core.exceptions import AdminAccessRequiredError, ClaimNotFoundError
from app.domain.entities.user import User
from app.domain.enums import (
    ApplicationRole,
    FoundReportStatus,
    LostReportStatus,
    MatchStatus,
)
from app.matching.explanations import (
    POSSIBLE_MATCH_THRESHOLD,
    matching_label,
    suggested_next_action,
)
from app.schemas.claim import (
    AuditEventResponse,
    ClaimResponse,
    ClaimReviewRequest,
    CompleteHandoverRequest,
    HandoverSessionResponse,
)
from app.schemas.match import MatchResponse
from app.schemas.report import ReportResponse

router = APIRouter(prefix="/admin", tags=["admin"])


class ClaimEvidencePreviewRequest(BaseModel):
    object_key: str = Field(min_length=1, max_length=512)


class ClaimEvidencePreviewResponse(BaseModel):
    url: str
    expires_at: datetime


def require_admin(actor: User) -> None:
    if actor.application_role not in {
        ApplicationRole.ORGANIZATION_ADMIN,
        ApplicationRole.ORGANIZATION_STAFF,
        ApplicationRole.CUSTODIAN,
        ApplicationRole.VENUE_ADMIN,
    }:
        raise AdminAccessRequiredError


@router.get("/claims", response_model=list[ClaimResponse])
async def list_claims(actor: User = Depends(get_current_user)) -> list[ClaimResponse]:
    require_admin(actor)
    repository = get_claim_repository()
    return [
        claim_response(claim)
        for venue_id in actor.authorised_venue_ids
        for claim in repository.list_for_venue(venue_id)
    ]


@router.get("/reports", response_model=list[ReportResponse])
async def list_organization_reports(
    actor: User = Depends(get_current_user),
) -> list[ReportResponse]:
    require_admin(actor)
    repository = get_report_repository()
    reports = [
        report
        for venue_id in actor.authorised_venue_ids
        for report in repository.list_by_venue(venue_id)
        if report.venue_id == venue_id
    ]
    reports.sort(key=lambda report: report.created_at, reverse=True)
    report_service = get_report_service()
    return [report_service.public_response(report) for report in reports]


@router.get("/matches", response_model=list[MatchResponse])
async def list_organization_matches(
    actor: User = Depends(get_current_user),
) -> list[MatchResponse]:
    require_admin(actor)
    reports = [
        report
        for venue_id in actor.authorised_venue_ids
        for report in get_report_repository().list_by_venue(venue_id)
    ]
    report_by_id = {report.report_id: report for report in reports}
    matches = {}
    repository = get_report_repository()
    report_service = get_report_service()
    for report in reports:
        for match in get_match_repository().list_for_report(report.report_id):
            if (
                match.match_status != MatchStatus.SUGGESTED
                or match.score < POSSIBLE_MATCH_THRESHOLD
                or match.match_id in matches
            ):
                continue
            counterpart_id = (
                match.found_report_id
                if match.lost_report_id == report.report_id
                else match.lost_report_id
            )
            counterpart = report_by_id.get(counterpart_id) or repository.get_by_id(counterpart_id)
            if (
                counterpart is None
                or counterpart.organization_id != report.organization_id
                or counterpart.venue_id not in actor.authorised_venue_ids
                or counterpart.status
                not in {
                    LostReportStatus.ACTIVE,
                    FoundReportStatus.REPORTED,
                    FoundReportStatus.IN_CUSTODY,
                }
            ):
                continue
            matches[match.match_id] = MatchResponse(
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
                counterpart_report=report_service.public_response(counterpart),
            )
    return sorted(matches.values(), key=lambda item: item.created_at, reverse=True)


@router.post("/claims/{claim_id}/review", response_model=ClaimResponse)
async def review_claim(
    claim_id: str,
    request: ClaimReviewRequest,
    actor: User = Depends(get_current_user),
) -> ClaimResponse:
    require_admin(actor)
    claim = get_handover_service().review_claim(
        claim_id,
        request.decision,
        request.reviewer_notes,
        actor,
    )
    return claim_response(claim)


@router.post(
    "/claims/{claim_id}/evidence/preview",
    response_model=ClaimEvidencePreviewResponse,
)
async def preview_claim_evidence(
    claim_id: str,
    request: ClaimEvidencePreviewRequest,
    actor: User = Depends(get_current_user),
) -> ClaimEvidencePreviewResponse:
    require_admin(actor)
    claim = get_claim_repository().get_claim(claim_id)
    if claim is None:
        raise ClaimNotFoundError
    if request.object_key not in claim.supporting_evidence_keys:
        raise ClaimNotFoundError
    report = get_report_repository().get_by_id(claim.found_report_id)
    if report is None or report.venue_id not in actor.authorised_venue_ids:
        raise AdminAccessRequiredError
    url, expires_at = get_s3_upload_repository().presign_report_image_download(
        claim.claimant_user_id,
        request.object_key,
    )
    return ClaimEvidencePreviewResponse(url=url, expires_at=expires_at)


@router.post("/found-reports/{report_id}/confirm-custody")
async def confirm_custody(
    report_id: str,
    actor: User = Depends(get_current_user),
) -> dict[str, str]:
    require_admin(actor)
    get_handover_service().confirm_custody(report_id, actor)
    return {"status": "IN_CUSTODY"}


@router.get("/audit/{entity_id}", response_model=list[AuditEventResponse])
async def list_audit(
    entity_id: str,
    actor: User = Depends(get_current_user),
) -> list[AuditEventResponse]:
    require_admin(actor)
    claim = get_claim_repository().get_claim(entity_id)
    report = None
    if claim is not None:
        report = get_report_repository().get_by_id(claim.found_report_id)
    else:
        session = get_claim_repository().get_handover_session(entity_id)
        if session is not None:
            report = get_report_repository().get_by_id(session.found_report_id)
        else:
            report = get_report_repository().get_by_id(entity_id)
    if report is None or report.venue_id not in actor.authorised_venue_ids:
        raise AdminAccessRequiredError
    events = get_audit_repository().list_for_entity(entity_id)
    return [
        AuditEventResponse(
            event_id=event.event_id,
            entity_id=event.entity_id,
            actor_id=event.actor_id,
            event_type=event.event_type,
            previous_status=event.previous_status,
            new_status=event.new_status,
            timestamp=event.timestamp,
        )
        for event in events
    ]


@router.post(
    "/found-reports/{report_id}/handover-sessions",
    response_model=HandoverSessionResponse,
)
async def create_handover(
    report_id: str,
    actor: User = Depends(get_current_user),
) -> HandoverSessionResponse:
    require_admin(actor)
    session, code = get_handover_service().create_handover_session(report_id, actor)
    # Plain code is returned once to the initiating authorised staff workflow.
    response = HandoverSessionResponse(
        session_id=session.session_id,
        found_report_id=session.found_report_id,
        claim_id=session.claim_id,
        venue_id=session.venue_id,
        expires_at=session.expires_at,
        completed=session.completed,
        one_time_code=code,
    )
    return response


@router.post("/handover-sessions/{session_id}/complete")
async def complete_handover(
    session_id: str,
    request: CompleteHandoverRequest,
    actor: User = Depends(get_current_user),
) -> HandoverSessionResponse:
    require_admin(actor)
    session = get_handover_service().complete_handover(
        session_id,
        request.code,
        actor,
    )
    return HandoverSessionResponse(
        session_id=session.session_id,
        found_report_id=session.found_report_id,
        claim_id=session.claim_id,
        venue_id=session.venue_id,
        expires_at=session.expires_at,
        completed=session.completed,
    )
