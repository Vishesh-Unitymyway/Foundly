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
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.entities.user import User
from app.domain.enums import (
    ApplicationRole,
    ClaimStatus,
    FoundReportStatus,
    ReportType,
)
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_claim_repository import InMemoryClaimRepository
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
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
        report_type=ReportType.FOUND,
        public_description="A black backpack found near the canteen",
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
    claims = InMemoryClaimRepository()
    audit = InMemoryAuditRepository()
    service = HandoverService(claims, reports, audit)
    return service, reports


def test_member_cannot_confirm_custody() -> None:
    service, _reports = setup_service()
    with pytest.raises(AdminAccessRequiredError):
        service.confirm_custody("found-1", member("member-1"))


def test_custody_is_required_before_claim_approval() -> None:
    service, _reports = setup_service()
    claim = service.submit_claim(
        "found-1",
        {"serial_number": "private answer"},
        [],
        member("member-1"),
    )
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
    first = service.submit_claim("found-1", {"answer": "one"}, [], member("member-1"))
    second = service.submit_claim("found-1", {"answer": "two"}, [], member("member-2"))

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
    with pytest.raises(ClaimConflictError):
        service.submit_claim(
            "found-1",
            {"answer": "three"},
            [],
            member("member-3"),
        )


def test_handover_hash_reuse_and_expiry_are_enforced() -> None:
    service, _reports = setup_service()
    service.confirm_custody("found-1", admin())
    claim = service.submit_claim("found-1", {"answer": "one"}, [], member("member-1"))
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

    with pytest.raises(HandoverInvalidError):
        service.complete_handover(session.session_id, code, admin())


def test_expired_handover_is_rejected() -> None:
    service, reports = setup_service()
    service.confirm_custody("found-1", admin())
    claim = service.submit_claim("found-1", {"answer": "one"}, [], member("member-1"))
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
