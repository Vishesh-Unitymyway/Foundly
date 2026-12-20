from fastapi import APIRouter, Depends

from app.api.v1.container import (
    get_claim_repository,
    get_handover_service,
    get_s3_upload_repository,
    get_upload_service,
)
from app.api.v1.dependencies import get_current_user
from app.core.config import get_settings
from app.core.exceptions import ClaimNotFoundError, ReportAccessDeniedError
from app.domain.entities.user import User
from app.schemas.claim import ClaimResponse, CreateClaimRequest, UpdateClaimRequest

router = APIRouter(tags=["claims"])


def claim_response(claim) -> ClaimResponse:
    return ClaimResponse(
        claim_id=claim.claim_id,
        found_report_id=claim.found_report_id,
        lost_report_id=claim.lost_report_id,
        claimant_user_id=claim.claimant_user_id,
        claim_status=claim.claim_status,
        responses_to_private_questions=claim.responses_to_private_questions,
        supporting_evidence_keys=list(claim.supporting_evidence_keys),
        reviewed_by=claim.reviewed_by,
        reviewer_notes=claim.reviewer_notes,
        created_at=claim.created_at,
        updated_at=claim.updated_at,
    )


@router.post("/found-reports/{report_id}/claims", response_model=ClaimResponse)
async def submit_claim(
    report_id: str,
    request: CreateClaimRequest,
    actor: User = Depends(get_current_user),
) -> ClaimResponse:
    settings = get_settings()
    if settings.environment == "local":
        get_upload_service().require_completed_uploads(
            request.supporting_evidence_keys,
            actor,
        )
    else:
        for object_key in request.supporting_evidence_keys:
            get_s3_upload_repository().validate_completed_upload(
                object_key,
                actor.user_id,
            )
    claim = get_handover_service().submit_claim(
        report_id,
        request.answers,
        request.supporting_evidence_keys,
        actor,
        request.lost_report_id,
    )
    return claim_response(claim)


@router.get("/claims/mine", response_model=list[ClaimResponse])
async def list_my_claims(
    actor: User = Depends(get_current_user),
) -> list[ClaimResponse]:
    repository = get_claim_repository()
    claims = [claim for claim in repository.list_by_claimant(actor.user_id)]
    return [claim_response(claim) for claim in claims]


@router.get("/claims/{claim_id}", response_model=ClaimResponse)
async def get_claim(
    claim_id: str,
    actor: User = Depends(get_current_user),
) -> ClaimResponse:
    claim = get_claim_repository().get_claim(claim_id)
    if claim is None:
        raise ClaimNotFoundError
    if claim.claimant_user_id != actor.user_id:
        raise ReportAccessDeniedError
    return claim_response(claim)


@router.put("/claims/{claim_id}", response_model=ClaimResponse)
async def resubmit_claim(
    claim_id: str,
    request: UpdateClaimRequest,
    actor: User = Depends(get_current_user),
) -> ClaimResponse:
    settings = get_settings()
    if settings.environment == "local":
        get_upload_service().require_completed_uploads(
            request.supporting_evidence_keys,
            actor,
        )
    else:
        for object_key in request.supporting_evidence_keys:
            get_s3_upload_repository().validate_completed_upload(
                object_key,
                actor.user_id,
            )
    claim = get_handover_service().resubmit_claim(
        claim_id,
        request.answers,
        request.supporting_evidence_keys,
        actor,
    )
    return claim_response(claim)
