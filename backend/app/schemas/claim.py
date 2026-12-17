from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import ClaimStatus


class CreateClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: dict[
        Annotated[str, Field(min_length=1, max_length=64)],
        Annotated[str, Field(max_length=1000)],
    ] = Field(default_factory=dict, max_length=30)
    supporting_evidence_keys: list[Annotated[str, Field(min_length=1, max_length=512)]] = Field(
        default_factory=list,
        max_length=5,
    )


class ClaimResponse(BaseModel):
    claim_id: str
    found_report_id: str
    claimant_user_id: str
    claim_status: ClaimStatus
    responses_to_private_questions: dict[str, str]
    supporting_evidence_keys: list[str]
    reviewed_by: str | None = None
    reviewer_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class ClaimReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ClaimStatus
    reviewer_notes: str = Field(default="", max_length=2000)


class HandoverSessionResponse(BaseModel):
    session_id: str
    found_report_id: str
    claim_id: str
    venue_id: str
    expires_at: datetime
    completed: bool
    one_time_code: str | None = None


class CompleteHandoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class AuditEventResponse(BaseModel):
    event_id: str
    entity_id: str
    actor_id: str
    event_type: str
    previous_status: str | None
    new_status: str | None
    timestamp: datetime
