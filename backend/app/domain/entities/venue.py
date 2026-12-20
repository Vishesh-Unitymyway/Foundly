from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class Venue:
    venue_id: str
    name: str
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    organization_type: str | None = None
    address: str | None = None
    website: str | None = None
    lost_found_info: str | None = None
    organization_id: str | None = None
