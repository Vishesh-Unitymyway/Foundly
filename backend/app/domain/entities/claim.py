from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from app.domain.enums import ClaimStatus


@dataclass(frozen=True, slots=True)
class Claim:
    found_report_id: str
    claimant_user_id: str
    responses_to_private_questions: dict[str, str]
    venue_id: str | None = None
    lost_report_id: str | None = None
    claim_id: str = field(default_factory=lambda: str(uuid4()))
    supporting_evidence_keys: tuple[str, ...] = ()
    claim_status: ClaimStatus = ClaimStatus.SUBMITTED
    reviewed_by: str | None = None
    reviewer_notes: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
