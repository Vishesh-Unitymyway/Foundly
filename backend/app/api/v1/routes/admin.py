from fastapi import APIRouter, Depends

from app.api.v1.container import (
    get_audit_repository,
    get_claim_repository,
    get_handover_service,
    get_report_repository,
)
from app.api.v1.dependencies import get_current_user
from app.api.v1.routes.claims import claim_response
from app.core.exceptions import AdminAccessRequiredError
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole
from app.schemas.claim import (
    AuditEventResponse,
    ClaimResponse,
    ClaimReviewRequest,
    CompleteHandoverRequest,
    HandoverSessionResponse,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(actor: User) -> None:
    if actor.application_role != ApplicationRole.VENUE_ADMIN:
        raise AdminAccessRequiredError


@router.get("/claims", response_model=list[ClaimResponse])
async def list_claims(actor: User = Depends(get_current_user)) -> list[ClaimResponse]:
    require_admin(actor)
    repository = get_claim_repository()
    report_repository = get_report_repository()
    return [
        claim_response(claim)
        for claim in repository.list_all()
        if (
            (report := report_repository.get_by_id(claim.found_report_id))
            and report.venue_id in actor.authorised_venue_ids
        )
    ]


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
