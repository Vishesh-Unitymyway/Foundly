from copy import deepcopy
from datetime import UTC, datetime

from app.core.exceptions import ClaimConflictError, ClaimNotFoundError
from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.enums import ClaimStatus


class InMemoryClaimRepository:
    def __init__(self) -> None:
        self._claims: dict[str, Claim] = {}
        self._claims_by_found_report: dict[str, set[str]] = {}
        self._reserved_found_reports: set[str] = set()
        self._handover_sessions: dict[str, HandoverSession] = {}

    def create_claim(self, claim: Claim) -> Claim:
        if claim.found_report_id in self._reserved_found_reports:
            raise ClaimConflictError
        self._claims[claim.claim_id] = deepcopy(claim)
        self._claims_by_found_report.setdefault(claim.found_report_id, set()).add(claim.claim_id)
        return deepcopy(claim)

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

    def list_all(self) -> list[Claim]:
        return [deepcopy(claim) for claim in self._claims.values()]

    def approve_claim_atomically(self, claim: Claim) -> Claim:
        if claim.found_report_id in self._reserved_found_reports:
            raise ClaimConflictError

        approved = Claim(
            found_report_id=claim.found_report_id,
            claimant_user_id=claim.claimant_user_id,
            responses_to_private_questions=deepcopy(claim.responses_to_private_questions),
            claim_id=claim.claim_id,
            supporting_evidence_keys=claim.supporting_evidence_keys,
            claim_status=ClaimStatus.APPROVED,
            reviewed_by=claim.reviewed_by,
            reviewer_notes=claim.reviewer_notes,
            created_at=claim.created_at,
            updated_at=claim.updated_at,
        )

        for claim_id in self._claims_by_found_report.get(claim.found_report_id, set()):
            existing = self._claims[claim_id]
            if claim_id != claim.claim_id and existing.claim_status not in {
                ClaimStatus.REJECTED,
                ClaimStatus.WITHDRAWN,
            }:
                existing = Claim(
                    found_report_id=existing.found_report_id,
                    claimant_user_id=existing.claimant_user_id,
                    responses_to_private_questions=deepcopy(
                        existing.responses_to_private_questions
                    ),
                    claim_id=existing.claim_id,
                    supporting_evidence_keys=existing.supporting_evidence_keys,
                    claim_status=ClaimStatus.REJECTED,
                    reviewed_by=approved.reviewed_by,
                    reviewer_notes="Rejected because another claimant was approved.",
                    created_at=existing.created_at,
                    updated_at=approved.updated_at,
                )
                self._claims[claim_id] = deepcopy(existing)

        self._reserved_found_reports.add(claim.found_report_id)
        self._claims[claim.claim_id] = deepcopy(approved)
        return deepcopy(approved)

    def update_claim(self, claim: Claim) -> Claim:
        if claim.claim_id not in self._claims:
            raise ClaimNotFoundError
        self._claims[claim.claim_id] = deepcopy(claim)
        return deepcopy(claim)

    def add_handover_session(self, session: HandoverSession) -> HandoverSession:
        for existing in self._handover_sessions.values():
            if (
                existing.found_report_id == session.found_report_id
                and not existing.completed
                and existing.expires_at > datetime.now(UTC)
            ):
                from app.core.exceptions import ClaimConflictError

                raise ClaimConflictError
        self._handover_sessions[session.session_id] = deepcopy(session)
        return deepcopy(session)

    def get_handover_session(self, session_id: str) -> HandoverSession | None:
        session = self._handover_sessions.get(session_id)
        return deepcopy(session) if session else None

    def update_handover_session(self, session: HandoverSession) -> HandoverSession:
        self._handover_sessions[session.session_id] = deepcopy(session)
        return deepcopy(session)
