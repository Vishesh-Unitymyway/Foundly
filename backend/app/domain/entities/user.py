from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.domain.enums import ApplicationRole


@dataclass(frozen=True, slots=True)
class User:
    user_id: str
    email: str
    display_name: str
    application_role: ApplicationRole = ApplicationRole.MEMBER
    authorised_venue_ids: frozenset[str] = field(default_factory=frozenset)
    authorised_organization_ids: frozenset[str] = field(default_factory=frozenset)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    email_verified: bool = False
