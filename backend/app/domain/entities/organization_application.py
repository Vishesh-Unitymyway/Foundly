from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.domain.enums import OrganizationApplicationStatus


@dataclass(frozen=True, slots=True)
class OrganizationDocument:
    document_id: str
    object_key: str
    filename: str
    content_type: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class OrganizationApplication:
    application_id: str
    applicant_user_id: str
    organization_name: str
    organization_type: str
    official_email: str
    representative_name: str
    designation: str
    contact_phone: str
    address: str
    city: str
    state: str
    website: str | None
    description: str
    documents: tuple[OrganizationDocument, ...]
    status: OrganizationApplicationStatus = OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION
    verified_email: str | None = None
    email_verified_at: datetime | None = None
    verification_token_hash: str | None = field(default=None, repr=False)
    verification_token_expires_at: int | None = field(default=None, repr=False)
    verification_last_sent_at: int | None = field(default=None, repr=False)
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
