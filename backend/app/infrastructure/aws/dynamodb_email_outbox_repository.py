from datetime import UTC, datetime
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app.domain.entities.email_notification import EmailNotification, EmailNotificationRecord

RETENTION_SECONDS = 90 * 24 * 60 * 60


class DynamoDbEmailOutboxRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        self._table = boto3.resource("dynamodb", region_name=region_name).Table(table_name)

    def enqueue(self, notification: EmailNotification) -> None:
        now_epoch = int(notification.created_at.timestamp())
        try:
            self._table.put_item(
                Item=self._item(notification, now_epoch),
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            existing = self.get(notification.notification_id)
            if (
                existing is None
                or existing.notification.event_type != notification.event_type
                or existing.notification.recipient != notification.recipient
            ):
                raise

    def get(self, notification_id: str) -> EmailNotificationRecord | None:
        response = self._table.get_item(
            Key={"PK": f"NOTIFICATION#{notification_id}", "SK": "OUTBOX"},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return self._deserialize(item) if item else None

    def claim(
        self,
        notification_id: str,
        now_epoch: int,
        lease_until: int,
        lease_token: str,
    ) -> bool:
        try:
            self._table.update_item(
                Key={"PK": f"NOTIFICATION#{notification_id}", "SK": "OUTBOX"},
                UpdateExpression=(
                    "SET lease_until = :lease_until, lease_token = :lease_token, "
                    "updated_at = :updated_at "
                    "ADD attempt_count :one"
                ),
                ConditionExpression=(
                    "#status = :pending AND next_attempt_at <= :now AND "
                    "(attribute_not_exists(lease_until) OR lease_until < :now)"
                ),
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={
                    ":lease_until": lease_until,
                    ":lease_token": lease_token,
                    ":updated_at": datetime.fromtimestamp(now_epoch, UTC).isoformat(),
                    ":one": 1,
                    ":pending": "PENDING",
                    ":now": now_epoch,
                },
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def mark_sent(self, notification_id: str, now_epoch: int, lease_token: str) -> None:
        self._table.update_item(
            Key={"PK": f"NOTIFICATION#{notification_id}", "SK": "OUTBOX"},
            UpdateExpression=(
                "SET #status = :sent, GSI1PK = :status_key, GSI1SK = :sort_key, "
                "updated_at = :updated_at, expires_at = :expires_at "
                "REMOVE lease_until, lease_token, last_error, text_body, html_body"
            ),
            ConditionExpression="lease_token = :lease_token",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":sent": "SENT",
                ":status_key": "STATUS#SENT",
                ":sort_key": f"{now_epoch:010d}#{notification_id}",
                ":updated_at": datetime.fromtimestamp(now_epoch, UTC).isoformat(),
                ":expires_at": now_epoch + RETENTION_SECONDS,
                ":lease_token": lease_token,
            },
        )

    def mark_failure(
        self,
        notification_id: str,
        now_epoch: int,
        error_code: str,
        retry_at: int | None,
        lease_token: str,
    ) -> None:
        status = "PENDING" if retry_at is not None else "FAILED"
        scheduled_at = retry_at if retry_at is not None else now_epoch
        values: dict[str, Any] = {
            ":status": status,
            ":status_key": f"STATUS#{status}",
            ":sort_key": f"{scheduled_at:010d}#{notification_id}",
            ":next_attempt": scheduled_at,
            ":updated_at": datetime.fromtimestamp(now_epoch, UTC).isoformat(),
            ":error": error_code[:128],
        }
        expression = (
            "SET #status = :status, GSI1PK = :status_key, GSI1SK = :sort_key, "
            "next_attempt_at = :next_attempt, updated_at = :updated_at, last_error = :error "
            "REMOVE lease_until, lease_token"
        )
        if status == "FAILED":
            expression = expression.replace(
                "SET #status = :status,",
                "SET #status = :status, expires_at = :expires_at,",
            )
            values[":expires_at"] = now_epoch + RETENTION_SECONDS
            if error_code == "VerificationLinkExpired":
                expression = expression.replace(
                    "REMOVE lease_until, lease_token",
                    "REMOVE lease_until, lease_token, text_body, html_body",
                )
        else:
            expression = expression.replace(
                "REMOVE lease_until, lease_token",
                "REMOVE lease_until, lease_token, expires_at",
            )
        self._table.update_item(
            Key={"PK": f"NOTIFICATION#{notification_id}", "SK": "OUTBOX"},
            UpdateExpression=expression,
            ConditionExpression="lease_token = :lease_token",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={**values, ":lease_token": lease_token},
        )

    def list_failed(self, limit: int) -> list[EmailNotificationRecord]:
        response = self._table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq("STATUS#FAILED"),
            Limit=limit,
            ScanIndexForward=True,
        )
        return [self._deserialize(item) for item in response.get("Items", [])]

    def list_pending(self, limit: int, now_epoch: int) -> list[EmailNotificationRecord]:
        response = self._table.query(
            IndexName="GSI1",
            KeyConditionExpression=(
                Key("GSI1PK").eq("STATUS#PENDING") & Key("GSI1SK").lte(f"{now_epoch:010d}#~")
            ),
            Limit=limit,
            ScanIndexForward=True,
        )
        return [self._deserialize(item) for item in response.get("Items", [])]

    def retry_failed(self, notification_id: str, now_epoch: int) -> bool:
        try:
            self._table.update_item(
                Key={"PK": f"NOTIFICATION#{notification_id}", "SK": "OUTBOX"},
                UpdateExpression=(
                    "SET #status = :pending, GSI1PK = :status_key, GSI1SK = :sort_key, "
                    "next_attempt_at = :now, updated_at = :updated_at "
                    "REMOVE expires_at, last_error"
                ),
                ConditionExpression="#status = :failed",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={
                    ":pending": "PENDING",
                    ":status_key": "STATUS#PENDING",
                    ":sort_key": f"{now_epoch:010d}#{notification_id}",
                    ":now": now_epoch,
                    ":updated_at": datetime.fromtimestamp(now_epoch, UTC).isoformat(),
                    ":failed": "FAILED",
                },
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    @staticmethod
    def _item(notification: EmailNotification, next_attempt_at: int) -> dict[str, Any]:
        item = {
            "PK": f"NOTIFICATION#{notification.notification_id}",
            "SK": "OUTBOX",
            "notification_id": notification.notification_id,
            "event_type": notification.event_type,
            "recipient": notification.recipient,
            "subject": notification.subject,
            "text_body": notification.text_body,
            "html_body": notification.html_body,
            "status": "PENDING",
            "GSI1PK": "STATUS#PENDING",
            "GSI1SK": f"{next_attempt_at:010d}#{notification.notification_id}",
            "attempt_count": 0,
            "next_attempt_at": next_attempt_at,
            "created_at": notification.created_at.isoformat(),
            "updated_at": notification.created_at.isoformat(),
        }
        if notification.valid_until_epoch is not None:
            item["valid_until_epoch"] = notification.valid_until_epoch
        return item

    @staticmethod
    def _deserialize(item: dict[str, Any]) -> EmailNotificationRecord:
        created_at = datetime.fromisoformat(str(item["created_at"]))
        notification = EmailNotification(
            notification_id=str(item["notification_id"]),
            event_type=str(item["event_type"]),
            recipient=str(item["recipient"]),
            subject=str(item["subject"]),
            text_body=str(item.get("text_body", "")),
            html_body=str(item.get("html_body", "")),
            created_at=created_at,
            valid_until_epoch=(
                int(item["valid_until_epoch"])
                if item.get("valid_until_epoch") is not None
                else None
            ),
        )
        return EmailNotificationRecord(
            notification=notification,
            status=str(item["status"]),
            attempt_count=int(item.get("attempt_count", 0)),
            next_attempt_at=int(item.get("next_attempt_at", 0)),
            updated_at=datetime.fromisoformat(str(item["updated_at"])),
            last_error=item.get("last_error"),
            expires_at=int(item["expires_at"]) if item.get("expires_at") is not None else None,
        )
