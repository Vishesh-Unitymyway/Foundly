from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock

from app.core.exceptions import (
    ClaimConflictError,
    ClaimNotFoundError,
    CustodyNotConfirmedError,
    HandoverExpiredError,
    HandoverInvalidError,
    HandoverLimitError,
)
from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.entities.match import Match
from app.domain.enums import ClaimStatus, FoundReportStatus, LostReportStatus
from app.repositories.interfaces.report_repository import ReportRepository

ELIGIBLE_CLAIM_STATUSES = {
    ClaimStatus.SUBMITTED,
    ClaimStatus.UNDER_REVIEW,
    ClaimStatus.DISPUTED,
    ClaimStatus.NEEDS_INFORMATION,
}


class InMemoryClaimRepository:
    def __init__(self, report_repository: ReportRepository | None = None) -> None:
        self._claims: dict[str, Claim] = {}
        self._claims_by_found_report: dict[str, set[str]] = {}
        self._reserved_found_reports: set[str] = set()
        self._handover_sessions: dict[str, HandoverSession] = {}
        self._reports = report_repository
        self._lock = RLock()

    def create_claim(self, claim: Claim) -> Claim:
        with self._lock:
            if claim.found_report_id in self._reserved_found_reports:
                raise ClaimConflictError
            if self._reports is not None:
                report = self._reports.get_by_id(claim.found_report_id)
                if report is None or report.status not in {
                    FoundReportStatus.REPORTED,
                    FoundReportStatus.IN_CUSTODY,
                }:
                    raise ClaimConflictError
            self._claims[claim.claim_id] = deepcopy(claim)
            self._claims_by_found_report.setdefault(claim.found_report_id, set()).add(
                claim.claim_id
            )
            return deepcopy(claim)

    def create_claim_with_match(self, claim: Claim, match: Match) -> bool:
        self.create_claim(claim)
        return False

    def get_claim(self, claim_id: str) -> Claim | None:
        claim = self._claims.get(claim_id)
        return deepcopy(claim) if claim else None

    def list_for_found_report(self, found_report_id: str) -> list[Claim]:
        return [
            deepcopy(self._claims[claim_id])
            for claim_id in self._claims_by_found_report.get(found_report_id, set())
        ]

    def list_by_claimant(self, claimant_user_id: str) -> list[Claim]:
        return [
            deepcopy(claim)
            for claim in self._claims.values()
            if claim.claimant_user_id == claimant_user_id
        ]

    def list_for_venue(self, venue_id: str) -> list[Claim]:
        return [deepcopy(claim) for claim in self._claims.values() if claim.venue_id == venue_id]

    def list_all(self) -> list[Claim]:
        return [deepcopy(claim) for claim in self._claims.values()]

    def approve_claim_atomically(
        self,
        claim: Claim,
        expected_status: ClaimStatus,
    ) -> Claim:
        with self._lock:
            current = self._claims.get(claim.claim_id)
            if current is None:
                raise ClaimNotFoundError
            if current.claim_status != expected_status:
                raise ClaimConflictError
            if self._reports is None:
                raise RuntimeError("Report repository is required for claim approval")
            report = self._reports.get_by_id(claim.found_report_id)
            if report is None:
                raise ClaimNotFoundError
            if report.status != FoundReportStatus.IN_CUSTODY:
                raise CustodyNotConfirmedError

            other_claims = [
                self._claims[claim_id]
                for claim_id in self._claims_by_found_report.get(claim.found_report_id, set())
                if claim_id != claim.claim_id
                and self._claims[claim_id].claim_status in ELIGIBLE_CLAIM_STATUSES
            ]
            reserved_report = replace(
                report,
                status=FoundReportStatus.RESERVED,
                updated_at=claim.updated_at,
            )
            self._reports.update(reserved_report)

            approved = replace(claim, venue_id=report.venue_id)
            self._claims[claim.claim_id] = deepcopy(approved)
            for other in other_claims:
                rejected = replace(
                    other,
                    claim_status=ClaimStatus.REJECTED,
                    reviewed_by=claim.reviewed_by,
                    reviewer_notes="Rejected because another claimant was approved.",
                    updated_at=claim.updated_at,
                )
                self._claims[other.claim_id] = deepcopy(rejected)

            self._reserved_found_reports.add(claim.found_report_id)
            return deepcopy(approved)

    def update_claim(self, claim: Claim, expected_status: ClaimStatus) -> Claim:
        with self._lock:
            if claim.claim_status == ClaimStatus.APPROVED:
                raise ClaimConflictError
            current = self._claims.get(claim.claim_id)
            if current is None:
                raise ClaimNotFoundError
            if current.claim_status != expected_status:
                raise ClaimConflictError
            self._claims[claim.claim_id] = deepcopy(claim)
            return deepcopy(claim)

    def add_handover_session(self, session: HandoverSession) -> HandoverSession:
        with self._lock:
            now = datetime.now(UTC)
            for existing in self._handover_sessions.values():
                if (
                    existing.found_report_id == session.found_report_id
                    and not existing.completed
                    and existing.expires_at > now
                ):
                    raise ClaimConflictError
            if self._reports is None:
                raise RuntimeError("Report repository is required for handover")
            report = self._reports.get_by_id(session.found_report_id)
            claim = self._claims.get(session.claim_id)
            if (
                report is None
                or report.status != FoundReportStatus.RESERVED
                or claim is None
                or claim.claim_status != ClaimStatus.APPROVED
            ):
                raise ClaimConflictError
            self._handover_sessions[session.session_id] = deepcopy(session)
            return deepcopy(session)

    def get_handover_session(self, session_id: str) -> HandoverSession | None:
        session = self._handover_sessions.get(session_id)
        return deepcopy(session) if session else None

    def list_handover_sessions_for_report(
        self,
        found_report_id: str,
    ) -> list[HandoverSession]:
        return [
            deepcopy(session)
            for session in self._handover_sessions.values()
            if session.found_report_id == found_report_id
        ]

    def update_handover_session(self, session: HandoverSession) -> HandoverSession:
        with self._lock:
            current = self._handover_sessions.get(session.session_id)
            if (
                current is None
                or current.completed
                or session.completed
                or session.attempt_count != current.attempt_count
                or session.expires_at > current.expires_at
            ):
                raise HandoverInvalidError
            updated = replace(current, expires_at=session.expires_at)
            self._handover_sessions[session.session_id] = deepcopy(updated)
            return deepcopy(updated)

    def increment_handover_attempts(
        self,
        session_id: str,
        now: datetime,
    ) -> HandoverSession:
        with self._lock:
            session = self._handover_sessions.get(session_id)
            if session is None or session.completed:
                raise HandoverInvalidError
            if session.expires_at <= now:
                raise HandoverExpiredError
            if session.attempt_count >= 5:
                raise HandoverLimitError
            updated = replace(session, attempt_count=session.attempt_count + 1)
            self._handover_sessions[session_id] = deepcopy(updated)
            return deepcopy(updated)

    def complete_handover_atomically(
        self,
        session: HandoverSession,
        completed_by: str,
        now: datetime,
    ) -> HandoverSession:
        with self._lock:
            current = self._handover_sessions.get(session.session_id)
            if (
                current is None
                or current.completed
                or current.attempt_count != session.attempt_count
            ):
                raise HandoverInvalidError
            if current.expires_at <= now:
                raise HandoverExpiredError
            if current.attempt_count >= 5:
                raise HandoverLimitError
            if self._reports is None:
                raise RuntimeError("Report repository is required for handover")
            report = self._reports.get_by_id(current.found_report_id)
            if report is None:
                raise ClaimNotFoundError
            if report.status != FoundReportStatus.RESERVED:
                raise ClaimConflictError
            claim = self._claims.get(current.claim_id)
            lost_report = (
                self._reports.get_by_id(claim.lost_report_id)
                if claim and claim.lost_report_id
                else None
            )
            if (
                claim
                and claim.lost_report_id
                and (
                    lost_report is None
                    or lost_report.organization_id != report.organization_id
                    or lost_report.status != LostReportStatus.ACTIVE
                )
            ):
                raise ClaimConflictError

            completed = replace(
                current,
                completed=True,
                completed_at=now,
                completed_by=completed_by,
            )
            returned_report = replace(
                report,
                status=FoundReportStatus.RETURNED,
                updated_at=now,
            )
            self._reports.update(returned_report)
            if lost_report is not None:
                self._reports.update(
                    replace(lost_report, status=LostReportStatus.RESOLVED, updated_at=now)
                )
            self._handover_sessions[current.session_id] = deepcopy(completed)
            return deepcopy(completed)
