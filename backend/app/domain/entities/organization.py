from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.domain.enums import OrganizationStatus


@dataclass(frozen=True, slots=True)
class Organization:
    organization_id: str
    name: str
    organization_type: str
    official_email: str
    representative_user_id: str
    representative_name: str
    designation: str
    contact_phone: str
    address: str
    city: str
    state: str
    website: str | None
    description: str
    status: OrganizationStatus = OrganizationStatus.VERIFIED
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
