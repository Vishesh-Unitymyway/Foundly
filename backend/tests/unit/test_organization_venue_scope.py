import asyncio
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.api.v1.routes import admin as admin_routes
from app.api.v1.routes import venues as venue_routes
from app.domain.entities.match import Match
from app.domain.entities.organization import Organization
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.entities.user import User
from app.domain.enums import (
    ApplicationRole,
    FoundReportStatus,
    LostReportStatus,
    MatchStatus,
    OrganizationStatus,
    ReportType,
)
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_match_repository import InMemoryMatchRepository
from app.repositories.local.in_memory_organization_repository import (
    InMemoryOrganizationRepository,
)
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
from app.repositories.local.in_memory_venue_repository import InMemoryVenueRepository


def test_organization_admin_can_create_multiple_physical_venues_only_in_own_org(monkeypatch):
    timestamp = datetime.now(UTC)
    organization = Organization(
        organization_id="org-1",
        name="North Valley University",
        organization_type="University",
        official_email="rep@northvalley.edu",
        representative_user_id="admin-1",
        representative_name="Avery Representative",
        designation="Director",
        contact_phone="+1 555 010 1234",
        address="12 University Way",
        city="North Valley",
        state="California",
        website=None,
        description="A verified organization for venue scope tests.",
        status=OrganizationStatus.VERIFIED,
        created_at=timestamp,
        updated_at=timestamp,
    )
    venues = InMemoryVenueRepository()
    audit = InMemoryAuditRepository()
    monkeypatch.setattr(
        venue_routes,
        "get_organization_repository",
        lambda: InMemoryOrganizationRepository({"org-1": organization}),
    )
    monkeypatch.setattr(venue_routes, "get_venue_repository", lambda: venues)
    monkeypatch.setattr(venue_routes, "get_audit_repository", lambda: audit)
    actor = User(
        user_id="admin-1",
        email="rep@northvalley.edu",
        display_name="Avery Representative",
        application_role=ApplicationRole.ORGANIZATION_ADMIN,
        authorised_organization_ids=frozenset({"org-1"}),
    )

    first = asyncio.run(
        venue_routes.create_organization_venue(
            "org-1",
            venue_routes.VenueCreateRequest(name="Library"),
            actor,
        )
    )
    second = asyncio.run(
        venue_routes.create_organization_venue(
            "org-1",
            venue_routes.VenueCreateRequest(name="Sports Complex"),
            actor,
        )
    )

    organization_venues = venues.list_by_organization("org-1")
    assert {venue.venue_id for venue in organization_venues} == {
        first.venue_id,
        second.venue_id,
    }
    assert all(venue.organization_id == "org-1" for venue in organization_venues)
    assert len(audit.list_for_entity(first.venue_id)) == 1
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            venue_routes.create_organization_venue(
                "org-2",
                venue_routes.VenueCreateRequest(name="Unauthorized Venue"),
                actor,
            )
        )
    assert error.value.status_code == 403


def test_match_dashboard_does_not_expose_unscoped_counterpart_venue(monkeypatch):
    reports = InMemoryReportRepository()
    matches = InMemoryMatchRepository()
    attributes = NormalisedAttributes("bag", "backpack")
    lost = Report(
        report_id="lost-1",
        venue_id="venue-a",
        report_type=ReportType.LOST,
        public_description="A backpack",
        normalised_attributes=attributes,
        private_attributes={},
        created_by="member-1",
        status=LostReportStatus.ACTIVE,
        organization_id="org-1",
        item_name="Backpack",
    )
    found = Report(
        report_id="found-1",
        venue_id="venue-b",
        report_type=ReportType.FOUND,
        public_description="A backpack",
        normalised_attributes=attributes,
        private_attributes={},
        created_by="member-2",
        status=FoundReportStatus.REPORTED,
        organization_id="org-1",
        item_name="Backpack",
    )
    reports.create(lost)
    reports.create(found)
    match = Match(
        lost_report_id=lost.report_id,
        found_report_id=found.report_id,
        score=0.9,
        score_breakdown={"category": 1.0},
        matching_reasons=("matching category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic",
        match_status=MatchStatus.SUGGESTED,
    )
    matches.replace_for_report(lost.report_id, [match])
    monkeypatch.setattr(admin_routes, "get_report_repository", lambda: reports)
    monkeypatch.setattr(admin_routes, "get_match_repository", lambda: matches)
    monkeypatch.setattr(admin_routes, "get_report_service", lambda: None)

    actor = User(
        user_id="admin-1",
        email="admin@example.com",
        display_name="Organization Staff",
        application_role=ApplicationRole.ORGANIZATION_STAFF,
        authorised_venue_ids=frozenset({"venue-a"}),
    )
    response = asyncio.run(admin_routes.list_organization_matches(actor))

    assert response == []
