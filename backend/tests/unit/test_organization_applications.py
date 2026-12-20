import hashlib
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.exceptions import (
    OrganizationApplicationAccessDeniedError,
    OrganizationApplicationConflictError,
    OrganizationEmailVerificationRequiredError,
    PlatformAdminAccessRequiredError,
)
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole, OrganizationApplicationStatus
from app.repositories.local.in_memory_audit_repository import InMemoryAuditRepository
from app.repositories.local.in_memory_email_outbox_repository import (
    InMemoryEmailOutboxRepository,
)
from app.repositories.local.in_memory_organization_application_repository import (
    InMemoryOrganizationApplicationRepository,
)
from app.repositories.local.in_memory_venue_repository import InMemoryVenueRepository
from app.schemas.organization_application import (
    OrganizationApplicationCreateRequest,
    OrganizationDocumentInput,
    RejectOrganizationApplicationRequest,
)
from app.services.email_delivery_service import EmailDeliveryService
from app.services.organization_application_service import OrganizationApplicationService


class FakeEmailProvider:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str, str]] = []

    def send(self, recipient: str, subject: str, text_body: str, html_body: str) -> bool:
        self.messages.append((recipient, subject, text_body, html_body))
        return True


class FakeDocumentStorage:
    def presign_organization_document(self, user_id, mime_type, size_bytes):
        assert 1 <= size_bytes <= 10 * 1024 * 1024
        return (
            f"organization-submissions/{user_id}/test.pdf",
            "https://private-upload.example/signed",
            None,
        )

    def validate_organization_document(self, object_key, user_id):
        if not object_key.startswith(f"organization-submissions/{user_id}/"):
            raise AssertionError("document key must be scoped to its applicant")
        return "application/pdf", 1024

    def presign_organization_document_download(self, object_key, expires_in=300):
        from datetime import UTC, datetime, timedelta

        assert object_key.startswith("organization-submissions/")
        assert 1 <= expires_in <= 300
        return (
            "https://private-download.example/signed",
            datetime.now(UTC) + timedelta(seconds=expires_in),
        )

    def set_organization_document_retention(self, object_keys, state):
        self.retention_changes.append((list(object_keys), state))


@pytest.fixture
def onboarding():
    venues = InMemoryVenueRepository()
    audit = InMemoryAuditRepository()
    repository = InMemoryOrganizationApplicationRepository(audit)
    email = FakeEmailProvider()
    storage = FakeDocumentStorage()
    delivery = EmailDeliveryService(
        InMemoryEmailOutboxRepository(repository.outbox),
        email,
        audit,
    )
    service = OrganizationApplicationService(
        repository,
        storage,
        audit,
        delivery,
        "configured-review-team@example.test",
        "https://foundly.example",
    )
    storage.retention_changes = []
    return service, repository, venues, audit, email


@pytest.fixture
def applicant() -> User:
    return User(
        user_id="representative-1",
        email="rep@northvalley.edu",
        display_name="Avery Representative",
        email_verified=True,
    )


def create_request() -> OrganizationApplicationCreateRequest:
    return OrganizationApplicationCreateRequest(
        organization_name="North Valley University",
        organization_type="University",
        official_email="rep@northvalley.edu",
        representative_name="Avery Representative",
        designation="Student Services Director",
        contact_phone="+1 555 010 1234",
        address="12 University Way",
        city="North Valley",
        state="California",
        website="https://northvalley.edu",
        description="A university requesting a verified lost-and-found organization profile.",
        documents=[
            OrganizationDocumentInput(
                object_key="organization-submissions/representative-1/test.pdf",
                filename="registration.pdf",
            )
        ],
    )


def verification_token(email_message: tuple[str, str, str, str]) -> str:
    verification_link = re.search(r"https://\S+", email_message[2])
    assert verification_link is not None
    return parse_qs(urlsplit(verification_link.group()).query)["token"][0]


def test_submission_requires_cognito_verified_matching_official_email(onboarding, applicant):
    service, repository, _, _, email = onboarding
    unverified = User(
        user_id=applicant.user_id,
        email=applicant.email,
        display_name=applicant.display_name,
        email_verified=False,
    )
    with pytest.raises(OrganizationEmailVerificationRequiredError):
        service.submit(create_request(), unverified)

    mismatched_request = create_request().model_copy(
        update={"official_email": "someone-else@northvalley.edu"}
    )
    with pytest.raises(OrganizationEmailVerificationRequiredError):
        service.submit(mismatched_request, applicant)

    assert (
        repository.list_by_status(
            OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION,
            10,
            None,
        )[0]
        == []
    )
    assert email.messages == []


