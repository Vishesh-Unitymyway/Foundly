import hashlib
import hmac
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from app.core.exceptions import (
    AdminAccessRequiredError,
    ClaimConflictError,
    ClaimNotFoundError,
    CustodyNotConfirmedError,
    HandoverExpiredError,
    HandoverInvalidError,
    HandoverLimitError,
)
from app.domain.entities.audit import AuditEvent
from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole, ClaimStatus, FoundReportStatus
from app.domain.rules.claim_state import transition_claim_status
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_claim_repository import InMemoryClaimRepository
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository


class HandoverService:
    def __init__(
        self,
        claim_repository: InMemoryClaimRepository,
        report_repository: InMemoryReportRepository,
        audit_repository: InMemoryAuditRepository,
    ) -> None:
        self._claims = claim_repository
        self._reports = report_repository
        self._audit = audit_repository

    def submit_claim(
        self,
        found_report_id: str,
        answers: dict[str, str],
        evidence_keys: list[str],
        actor: User,
    ) -> Claim:
        report = self._reports.get_by_id(found_report_id)
        if report is None:
            raise ClaimNotFoundError
        if report.status not in {
            FoundReportStatus.REPORTED,
            FoundReportStatus.IN_CUSTODY,
        }:
            raise ClaimConflictError

        claim = Claim(
            found_report_id=found_report_id,
            claimant_user_id=actor.user_id,
            responses_to_private_questions=answers,
            supporting_evidence_keys=tuple(evidence_keys),
        )
        created = self._claims.create_claim(claim)
        self._audit.append(
            AuditEvent(
                entity_id=claim.claim_id,
                actor_id=actor.user_id,
                event_type="CLAIM_SUBMITTED",
                previous_status=None,
                new_status=ClaimStatus.SUBMITTED,
                metadata={"found_report_id": found_report_id},
            )
        )
        return created

    def review_claim(
        self,
        claim_id: str,
        decision: ClaimStatus,
        notes: str,
        actor: User,
    ) -> Claim:
        self._require_admin(actor)
        claim = self._claims.get_claim(claim_id)
        if claim is None:
            raise ClaimNotFoundError

        previous_status = claim.claim_status
        new_status = transition_claim_status(previous_status, decision)

        report = self._reports.get_by_id(claim.found_report_id)
        if report is None:
            raise ClaimNotFoundError
        if report.venue_id not in actor.authorised_venue_ids:
            raise AdminAccessRequiredError

        reviewed = replace(
            claim,
            claim_status=new_status,
            reviewed_by=actor.user_id,
            reviewer_notes=notes.strip(),
            updated_at=datetime.now(UTC),
        )

        if new_status == ClaimStatus.APPROVED:
            if report.status != FoundReportStatus.IN_CUSTODY:
                raise CustodyNotConfirmedError
            reviewed = self._claims.approve_claim_atomically(reviewed)
            reserved_report = replace(
                report,
                status=FoundReportStatus.RESERVED,
                updated_at=datetime.now(UTC),
            )
            self._reports.update(reserved_report)

        else:
            reviewed = self._claims.update_claim(reviewed)

        self._audit.append(
            AuditEvent(
                entity_id=claim_id,
                actor_id=actor.user_id,
                event_type="CLAIM_REVIEWED",
                previous_status=previous_status,
                new_status=new_status,
                metadata={"decision": new_status},
            )
        )
        return reviewed

    def confirm_custody(self, found_report_id: str, actor: User) -> None:
        self._require_admin(actor)
        report = self._reports.get_by_id(found_report_id)
        if report is None:
            raise ClaimNotFoundError
        if report.venue_id not in actor.authorised_venue_ids:
            raise AdminAccessRequiredError
        if report.status not in {
            FoundReportStatus.REPORTED,
            FoundReportStatus.IN_CUSTODY,
        }:
            raise ClaimConflictError

        previous_status = report.status
        updated = replace(
            report,
            status=FoundReportStatus.IN_CUSTODY,
            updated_at=datetime.now(UTC),
        )
        self._reports.update(updated)
        self._audit.append(
            AuditEvent(
                entity_id=found_report_id,
                actor_id=actor.user_id,
                event_type="CUSTODY_CONFIRMED",
                previous_status=previous_status,
                new_status=FoundReportStatus.IN_CUSTODY,
            )
        )

    def create_handover_session(
        self,
        found_report_id: str,
        actor: User,
        ttl_minutes: int = 30,
    ) -> tuple[HandoverSession, str]:
        self._require_admin(actor)
        report = self._reports.get_by_id(found_report_id)
        if report is None:
            raise ClaimNotFoundError
        if report.venue_id not in actor.authorised_venue_ids:
            raise AdminAccessRequiredError
        if report.status != FoundReportStatus.RESERVED:
            raise CustodyNotConfirmedError

        approved_claims = [
            claim
            for claim in self._claims.list_for_found_report(found_report_id)
            if claim.claim_status == ClaimStatus.APPROVED
        ]
        if len(approved_claims) != 1:
            raise ClaimConflictError

        code = f"{secrets.randbelow(1_000_000):06d}"
        code_hash = self.hash_code(code)
        session = HandoverSession(
            found_report_id=found_report_id,
            claim_id=approved_claims[0].claim_id,
            venue_id=report.venue_id,
            code_hash=code_hash,
            expires_at=datetime.now(UTC) + timedelta(minutes=ttl_minutes),
        )
        created = self._claims.add_handover_session(session)
        self._audit.append(
            AuditEvent(
                entity_id=session.session_id,
                actor_id=actor.user_id,
                event_type="HANDOVER_SESSION_CREATED",
                previous_status=None,
                new_status="ACTIVE",
                metadata={"found_report_id": found_report_id},
            )
        )
        return created, code

    def complete_handover(
        self,
        session_id: str,
        supplied_code: str,
        actor: User,
    ) -> HandoverSession:
        self._require_admin(actor)
        session = self._claims.get_handover_session(session_id)
        if session is None:
            raise HandoverInvalidError

        report = self._reports.get_by_id(session.found_report_id)
        if report is None or report.venue_id not in actor.authorised_venue_ids:
            raise AdminAccessRequiredError
        if session.completed:
            raise HandoverInvalidError
        if session.attempt_count >= 5:
            raise HandoverLimitError
        if datetime.now(UTC) >= session.expires_at:
            raise HandoverExpiredError

        supplied_hash = self.hash_code(supplied_code)
        if not hmac.compare_digest(supplied_hash, session.code_hash):
            updated = replace(session, attempt_count=session.attempt_count + 1)
            self._claims.update_handover_session(updated)
            raise HandoverInvalidError

        completed = replace(
            session,
            completed=True,
            completed_at=datetime.now(UTC),
            completed_by=actor.user_id,
        )
        self._claims.update_handover_session(completed)
        returned_report = replace(
            report,
            status=FoundReportStatus.RETURNED,
            updated_at=datetime.now(UTC),
        )
        self._reports.update(returned_report)
        self._audit.append(
            AuditEvent(
                entity_id=session.session_id,
                actor_id=actor.user_id,
                event_type="HANDOVER_COMPLETED",
                previous_status=FoundReportStatus.RESERVED,
                new_status=FoundReportStatus.RETURNED,
                metadata={"found_report_id": session.found_report_id},
            )
        )
        return completed

    @staticmethod
    def hash_code(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    @staticmethod
    def _require_admin(actor: User) -> None:
        if actor.application_role != ApplicationRole.VENUE_ADMIN:
            raise AdminAccessRequiredError
