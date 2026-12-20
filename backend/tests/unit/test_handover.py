from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.core.exceptions import (
    AdminAccessRequiredError,
    ClaimConflictError,
    CustodyNotConfirmedError,
    HandoverExpiredError,
    HandoverInvalidError,
)
from app.domain.entities.match import Match
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.entities.user import User
from app.domain.enums import (
    ApplicationRole,
    ClaimStatus,
    FoundReportStatus,
    LostReportStatus,
    ReportType,
)
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_claim_repository import InMemoryClaimRepository
from app.repositories.local.in_memory_match_repository import InMemoryMatchRepository
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
from app.schemas.claim import ClaimReviewRequest
from app.services.handover_service import HandoverService


def member(user_id: str) -> User:
    return User(
        user_id=user_id,
        email=f"{user_id}@example.com",
        display_name=user_id,
        application_role=ApplicationRole.MEMBER,
        authorised_venue_ids=frozenset({"campus-main"}),
    )


def admin() -> User:
    return User(
        user_id="admin-1",
        email="admin@example.com",
        display_name="Campus Admin",
        application_role=ApplicationRole.VENUE_ADMIN,
        authorised_venue_ids=frozenset({"campus-main"}),
    )


def found_report() -> Report:
    return Report(
        report_id="found-1",
        venue_id="campus-main",
        organization_id="org-a",
        report_type=ReportType.FOUND,
        public_description="A black backpack found near the canteen",
        item_name="Black backpack",
        normalised_attributes=NormalisedAttributes(
            category="backpack",
            canonical_description_en="A black backpack found near the canteen",
            approximate_colour="black",
            distinctive_features=("red keychain",),
        ),
        private_attributes={},
        created_by="finder-1",
        status=FoundReportStatus.REPORTED,
        created_at=datetime.now(UTC),
    )


def setup_service() -> tuple[HandoverService, InMemoryReportRepository]:
    reports = InMemoryReportRepository()
    reports.create(found_report())
    claims = InMemoryClaimRepository(reports)
    matches = InMemoryMatchRepository()
    audit = InMemoryAuditRepository()
    service = HandoverService(claims, reports, audit, matches)
    return service, reports


