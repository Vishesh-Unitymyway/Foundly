from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType


class CreateReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venue_id: str = Field(min_length=1, max_length=128)
    report_type: ReportType
    public_description: str = Field(min_length=10, max_length=2000)
    category: str = Field(min_length=1, max_length=64)
    approximate_colour: str | None = Field(default=None, max_length=64)
    brand: str | None = Field(default=None, max_length=128)
    distinctive_features: list[Annotated[str, Field(max_length=128)]] = Field(
        default_factory=list,
        max_length=20,
    )
    location_zone: str | None = Field(default=None, max_length=128)
    reported_time_range: (
        dict[
            Annotated[str, Field(min_length=1, max_length=32)],
            Annotated[str, Field(max_length=128)],
        ]
        | None
    ) = None
    private_attributes: dict[
        Annotated[str, Field(min_length=1, max_length=64)],
        Annotated[str, Field(max_length=512)],
    ] = Field(default_factory=dict, max_length=30)
    image_object_keys: list[Annotated[str, Field(min_length=1, max_length=512)]] = Field(
        default_factory=list,
        max_length=5,
    )

    @field_validator("venue_id", "public_description", "category", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    report_id: str
    venue_id: str
    report_type: ReportType
    status: LostReportStatus | FoundReportStatus
    category: str
    public_description: str
    approximate_colour: str | None = None
    brand: str | None = None
    distinctive_features: list[str] = Field(default_factory=list)
    location_zone: str | None = None
    reported_time_range: dict[str, str] | None = None
    image_object_keys: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PaginatedReportsResponse(BaseModel):
    items: list[ReportResponse]
    limit: int
    offset: int
    has_more: bool
