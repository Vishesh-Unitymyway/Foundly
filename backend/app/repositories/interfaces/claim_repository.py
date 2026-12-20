from datetime import datetime
from typing import Protocol

from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.entities.match import Match
from app.domain.enums import ClaimStatus


class ClaimRepository(Protocol):
    def create_claim(self, claim: Claim) -> Claim: ...

    def create_claim_with_match(self, claim: Claim, match: Match) -> bool: ...

    def get_claim(self, claim_id: str) -> Claim | None: ...

    def list_for_found_report(self, found_report_id: str) -> list[Claim]: ...

    def list_by_claimant(self, claimant_user_id: str) -> list[Claim]: ...

    def list_for_venue(self, venue_id: str) -> list[Claim]: ...

    def approve_claim_atomically(
        self,
        claim: Claim,
        expected_status: ClaimStatus,
    ) -> Claim: ...

    def update_claim(self, claim: Claim, expected_status: ClaimStatus) -> Claim: ...

    def add_handover_session(self, session: HandoverSession) -> HandoverSession: ...

    def get_handover_session(self, session_id: str) -> HandoverSession | None: ...

    def list_handover_sessions_for_report(
        self,
        found_report_id: str,
    ) -> list[HandoverSession]: ...

    def update_handover_session(self, session: HandoverSession) -> HandoverSession: ...

    def increment_handover_attempts(
        self,
        session_id: str,
        now: datetime,
    ) -> HandoverSession: ...

    def complete_handover_atomically(
        self,
        session: HandoverSession,
        completed_by: str,
        now: datetime,
    ) -> HandoverSession: ...
