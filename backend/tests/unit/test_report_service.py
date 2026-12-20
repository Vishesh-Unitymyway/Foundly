import pytest

from app.core.exceptions import OrganizationNotFoundError
from app.domain.entities.organization import Organization
from app.domain.entities.user import User
from app.domain.entities.venue import Venue
from app.domain.enums import ApplicationRole, LostReportStatus, OrganizationStatus, ReportType
from app.repositories.local.in_memory_organization_repository import InMemoryOrganizationRepository
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
from app.repositories.local.in_memory_venue_repository import InMemoryVenueRepository
from app.schemas.report import CreateReportRequest
from app.services.report_service import ReportService


def member(actor_venues: frozenset[str] = frozenset({"campus-main"})) -> User:
    return User(
        user_id="member-1",
        email="member@example.com",
        display_name="Test Member",
        application_role=ApplicationRole.MEMBER,
        authorised_venue_ids=actor_venues,
    )


def build_service(repository=None, venues=None, organization_id="demo-org"):
    report_repository = repository or InMemoryReportRepository()
    venue_repository = venues or InMemoryVenueRepository()
    if organization_id == "demo-org":
        organization = Organization(
            organization_id=organization_id,
            name="Demo University",
            organization_type="UNIVERSITY",
            official_email="demo@example.com",
            representative_user_id="representative",
            representative_name="Demo Representative",
            designation="Coordinator",
            contact_phone="+1-202-555-0101",
            address="100 Demo Avenue",
            city="Example City",
            state="Test State",
            website=None,
            description="Fictional test organization",
            status=OrganizationStatus.VERIFIED,
        )
        venue_repository.save(
            Venue(
                venue_id="campus-main",
                name="Main Campus",
                organization_type="UNIVERSITY",
                organization_id=organization_id,
            )
        )
    organization_repository = InMemoryOrganizationRepository({organization_id: organization})
    return ReportService(
        report_repository,
        venue_repository=venue_repository,
        organization_repository=organization_repository,
    )


def test_create_lost_report_normalises_public_fields() -> None:
    service = build_service()
    report = service.create_report(
        CreateReportRequest(
            organization_id="demo-org",
            venue_id="campus-main",
            report_type=ReportType.LOST,
            item_name="Black backpack",
            public_description="  A black backpack with a red keychain  ",
            category=" BACKPACK ",
            approximate_colour=" Black ",
            distinctive_features=[" red keychain ", ""],
        ),
        member(),
    )

    assert report.status == LostReportStatus.ACTIVE
    assert report.normalised_attributes.category == "backpack"
    assert report.normalised_attributes.approximate_colour == "black"
    assert report.normalised_attributes.distinctive_features == ("red keychain",)
    assert report.created_by == "member-1"


def test_member_can_report_at_an_active_organization_without_membership() -> None:
    actor = member(frozenset())
    repository = InMemoryVenueRepository()
    repository.save(
        Venue(
            venue_id="campus-west",
            name="West Campus",
            organization_type="UNIVERSITY",
            organization_id="demo-org",
        )
    )
    service = build_service(venues=repository)

    report = service.create_report(
        CreateReportRequest(
            organization_id="demo-org",
            venue_id="campus-west",
            report_type=ReportType.LOST,
            item_name="Green laptop bag",
            public_description="A dark green laptop bag near the library",
            category="laptop bag",
        ),
        actor,
    )

    assert report.venue_id == "campus-west"


def test_report_rejects_unknown_organization() -> None:
    service = build_service()
    with pytest.raises(OrganizationNotFoundError):
        service.create_report(
            CreateReportRequest(
                organization_id="unknown-org",
                venue_id="unknown-campus",
                report_type=ReportType.LOST,
                item_name="Green laptop bag",
                public_description="A dark green laptop bag near the library",
                category="laptop bag",
            ),
            member(frozenset()),
        )


def test_public_response_never_exposes_private_attributes() -> None:
    service = build_service()
    report = service.create_report(
        CreateReportRequest(
            organization_id="demo-org",
            venue_id="campus-main",
            report_type=ReportType.LOST,
            item_name="Silver laptop bag",
            public_description="A silver laptop bag near the auditorium",
            category="laptop bag",
            private_attributes={"serial_number": "PRIVATE-SERIAL"},
        ),
        member(),
    )

    response = service.public_response(report)
    assert "serial_number" not in response.model_dump()
    assert "private_attributes" not in response.model_dump()


def test_idempotent_retry_returns_original_report_for_the_same_user() -> None:
    service = build_service()
    original = service.create_report(
        CreateReportRequest(
            organization_id="demo-org",
            venue_id="campus-main",
            report_type=ReportType.LOST,
            item_name="Black backpack",
            public_description="A black backpack with a red keychain",
            category="backpack",
        ),
        member(),
        idempotency_key="same-submit",
    )
    retry = service.create_report(
        CreateReportRequest(
            organization_id="demo-org",
            venue_id="campus-main",
            report_type=ReportType.LOST,
            item_name="Black backpack",
            public_description="A different description on a network retry",
            category="laptop",
        ),
        member(),
        idempotency_key="same-submit",
    )

    assert retry.report_id == original.report_id
    assert retry.public_description == original.public_description


def test_idempotency_keys_are_scoped_to_the_authenticated_user() -> None:
    repository = InMemoryReportRepository()
    service = build_service(repository=repository)
    first_user = member()
    second_user = User(
        user_id="member-2",
        email="member2@example.com",
        display_name="Test Member 2",
        authorised_venue_ids=frozenset({"campus-main"}),
    )
    request = CreateReportRequest(
        organization_id="demo-org",
        venue_id="campus-main",
        report_type=ReportType.LOST,
        item_name="Black backpack",
        public_description="A black backpack with a red keychain",
        category="backpack",
    )

    first = service.create_report(request, first_user, idempotency_key="same-key")
    second = service.create_report(request, second_user, idempotency_key="same-key")

    assert first.report_id != second.report_id
