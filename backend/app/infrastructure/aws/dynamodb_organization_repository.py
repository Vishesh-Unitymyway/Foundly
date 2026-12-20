import base64
import json
from datetime import datetime
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

from app.domain.entities.organization import Organization
from app.domain.enums import OrganizationStatus


class DynamoDbOrganizationRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        self._table = boto3.resource("dynamodb", region_name=region_name).Table(table_name)

    def get_by_id(self, organization_id: str) -> Organization | None:
        response = self._table.get_item(
            Key={"PK": f"ORGANIZATION#{organization_id}", "SK": "PROFILE"},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if item is None:
            return None
        return Organization(
            organization_id=str(item["organization_id"]),
            name=str(item["name"]),
            organization_type=str(item["organization_type"]),
            official_email=str(item["official_email"]),
            representative_user_id=str(item["representative_user_id"]),
            representative_name=str(item["representative_name"]),
            designation=str(item["designation"]),
            contact_phone=str(item["contact_phone"]),
            address=str(item["address"]),
            city=str(item["city"]),
            state=str(item["state"]),
            website=item.get("website"),
            description=str(item["description"]),
            status=OrganizationStatus(str(item["status"])),
            created_at=datetime.fromisoformat(str(item["created_at"])),
            updated_at=datetime.fromisoformat(str(item["updated_at"])),
        )

    def list_by_status(
        self,
        status: OrganizationStatus,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Organization], str | None]:
        query: dict[str, Any] = {
            "IndexName": "GSI1",
            "KeyConditionExpression": Key("GSI1PK").eq(f"STATUS#{status.value}"),
            "Limit": limit,
            "ScanIndexForward": True,
        }
        prefix = search.strip().casefold() if search else ""
        if prefix:
            query["KeyConditionExpression"] &= Key("GSI1SK").begins_with(prefix)
        if next_token:
            query["ExclusiveStartKey"] = self._decode_token(next_token)

        response = self._table.query(**query)
        organizations = [self._deserialize(item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey")
        token = self._encode_token(last_key) if last_key else None
        return organizations, token

    @staticmethod
    def _deserialize(item: dict[str, Any]) -> Organization:
        return Organization(
            organization_id=str(item["organization_id"]),
            name=str(item["name"]),
            organization_type=str(item["organization_type"]),
            official_email=str(item["official_email"]),
            representative_user_id=str(item["representative_user_id"]),
            representative_name=str(item["representative_name"]),
            designation=str(item["designation"]),
            contact_phone=str(item["contact_phone"]),
            address=str(item["address"]),
            city=str(item["city"]),
            state=str(item["state"]),
            website=item.get("website"),
            description=str(item["description"]),
            status=OrganizationStatus(str(item["status"])),
            created_at=datetime.fromisoformat(str(item["created_at"])),
            updated_at=datetime.fromisoformat(str(item["updated_at"])),
        )

    @staticmethod
    def _encode_token(key: dict[str, Any]) -> str:
        encoded = json.dumps(key, separators=(",", ":"), sort_keys=True).encode()
        return base64.urlsafe_b64encode(encoded).decode().rstrip("=")

    @staticmethod
    def _decode_token(token: str) -> dict[str, Any]:
        try:
            padding = "=" * (-len(token) % 4)
            key = json.loads(base64.urlsafe_b64decode(token + padding))
        except (ValueError, json.JSONDecodeError) as error:
            raise ValueError("Invalid organization pagination token") from error
        if not isinstance(key, dict) or not {"PK", "SK", "GSI1PK", "GSI1SK"} <= key.keys():
            raise ValueError("Invalid organization pagination token")
        return key
