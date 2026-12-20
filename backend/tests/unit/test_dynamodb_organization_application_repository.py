from copy import deepcopy
from datetime import UTC, datetime

from boto3.dynamodb.types import TypeSerializer

from app.domain.entities.email_notification import EmailNotification
from app.domain.entities.organization_application import OrganizationApplication
from app.domain.enums import ApplicationRole, OrganizationApplicationStatus
from app.infrastructure.aws.dynamodb_organization_application_repository import (
    DynamoDbOrganizationApplicationRepository,
)


class FakeApplicationsTable:
    def __init__(self, application: OrganizationApplication) -> None:
        self.item = DynamoDbOrganizationApplicationRepository.__new__(
            DynamoDbOrganizationApplicationRepository
        )._application_item(application)

    def get_item(self, *, Key, **_kwargs):
        if Key["PK"] == self.item["PK"] and Key["SK"] == self.item["SK"]:
            return {"Item": deepcopy(self.item)}
        return {}


class FakeDynamoClient:
    def __init__(self, on_success=None) -> None:
        self.calls = []
        self.on_success = on_success

    def transact_write_items(self, **kwargs):
        self.calls.append(kwargs)
        if self.on_success:
            self.on_success(kwargs["TransactItems"])


def make_repository(on_success=None):
    now = datetime.now(UTC)
    application = OrganizationApplication(
        application_id="application-1",
        applicant_user_id="representative-1",
        organization_name="North Valley University",
        organization_type="University",
        official_email="rep@northvalley.edu",
        representative_name="Avery Representative",
        designation="Director",
        contact_phone="+1 555 010 1234",
        address="12 University Way",
        city="North Valley",
        state="California",
        website="https://northvalley.edu",
        description="A verified university organization application.",
        documents=(),
        status=OrganizationApplicationStatus.PENDING_VERIFICATION,
        verified_email="rep@northvalley.edu",
        email_verified_at=now,
        created_at=now,
        updated_at=now,
    )
    repository = object.__new__(DynamoDbOrganizationApplicationRepository)
    repository._applications_table = FakeApplicationsTable(application)
    repository._applications_table_name = "organization-applications"
    repository._organizations_table_name = "organizations"
    repository._users_table_name = "users"
    repository._audit_events_table_name = "audit-events"
    repository._notifications_table_name = "email-outbox"
    repository._client = FakeDynamoClient(on_success)
    repository._serializer = TypeSerializer()
    return repository, application


def test_approval_is_an_atomic_organization_user_application_and_audit_transaction():
    repository, _ = make_repository()
    repository._client.on_success = lambda _actions: repository._applications_table.item.update(
        {
            "status": OrganizationApplicationStatus.VERIFIED.value,
            "GSI1PK": "STATUS#VERIFIED",
            "reviewed_by": "platform-admin-1",
        }
    )

    notification = EmailNotification(
        notification_id="application-1:approved",
        event_type="ORGANIZATION_APPLICATION_DECISION",
        recipient="rep@example.com",
        subject="Approved",
        text_body="approved",
        html_body="<p>approved</p>",
        created_at=datetime.now(UTC),
    )
    application = repository.approve(
        "application-1",
        "platform-admin-1",
        datetime.now(UTC).isoformat(),
        notification,
    )
    actions = repository._client.calls[0]["TransactItems"]
    assert application.status == OrganizationApplicationStatus.VERIFIED
    assert len(actions) == 5
    assert [next(iter(action)) for action in actions] == [
        "Update",
        "Put",
        "Update",
        "Put",
        "Put",
    ]
    assert [action[next(iter(action))]["TableName"] for action in actions] == [
        "organization-applications",
        "organizations",
        "users",
        "audit-events",
        "email-outbox",
    ]

    application_update = actions[0]["Update"]
    assert (
        "#status = :pending AND verified_email = :email"
        in application_update["ConditionExpression"]
    )
    organization = actions[1]["Put"]["Item"]
    assert organization["organization_id"] == {"S": "application-1"}
    assert organization["status"] == {"S": "VERIFIED"}
    user_update = actions[2]["Update"]
    assert user_update["ExpressionAttributeValues"][":role"] == {
        "S": ApplicationRole.ORGANIZATION_ADMIN.value
    }
    assert user_update["ExpressionAttributeValues"][":org_ids"] == {"L": [{"S": "application-1"}]}
    assert "attribute_exists(PK)" in user_update["ConditionExpression"]
    assert actions[3]["Put"]["ConditionExpression"] == "attribute_not_exists(PK)"
    outbox_item = actions[4]["Put"]["Item"]
    assert outbox_item["status"] == {"S": "PENDING"}
    assert outbox_item["notification_id"] == {"S": notification.notification_id}
