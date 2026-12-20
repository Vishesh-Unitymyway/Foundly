import base64
import json
from datetime import UTC, datetime
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app.domain.entities.notification import Notification


class DynamoDbNotificationRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        self._table = boto3.resource("dynamodb", region_name=region_name).Table(table_name)

    def create(self, notification: Notification) -> Notification:
        item = self._serialize(notification)
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
        return notification

    def list_for_user(
        self,
        user_id: str,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Notification], str | None]:
        query: dict[str, Any] = {
            "KeyConditionExpression": Key("PK").eq(f"USER#{user_id}")
            & Key("SK").begins_with("NOTIFICATION#"),
            "Limit": limit,
            "ScanIndexForward": False,
        }
        if next_token:
            query["ExclusiveStartKey"] = self._decode_token(next_token)
        response = self._table.query(**query)
        notifications = [self._deserialize(item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey")
        token = self._encode_token(last_key) if last_key else None
        return notifications, token

    def mark_read(self, user_id: str, notification_id: str) -> Notification | None:
        try:
            response = self._table.update_item(
                Key={
                    "PK": f"USER#{user_id}",
                    "SK": f"NOTIFICATION#{notification_id}",
                },
                UpdateExpression="SET read_at = if_not_exists(read_at, :now)",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeValues={":now": datetime.now(UTC).isoformat()},
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return None
            raise
        return self._deserialize(response["Attributes"])

    @staticmethod
    def _serialize(notification: Notification) -> dict[str, Any]:
        item: dict[str, Any] = {
            "PK": f"USER#{notification.recipient_user_id}",
            "SK": f"NOTIFICATION#{notification.notification_id}",
            "notification_id": notification.notification_id,
            "recipient_user_id": notification.recipient_user_id,
            "event_type": notification.event_type,
            "title": notification.title,
            "body": notification.body,
            "resource_path": notification.resource_path,
            "related_entity_id": notification.related_entity_id,
            "created_at": notification.created_at.isoformat(),
        }
        if notification.read_at is not None:
            item["read_at"] = notification.read_at.isoformat()
        return item

    @staticmethod
    def _deserialize(item: dict[str, Any]) -> Notification:
        return Notification(
            notification_id=str(item["notification_id"]),
            recipient_user_id=str(item["recipient_user_id"]),
            event_type=str(item["event_type"]),
            title=str(item["title"]),
            body=str(item["body"]),
            resource_path=str(item["resource_path"]),
            related_entity_id=str(item["related_entity_id"]),
            created_at=datetime.fromisoformat(str(item["created_at"])),
            read_at=(datetime.fromisoformat(str(item["read_at"])) if item.get("read_at") else None),
        )

    @staticmethod
    def _encode_token(key: dict[str, Any]) -> str:
        raw = json.dumps(key, separators=(",", ":"), sort_keys=True).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @staticmethod
    def _decode_token(token: str) -> dict[str, Any]:
        try:
            padding = "=" * (-len(token) % 4)
            key = json.loads(base64.urlsafe_b64decode(token + padding))
        except (ValueError, json.JSONDecodeError) as error:
            raise ValueError("Invalid notification pagination token") from error
        if not isinstance(key, dict) or not {"PK", "SK"} <= key.keys():
            raise ValueError("Invalid notification pagination token")
        return key
