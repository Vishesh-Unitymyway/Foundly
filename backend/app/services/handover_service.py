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
from app.domain.enums import (
    ApplicationRole,
    ClaimStatus,
    FoundReportStatus,
    LostReportStatus,
    MatchStatus,
)
from app.domain.rules.claim_state import transition_claim_status
from app.repositories.interfaces.audit_repository import AuditRepository
from app.repositories.interfaces.claim_repository import ClaimRepository
from app.repositories.interfaces.match_repository import MatchRepository
from app.repositories.interfaces.report_repository import ReportRepository
from app.services.match_notification_service import MatchNotificationService


class HandoverService:
    def __init__(
        self,
        claim_repository: ClaimRepository,
        report_repository: ReportRepository,
        audit_repository: AuditRepository,
        match_repository: MatchRepository | None = None,
        notification_service: MatchNotificationService | None = None,
    ) -> None:
        self._claims = claim_repository
        self._reports = report_repository
        self._audit = audit_repository
        self._matches = match_repository
        self._notifications = notification_service

    def submit_claim(
        self,
        found_report_id: str,
        answers: dict[str, str],
        evidence_keys: list[str],
        actor: User,
        lost_report_id: str | None = None,
    ) -> Claim:
        report = self._reports.get_by_id(found_report_id)
        if report is None:
            raise ClaimNotFoundError
        if report.status not in {
            FoundReportStatus.REPORTED,
            FoundReportStatus.IN_CUSTODY,
        }:
            raise ClaimConflictError
        if report.created_by == actor.user_id:
            raise ClaimConflictError
        lost_report = self._reports.get_by_id(lost_report_id) if lost_report_id else None
        selected_match = None
        if self._matches is not None and lost_report is not None:
            selected_match = next(
                (
                    match
                    for match in self._matches.list_for_report(lost_report_id)
                    if match.found_report_id == found_report_id
                    and match.match_status == MatchStatus.SUGGESTED
                ),
                None,
            )
        if (
            lost_report is None
            or lost_report.report_type.value != "LOST"
            or lost_report.created_by != actor.user_id
            or lost_report.organization_id is None
            or lost_report.organization_id != report.organization_id
            or selected_match is None
        ):
            raise ClaimConflictError

        claim = Claim(
            found_report_id=found_report_id,
            claimant_user_id=actor.user_id,
            responses_to_private_questions=answers,
            venue_id=report.venue_id,
            lost_report_id=lost_report_id,
            supporting_evidence_keys=tuple(evidence_keys),
        )
        duplicate = any(
            existing.lost_report_id == lost_report_id
            and existing.claimant_user_id == actor.user_id
            and existing.claim_status
            in {
                ClaimStatus.SUBMITTED,
                ClaimStatus.UNDER_REVIEW,
                ClaimStatus.NEEDS_INFORMATION,
                ClaimStatus.DISPUTED,
            }
            for existing in self._claims.list_for_found_report(found_report_id)
        )
        if duplicate:
            raise ClaimConflictError
        if selected_match is None:
            created = self._claims.create_claim(claim)
        else:
            match_status_committed = self._claims.create_claim_with_match(claim, selected_match)
            created = claim
            if not match_status_committed and self._matches is not None:
                self._matches.update_status_for_report(
                    lost_report_id,
                    selected_match.match_id,
                    MatchStatus.CLAIMED,
                )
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
        if self._notifications is not None:
            self._notifications.notify_user(
                report.created_by,
                claim.claim_id,
                "CLAIM_SUBMITTED",
                "A Foundly item has an ownership claim",
                "A person submitted a claim for an item held by your organization.",
                "/admin",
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
        eligible_competing_claims = (
            [
                other
                for other in self._claims.list_for_found_report(claim.found_report_id)
                if other.claim_id != claim_id
                and other.claim_status
                in {
                    ClaimStatus.SUBMITTED,
                    ClaimStatus.UNDER_REVIEW,
                    ClaimStatus.DISPUTED,
                    ClaimStatus.NEEDS_INFORMATION,
                }
            ]
            if new_status == ClaimStatus.APPROVED
            else []
        )

        report = self._reports.get_by_id(claim.found_report_id)
        if report is None:
            raise ClaimNotFoundError

        if claim.claimant_user_id == actor.user_id:
            raise AdminAccessRequiredError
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
            reviewed = self._claims.approve_claim_atomically(reviewed, previous_status)

        else:
            reviewed = self._claims.update_claim(reviewed, previous_status)
            if (
                new_status == ClaimStatus.REJECTED
                and claim.lost_report_id
                and self._matches is not None
            ):
                match = next(
                    (
                        item
                        for item in self._matches.list_for_report(claim.lost_report_id)
                        if item.found_report_id == claim.found_report_id
                    ),
                    None,
                )
                if match is not None and match.match_status == MatchStatus.CLAIMED:
                    self._matches.update_status_for_report(
                        claim.lost_report_id,
                        match.match_id,
                        MatchStatus.SUGGESTED,
                    )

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
        for competing in eligible_competing_claims:
            self._audit.append(
                AuditEvent(
                    entity_id=competing.claim_id,
                    actor_id=actor.user_id,
                    event_type="CLAIM_AUTO_REJECTED",
                    previous_status=competing.claim_status,
                    new_status=ClaimStatus.REJECTED,
                    metadata={"approved_claim_id": claim_id},
                )
            )
            if self._notifications is not None:
                self._notifications.notify_user(
                    competing.claimant_user_id,
                    competing.claim_id,
                    "CLAIM_REJECTED",
                    "Your Foundly claim was not selected",
                    "Another claim was approved for this item. Sign in to view the result.",
                    "/claims",
                )
        if self._notifications is not None:
            self._notifications.notify_user(
                claim.claimant_user_id,
                f"{claim_id}#{reviewed.updated_at.isoformat()}",
                f"CLAIM_{new_status.value}",
                "Your Foundly claim status changed",
                "Sign in to Foundly to review the latest status and any requested action.",
                "/claims",
            )
        return reviewed

    def resubmit_claim(
        self,
        claim_id: str,
        answers: dict[str, str],
        evidence_keys: list[str],
        actor: User,
    ) -> Claim:
        claim = self._claims.get_claim(claim_id)
        if claim is None:
            raise ClaimNotFoundError
        if claim.claimant_user_id != actor.user_id:
            raise AdminAccessRequiredError
        if claim.claim_status != ClaimStatus.NEEDS_INFORMATION:
            raise ClaimConflictError
        report = self._reports.get_by_id(claim.found_report_id)
        if report is None:
            raise ClaimNotFoundError
        updated = replace(
            claim,
            responses_to_private_questions=answers,
            supporting_evidence_keys=tuple(evidence_keys),
            claim_status=ClaimStatus.UNDER_REVIEW,
            reviewer_notes=None,
            updated_at=datetime.now(UTC),
        )
        updated = self._claims.update_claim(updated, ClaimStatus.NEEDS_INFORMATION)
        self._audit.append(
            AuditEvent(
                entity_id=claim_id,
                actor_id=actor.user_id,
                event_type="CLAIM_INFORMATION_RESUBMITTED",
                previous_status=ClaimStatus.NEEDS_INFORMATION,
                new_status=ClaimStatus.UNDER_REVIEW,
            )
        )
        if self._notifications is not None:
            self._notifications.notify_user(
                report.created_by,
                f"{claim_id}#{updated.updated_at.isoformat()}",
                "CLAIM_INFORMATION_RESUBMITTED",
                "Additional information was added to an ownership claim",
                "A claimant submitted more information for your organization to review.",
                "/admin",
            )
        return updated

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
            self._claims.increment_handover_attempts(session_id, datetime.now(UTC))
            raise HandoverInvalidError

        completed = self._claims.complete_handover_atomically(
            session,
            actor.user_id,
            datetime.now(UTC),
        )
        claim = self._claims.get_claim(session.claim_id)
        if claim and claim.lost_report_id and self._matches is not None:
            match = next(
                (
                    item
                    for item in self._matches.list_for_report(claim.lost_report_id)
                    if item.found_report_id == claim.found_report_id
                ),
                None,
            )
            if match is not None and match.match_status != MatchStatus.RESOLVED:
                self._matches.update_status_for_report(
                    claim.lost_report_id,
                    match.match_id,
                    MatchStatus.RESOLVED,
                )
        report_transitions = [
            (
                session.found_report_id,
                FoundReportStatus.RESERVED,
                FoundReportStatus.RETURNED,
            )
        ]
        if claim and claim.lost_report_id:
            report_transitions.append(
                (claim.lost_report_id, LostReportStatus.ACTIVE, LostReportStatus.RESOLVED)
            )
        for event_entity_id, previous_status, next_status in report_transitions:
            self._audit.append(
                AuditEvent(
                    entity_id=event_entity_id,
                    actor_id=actor.user_id,
                    event_type="REPORT_RETURN_COMPLETED",
                    previous_status=previous_status,
                    new_status=next_status,
                    metadata={"claim_id": session.claim_id},
                )
            )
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
        if self._notifications is not None and claim is not None:
            for user_id in {claim.claimant_user_id, report.created_by}:
                self._notifications.notify_user(
                    user_id,
                    session.session_id,
                    "ITEM_RETURNED",
                    "Foundly handover completed",
                    "The supervised item handover has been recorded.",
                    "/claims"
                    if user_id == claim.claimant_user_id
                    else f"/reports/{report.report_id}",
                )
        return completed

    @staticmethod
    def hash_code(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    @staticmethod
    def _require_admin(actor: User) -> None:
        if actor.application_role not in {
            ApplicationRole.ORGANIZATION_ADMIN,
            ApplicationRole.ORGANIZATION_STAFF,
            ApplicationRole.CUSTODIAN,
            ApplicationRole.VENUE_ADMIN,
        }:
            raise AdminAccessRequiredError
