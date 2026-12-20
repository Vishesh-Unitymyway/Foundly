from app.core.exceptions import InvalidStateTransitionError
from app.domain.enums import ClaimStatus

CLAIM_TRANSITIONS: dict[ClaimStatus, frozenset[ClaimStatus]] = {
    ClaimStatus.SUBMITTED: frozenset(
        {
            ClaimStatus.UNDER_REVIEW,
            ClaimStatus.REJECTED,
            ClaimStatus.WITHDRAWN,
            ClaimStatus.DISPUTED,
        }
    ),
    ClaimStatus.UNDER_REVIEW: frozenset(
        {
            ClaimStatus.APPROVED,
            ClaimStatus.REJECTED,
            ClaimStatus.DISPUTED,
            ClaimStatus.NEEDS_INFORMATION,
        }
    ),
    ClaimStatus.NEEDS_INFORMATION: frozenset({ClaimStatus.UNDER_REVIEW, ClaimStatus.WITHDRAWN}),
    ClaimStatus.APPROVED: frozenset(),
    ClaimStatus.REJECTED: frozenset(),
    ClaimStatus.WITHDRAWN: frozenset(),
    ClaimStatus.DISPUTED: frozenset(
        {ClaimStatus.UNDER_REVIEW, ClaimStatus.REJECTED, ClaimStatus.APPROVED}
    ),
}


def transition_claim_status(
    current_status: ClaimStatus,
    new_status: ClaimStatus,
) -> ClaimStatus:
    if new_status not in CLAIM_TRANSITIONS[current_status]:
        raise InvalidStateTransitionError(str(current_status), str(new_status))
    return new_status
