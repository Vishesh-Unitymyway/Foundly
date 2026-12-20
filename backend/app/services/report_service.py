from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from app.ai.report_understanding_service import ReportUnderstandingService
from app.core.exceptions import (
    OrganizationNotFoundError,
    ReportAccessDeniedError,
    ReportNotFoundError,
    VenueNotFoundError,
)
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.entities.user import User
from app.domain.enums import FoundReportStatus, LostReportStatus, OrganizationStatus, ReportType
from app.domain.rules.report_state import transition_report_status
from app.repositories.interfaces.organization_repository import OrganizationRepository
from app.repositories.interfaces.report_repository import ReportRepository
from app.repositories.interfaces.venue_repository import VenueRepository
from app.repositories.local.in_memory_venue_repository import InMemoryVenueRepository
from app.schemas.report import CreateReportRequest, ReportResponse


class ReportService:
    def __init__(
        self,
        repository: ReportRepository,
        understanding_service: ReportUnderstandingService | None = None,
        venue_repository: VenueRepository | None = None,
        organization_repository: OrganizationRepository | None = None,
    ) -> None:
        self._repository = repository
        self._understanding_service = understanding_service or ReportUnderstandingService()
        self._venues = venue_repository or InMemoryVenueRepository()
        self._organizations = organization_repository

    def create_report(
        self,
        request: CreateReportRequest,
        actor: User,
        idempotency_key: str | None = None,
    ) -> Report:
        if self._organizations is None:
            raise RuntimeError("Organization repository is required to create reports")
        organization = self._organizations.get_by_id(request.organization_id)
        if organization is None or organization.status != OrganizationStatus.VERIFIED:
            raise OrganizationNotFoundError
        venue = self._venues.get_by_id(request.venue_id)
        if (
            venue is None
            or not venue.is_active
            or venue.organization_id != organization.organization_id
        ):
            raise VenueNotFoundError

        understood = self._understanding_service.understand(request.public_description)
        understood_category = understood.category.strip().lower()
        if understood_category in {"", "unknown"}:
            understood_category = request.category.strip().lower()
        normalised = NormalisedAttributes(
            category=understood_category,
            canonical_description_en=understood.canonical_description_en.strip()
            or request.public_description.strip(),
            approximate_colour=request.approximate_colour.strip().lower()
            if request.approximate_colour
            else understood.color,
            brand=request.brand.strip() if request.brand else None,
            distinctive_features=tuple(
                feature.strip()
                for feature in (request.distinctive_features or understood.distinctive_features)
                if feature.strip()
            ),
            location_hint=understood.location_hint or request.location_zone,
            uncertainties=tuple(understood.uncertainties),
        )

        initial_status: LostReportStatus | FoundReportStatus
        if request.report_type == ReportType.LOST:
            initial_status = LostReportStatus.ACTIVE
        else:
            initial_status = FoundReportStatus.REPORTED

        report = Report(
            report_id=str(uuid4()),
            venue_id=request.venue_id,
            organization_id=organization.organization_id,
            report_type=request.report_type,
            item_name=request.item_name.strip(),
            item_date=request.item_date,
            public_description=request.public_description.strip(),
            normalised_attributes=normalised,
            private_attributes=dict(request.private_attributes),
            created_by=actor.user_id,
            status=initial_status,
            location_zone=request.location_zone.strip() if request.location_zone else None,
            reported_time_range=request.reported_time_range,
            image_object_keys=tuple(request.image_object_keys),
        )
        return self._repository.create(report, idempotency_key)

    def get_report(self, report_id: str, actor: User) -> Report:
        report = self._repository.get_by_id(report_id)
        if report is None:
            raise ReportNotFoundError
        owns_report_in_organization = any(
            own_report.organization_id == report.organization_id
            for own_report in self._repository.list_by_user(actor.user_id)
        )
        if (
            report.created_by != actor.user_id
            and report.venue_id not in actor.authorised_venue_ids
            and not owns_report_in_organization
        ):
            raise ReportAccessDeniedError
        return report

    def list_mine(self, actor: User) -> list[Report]:
        return self._repository.list_by_user(actor.user_id)

    def cancel_report(self, report_id: str, actor: User) -> Report:
        report = self.get_report(report_id, actor)
        if report.created_by != actor.user_id:
            raise ReportAccessDeniedError

        new_status: LostReportStatus | FoundReportStatus
        if report.report_type == ReportType.LOST:
            new_status = LostReportStatus.CANCELLED
        else:
            new_status = FoundReportStatus.CANCELLED

        status = transition_report_status(report.report_type, report.status, new_status)
        updated = replace(report, status=status, updated_at=datetime.now(UTC))
        return self._repository.update(updated)

    def public_response(self, report: Report) -> ReportResponse:
        normalised = report.normalised_attributes
        return ReportResponse(
            report_id=report.report_id,
            organization_id=report.organization_id,
            venue_id=report.venue_id,
            report_type=report.report_type,
            status=report.status,
            item_name=report.item_name or report.category,
            item_date=report.item_date,
            category=normalised.category,
            public_description=report.public_description,
            approximate_colour=normalised.approximate_colour,
            brand=normalised.brand,
            distinctive_features=list(normalised.distinctive_features),
            location_zone=report.location_zone,
            reported_time_range=report.reported_time_range,
            image_object_keys=list(report.image_object_keys),
            created_at=report.created_at,
            updated_at=report.updated_at,
        )
