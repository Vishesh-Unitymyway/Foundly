from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import OrganizationApplicationStatus


class OrganizationDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object_key: str = Field(min_length=1, max_length=512)
    filename: str = Field(min_length=1, max_length=255)


class OrganizationApplicationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_name: str = Field(min_length=2, max_length=160)
    organization_type: str = Field(min_length=2, max_length=80)
    official_email: str = Field(
        min_length=5,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    representative_name: str = Field(min_length=2, max_length=120)
    designation: str = Field(min_length=2, max_length=100)
    contact_phone: str = Field(min_length=7, max_length=32)
    address: str = Field(min_length=5, max_length=240)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    website: str | None = Field(default=None, max_length=2048)
    description: str = Field(min_length=20, max_length=2000)
    documents: list[OrganizationDocumentInput] = Field(min_length=1, max_length=5)

    @field_validator(
        "organization_name",
        "organization_type",
        "official_email",
        "representative_name",
        "designation",
        "contact_phone",
        "address",
        "city",
        "state",
        "description",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("contact_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if (
            not value.lstrip("+")
            .replace(" ", "")
            .replace("-", "")
            .replace("(", "")
            .replace(")", "")
            .isdigit()
        ):
            raise ValueError("Enter a valid contact phone number.")
        return value

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        if value is not None and value and not value.startswith(("https://", "http://")):
            raise ValueError("Website must start with https:// or http://.")
        return value or None


class OrganizationDocumentResponse(BaseModel):
    document_id: str
    filename: str
    content_type: str
    size_bytes: int


class OrganizationApplicationResponse(BaseModel):
    application_id: str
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
    documents: list[OrganizationDocumentResponse]
    status: OrganizationApplicationStatus
    verified_email: str | None
    email_verified_at: datetime | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class OrganizationApplicationSubmissionResponse(BaseModel):
    application: OrganizationApplicationResponse
    verification_email_sent: bool


class OrganizationApplicationStatusResponse(BaseModel):
    application_id: str
    status: OrganizationApplicationStatus
    admin_notification_sent: bool | None = None
    verification_email_sent: bool | None = None
    representative_notification_sent: bool | None = None


class OrganizationApplicationPageResponse(BaseModel):
    applications: list[OrganizationApplicationResponse]
    next_token: str | None


class VerifyOrganizationEmailRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class RejectOrganizationApplicationRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("Provide a rejection reason of at least 10 characters.")
        return value


class OrganizationDocumentPresignRequest(BaseModel):
    content_type: Annotated[
        str,
        Field(pattern=r"^(application/pdf|image/jpeg|image/png)$"),
    ]
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)


class OrganizationDocumentPresignResponse(BaseModel):
    object_key: str
    upload_url: str
    expires_at: datetime


class OrganizationDocumentPreviewResponse(BaseModel):
    url: str
    expires_at: datetime


class FailedEmailNotificationResponse(BaseModel):
    notification_id: str
    event_type: str
    recipient: str
    subject: str
    status: str
    attempt_count: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class RetryEmailNotificationResponse(BaseModel):
    notification_id: str
    status: str
    delivered: bool