def submit_claim(service, user_id: str, answers: dict[str, str] | None = None):
    lost = Report(
        report_id=f"lost-{user_id}",
        venue_id="campus-main",
        organization_id="org-a",
        report_type=ReportType.LOST,
        public_description="A black backpack with a red keychain",
        item_name="Black backpack",
        normalised_attributes=NormalisedAttributes(
            category="backpack",
            canonical_description_en="A black backpack with a red keychain",
        ),
        private_attributes={},
        created_by=user_id,
        status=LostReportStatus.ACTIVE,
    )
    service._reports.create(lost)
    match = Match(
        lost_report_id=lost.report_id,
        found_report_id="found-1",
        score=0.8,
        score_breakdown={"category": 1.0},
        matching_reasons=("compatible category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic_hybrid_fallback",
    )
    service._matches.replace_for_report(lost.report_id, [match])
    return service.submit_claim(
        "found-1",
        answers or {"serial_number": "private answer"},
        [],
        member(user_id),
        lost.report_id,
    )


def test_member_cannot_confirm_custody() -> None:
    service, _reports = setup_service()
    with pytest.raises(AdminAccessRequiredError):
        service.confirm_custody("found-1", member("member-1"))


def test_platform_admin_cannot_operate_on_organization_claims() -> None:
    service, _reports = setup_service()
    platform_admin = User(
        user_id="platform-1",
        email="platform@example.com",
        display_name="Platform Admin",
        application_role=ApplicationRole.PLATFORM_ADMIN,
        authorised_venue_ids=frozenset({"campus-main"}),
    )

    with pytest.raises(AdminAccessRequiredError):
        service.confirm_custody("found-1", platform_admin)


def test_organization_admin_cannot_review_another_organizations_claim() -> None:
    service, _reports = setup_service()
    claim = submit_claim(service, "member-1")
    wrong_org_admin = User(
        user_id="admin-west",
        email="west@example.com",
        display_name="West Admin",
        application_role=ApplicationRole.ORGANIZATION_ADMIN,
        authorised_venue_ids=frozenset({"campus-west"}),
    )

    with pytest.raises(AdminAccessRequiredError):
        service.review_claim(
            claim.claim_id,
            ClaimStatus.UNDER_REVIEW,
            "Reviewing",
            wrong_org_admin,
        )


def test_custody_is_required_before_claim_approval() -> None:
    service, _reports = setup_service()
    claim = submit_claim(service, "member-1")
    claim = service.review_claim(
        claim.claim_id,
        ClaimStatus.UNDER_REVIEW,
        "Reviewing",
        admin(),
    )
    with pytest.raises(CustodyNotConfirmedError):
        service.review_claim(
            claim.claim_id,
            ClaimStatus.APPROVED,
            "Approved",
            admin(),
        )


def test_only_one_claim_can_be_approved_and_reserved() -> None:
    service, _reports = setup_service()
    service.confirm_custody("found-1", admin())
    first = submit_claim(service, "member-1", {"answer": "one"})
    second = submit_claim(service, "member-2", {"answer": "two"})

    first = service.review_claim(
        first.claim_id,
        ClaimStatus.UNDER_REVIEW,
        "Reviewing",
        admin(),
    )
    first = service.review_claim(
        first.claim_id,
        ClaimStatus.APPROVED,
        "Approved",
        admin(),
    )

    assert first.claim_status == ClaimStatus.APPROVED
    second_after_approval = service._claims.get_claim(second.claim_id)
    assert second_after_approval.claim_status == ClaimStatus.REJECTED
    assert {event.event_type for event in service._audit.list_for_entity(second.claim_id)} == {
        "CLAIM_SUBMITTED",
        "CLAIM_AUTO_REJECTED",
    }
    with pytest.raises(ClaimConflictError):
        submit_claim(service, "member-3", {"answer": "three"})


def test_a_claimed_match_cannot_be_submitted_again() -> None:
    service, _reports = setup_service()
    claim = submit_claim(service, "member-1")

    with pytest.raises(ClaimConflictError):
        service.submit_claim(
            "found-1",
            {"serial_number": "private answer"},
            [],
            member("member-1"),
            claim.lost_report_id,
        )


def test_rejection_and_information_requests_require_reviewer_explanation() -> None:
    for decision in (ClaimStatus.REJECTED, ClaimStatus.NEEDS_INFORMATION):
        with pytest.raises(ValueError):
            ClaimReviewRequest(decision=decision)

    assert (
        ClaimReviewRequest(
            decision=ClaimStatus.NEEDS_INFORMATION,
            reviewer_notes="Please describe the item label.",
        ).reviewer_notes
        == "Please describe the item label."
    )


def test_handover_hash_reuse_and_expiry_are_enforced() -> None:
    service, _reports = setup_service()
    service.confirm_custody("found-1", admin())
    claim = submit_claim(service, "member-1", {"answer": "one"})
    claim = service.review_claim(
        claim.claim_id,
        ClaimStatus.UNDER_REVIEW,
        "Reviewing",
        admin(),
    )
    claim = service.review_claim(
        claim.claim_id,
        ClaimStatus.APPROVED,
        "Approved",
        admin(),
    )
    assert claim.claim_status == ClaimStatus.APPROVED

    session, code = service.create_handover_session("found-1", admin(), ttl_minutes=30)
    assert session.code_hash != code

    with pytest.raises(HandoverInvalidError):
        service.complete_handover(session.session_id, "000000", admin())
    completed = service.complete_handover(session.session_id, code, admin())
    assert completed.completed is True
    assert service._reports.get_by_id("found-1").status == FoundReportStatus.RETURNED
    assert service._reports.get_by_id("lost-member-1").status == LostReportStatus.RESOLVED

    with pytest.raises(HandoverInvalidError):
        service.complete_handover(session.session_id, code, admin())


def test_expired_handover_is_rejected() -> None:
    service, reports = setup_service()
    service.confirm_custody("found-1", admin())
    claim = submit_claim(service, "member-1", {"answer": "one"})
    claim = service.review_claim(
        claim.claim_id,
        ClaimStatus.UNDER_REVIEW,
        "Reviewing",
        admin(),
    )
    claim = service.review_claim(
        claim.claim_id,
        ClaimStatus.APPROVED,
        "Approved",
        admin(),
    )
    session, code = service.create_handover_session("found-1", admin())
    expired = replace(session, expires_at=datetime.now(UTC) - timedelta(seconds=1))
    service._claims.update_handover_session(expired)

    with pytest.raises(HandoverExpiredError):
        service.complete_handover(session.session_id, code, admin())
