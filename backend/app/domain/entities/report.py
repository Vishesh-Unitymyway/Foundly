from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType


@dataclass(frozen=True, slots=True)
class NormalisedAttributes:
    category: str
    canonical_description_en: str
    approximate_colour: str | None = None
    brand: str | None = None
    distinctive_features: tuple[str, ...] = ()
    location_hint: str | None = None
    uncertainties: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Report:
    report_id: str
    venue_id: str
    report_type: ReportType
    public_description: str
    normalised_attributes: NormalisedAttributes
    private_attributes: dict[str, str]
    created_by: str
    status: LostReportStatus | FoundReportStatus
    organization_id: str | None = None
    item_name: str | None = None
    item_date: date | None = None
    location_zone: str | None = None
    reported_time_range: dict[str, str] | None = None
    image_object_keys: tuple[str, ...] = ()
    matching_metadata: dict[str, str] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def category(self) -> str:
        return self.normalised_attributes.category
