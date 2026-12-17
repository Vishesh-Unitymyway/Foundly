from datetime import UTC, datetime

from app.domain.enums import ApplicationRole
from app.infrastructure.aws.dynamodb_user_repository import DynamoDbUserRepository


class FakeTable:
    def __init__(self, item: dict[str, object] | None = None) -> None:
        self.item = item
        self.put_calls = []

    def get_item(self, **_kwargs):
        return {"Item": self.item} if self.item is not None else {}

    def put_item(self, **kwargs):
        self.put_calls.append(kwargs)
        self.item = kwargs["Item"]


def repository(table: FakeTable) -> DynamoDbUserRepository:
    instance = object.__new__(DynamoDbUserRepository)
    instance._table = table
    return instance


def test_new_profile_gets_only_the_default_member_role_and_venue() -> None:
    table = FakeTable()
    user = repository(table).get_or_create(
        "cognito-sub",
        "member@example.com",
        "Member",
    )

    assert user.application_role == ApplicationRole.MEMBER
    assert user.authorised_venue_ids == frozenset({"campus-main"})
    assert table.put_calls[0]["ConditionExpression"] == "attribute_not_exists(PK)"


def test_existing_profile_role_and_venues_are_server_managed() -> None:
    now = datetime.now(UTC).isoformat()
    table = FakeTable(
        {
            "user_id": "cognito-sub",
            "email": "admin@example.com",
            "display_name": "Venue Admin",
            "application_role": "VENUE_ADMIN",
            "authorised_venue_ids": ["campus-west"],
            "created_at": now,
            "updated_at": now,
        }
    )

    user = repository(table).get_or_create(
        "cognito-sub",
        "admin@example.com",
        "Venue Admin",
    )

    assert user.application_role == ApplicationRole.VENUE_ADMIN
    assert user.authorised_venue_ids == frozenset({"campus-west"})
    assert table.put_calls == []
