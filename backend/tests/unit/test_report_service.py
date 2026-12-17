import pytest

from app.core.exceptions import ReportAccessDeniedError
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole, LostReportStatus, ReportType
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository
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


def test_create_lost_report_normalises_public_fields() -> None:
    service = ReportService(InMemoryReportRepository())
    report = service.create_report(
        CreateReportRequest(
            venue_id="campus-main",
            report_type=ReportType.LOST,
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


def test_venue_outside_actor_scope_is_rejected() -> None:
    service = ReportService(InMemoryReportRepository())

    with pytest.raises(ReportAccessDeniedError):
        service.create_report(
            CreateReportRequest(
                venue_id="other-campus",
                report_type=ReportType.LOST,
                public_description="A dark green laptop bag near the library",
                category="laptop bag",
            ),
            member(),
        )


def test_public_response_never_exposes_private_attributes() -> None:
    service = ReportService(InMemoryReportRepository())
    report = service.create_report(
        CreateReportRequest(
            venue_id="campus-main",
            report_type=ReportType.LOST,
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
    service = ReportService(InMemoryReportRepository())
    original = service.create_report(
        CreateReportRequest(
            venue_id="campus-main",
            report_type=ReportType.LOST,
            public_description="A black backpack with a red keychain",
            category="backpack",
        ),
        member(),
        idempotency_key="same-submit",
    )
    retry = service.create_report(
        CreateReportRequest(
            venue_id="campus-main",
            report_type=ReportType.LOST,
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
    service = ReportService(repository)
    first_user = member()
    second_user = User(
        user_id="member-2",
        email="member2@example.com",
        display_name="Test Member 2",
        authorised_venue_ids=frozenset({"campus-main"}),
    )
    request = CreateReportRequest(
        venue_id="campus-main",
        report_type=ReportType.LOST,
        public_description="A black backpack with a red keychain",
        category="backpack",
    )

    first = service.create_report(request, first_user, idempotency_key="same-key")
    second = service.create_report(request, second_user, idempotency_key="same-key")

    assert first.report_id != second.report_id
