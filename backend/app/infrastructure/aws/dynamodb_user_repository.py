from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

from app.domain.entities.user import User
from app.domain.enums import ApplicationRole

DEFAULT_VENUE_ID = "campus-main"


class DynamoDbUserRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(table_name)

    def get_or_create(self, user_id: str, email: str, display_name: str) -> User:
        key = {"PK": f"USER#{user_id}", "SK": "PROFILE"}
        response = self._table.get_item(Key=key, ConsistentRead=True)
        item = response.get("Item")
        if item is not None:
            return self._deserialize(item)

        now = datetime.now(UTC)
        user = User(
            user_id=user_id,
            email=email,
            display_name=display_name,
            application_role=ApplicationRole.MEMBER,
            authorised_venue_ids=frozenset({DEFAULT_VENUE_ID}),
            created_at=now,
            updated_at=now,
        )
        try:
            self._table.put_item(
                Item={
                    **key,
                    "user_id": user.user_id,
                    "email": user.email,
                    "display_name": user.display_name,
                    "application_role": user.application_role.value,
                    "authorised_venue_ids": sorted(user.authorised_venue_ids),
                    "created_at": user.created_at.isoformat(),
                    "updated_at": user.updated_at.isoformat(),
                },
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            response = self._table.get_item(Key=key, ConsistentRead=True)
            item = response.get("Item")
            if item is None:
                raise
            return self._deserialize(item)
        return user

    @staticmethod
    def _deserialize(item: dict[str, object]) -> User:
        try:
            role = ApplicationRole(str(item["application_role"]))
        except (KeyError, ValueError):
            role = ApplicationRole.MEMBER

        venue_ids = item.get("authorised_venue_ids", [])
        if not isinstance(venue_ids, list):
            venue_ids = []

        return User(
            user_id=str(item["user_id"]),
            email=str(item["email"]),
            display_name=str(item.get("display_name", item["email"])),
            application_role=role,
            authorised_venue_ids=frozenset(
                venue_id for venue_id in venue_ids if isinstance(venue_id, str)
            ),
            created_at=datetime.fromisoformat(str(item["created_at"])),
            updated_at=datetime.fromisoformat(str(item["updated_at"])),
        )