def test_verification_is_hashed_single_use_and_notifies_configured_admin(
    onboarding,
    applicant,
):
    service, repository, _, audit, email = onboarding
    application, email_sent = service.submit(create_request(), applicant)
    assert email_sent
    reviewer = User(
        user_id="platform-admin-1",
        email="admin@example.test",
        display_name="Platform Admin",
        application_role=ApplicationRole.PLATFORM_ADMIN,
    )
    with pytest.raises(OrganizationApplicationConflictError):
        service.get_for_review(application.application_id, reviewer)
    stored = repository.get_by_id(application.application_id)
    assert stored is not None
    assert stored.verification_token_hash is not None
    token = verification_token(email.messages[0])
    assert stored.verification_token_hash != token
    queued = repository.outbox[f"{application.application_id}:ORGANIZATION_EMAIL_VERIFICATION"]
    assert queued.status == "SENT"
    assert queued.notification.valid_until_epoch == application.verification_token_expires_at
    assert queued.notification.text_body == ""
    assert queued.notification.html_body == ""
    assert token not in repr(stored)
    with pytest.raises(OrganizationApplicationConflictError):
        repository.verify_email(
            application.application_id,
            hashlib.sha256(token.encode("utf-8")).hexdigest(),
            datetime.now(UTC).isoformat(),
            stored.verification_token_expires_at,
        )

    verified, admin_notified = service.verify_email(application.application_id, token)
    assert verified.status == OrganizationApplicationStatus.PENDING_VERIFICATION
    assert verified.verified_email == applicant.email
    assert verified.verification_token_hash is None
    assert admin_notified
    assert email.messages[1][0] == "configured-review-team@example.test"
    assert "REVIEW ORGANIZATION" in email.messages[1][3]
    assert "This link does not approve the application" in email.messages[1][2]
    assert [event.event_type for event in audit.list_for_entity(application.application_id)] == [
        "ORGANIZATION_APPLICATION_SUBMITTED",
        "ORGANIZATION_EMAIL_VERIFIED",
    ]

    with pytest.raises(OrganizationApplicationConflictError):
        service.verify_email(application.application_id, token)

    other_user = User(
        user_id="different-user",
        email="other@example.test",
        display_name="Other User",
    )
    with pytest.raises(OrganizationApplicationAccessDeniedError):
        service.get_for_applicant(application.application_id, other_user)


def test_platform_admin_review_approval_provisions_only_after_approval(
    onboarding,
    applicant,
):
    service, repository, venues, audit, email = onboarding
    application, _ = service.submit(create_request(), applicant)
    token = verification_token(email.messages[0])
    pending, _ = service.verify_email(application.application_id, token)
    assert venues.get_by_id(application.application_id) is None
    assert pending.status == OrganizationApplicationStatus.PENDING_VERIFICATION

    member = User(
        user_id="member-1",
        email="member@example.test",
        display_name="Member",
    )
    with pytest.raises(PlatformAdminAccessRequiredError):
        service.list_pending(member, 10, None)
    with pytest.raises(PlatformAdminAccessRequiredError):
        service.approve(application.application_id, member)
    with pytest.raises(PlatformAdminAccessRequiredError):
        service.presign_document_preview(
            application.application_id,
            pending.documents[0].document_id,
            member,
        )

    platform_admin = User(
        user_id="platform-admin-1",
        email="admin@example.test",
        display_name="Platform Admin",
        application_role=ApplicationRole.PLATFORM_ADMIN,
    )
    applications, next_token = service.list_pending(platform_admin, 10, None)
    assert [item.application_id for item in applications] == [application.application_id]
    assert next_token is None
    preview_url, expires_at = service.presign_document_preview(
        application.application_id,
        pending.documents[0].document_id,
        platform_admin,
    )
    assert preview_url.startswith("https://")
    assert expires_at is not None

    approved, representative_notified = service.approve(
        application.application_id,
        platform_admin,
    )
    assert representative_notified
    assert approved.status == OrganizationApplicationStatus.VERIFIED
    assert venues.get_by_id(application.application_id) is None
    assert repository.organizations[application.application_id].name == "North Valley University"
    assert repository.provisioned_user_organizations[applicant.user_id] == {
        application.application_id
    }
    active_venues, _ = venues.list_active(None, 100, None)
    assert application.application_id not in {venue.venue_id for venue in active_venues}
    assert "ORGANIZATION_APPLICATION_APPROVED" in {
        event.event_type for event in audit.list_for_entity(application.application_id)
    }
    with pytest.raises(OrganizationApplicationConflictError):
        service.approve(application.application_id, platform_admin)


def test_rejection_requires_platform_admin_and_preserves_reason(onboarding, applicant):
    service, repository, venues, audit, email = onboarding
    application, _ = service.submit(create_request(), applicant)
    token = verification_token(email.messages[0])
    service.verify_email(application.application_id, token)
    platform_admin = User(
        user_id="platform-admin-1",
        email="admin@example.test",
        display_name="Platform Admin",
        application_role=ApplicationRole.PLATFORM_ADMIN,
    )

    rejected, representative_notified = service.reject(
        application.application_id,
        platform_admin,
        "Registration certificate is incomplete.",
    )
    assert representative_notified
    assert rejected.status == OrganizationApplicationStatus.REJECTED
    assert rejected.rejection_reason == "Registration certificate is incomplete."
    assert repository.provisioned_user_organizations == {}
    active_venues, _ = venues.list_active(None, 100, None)
    assert application.application_id not in {venue.venue_id for venue in active_venues}
    assert "ORGANIZATION_APPLICATION_REJECTED" in {
        event.event_type for event in audit.list_for_entity(application.application_id)
    }


def test_rejection_schema_requires_a_meaningful_explanation():
    with pytest.raises(ValueError):
        RejectOrganizationApplicationRequest(reason="No")


def test_email_failure_keeps_application_and_durable_notification_intent(onboarding, applicant):
    service, repository, _, _, email = onboarding
    email.send = lambda *_args: False

    application, email_sent = service.submit(create_request(), applicant)

    assert not email_sent
    assert repository.get_by_id(application.application_id) is not None
    notification = repository.outbox[
        f"{application.application_id}:ORGANIZATION_EMAIL_VERIFICATION"
    ]
    assert notification.status == "PENDING"
    assert notification.attempt_count == 1
