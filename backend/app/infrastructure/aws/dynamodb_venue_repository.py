import base64
import json
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, Key

from app.domain.entities.venue import Venue


class DynamoDbVenueRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        self._table = boto3.resource("dynamodb", region_name=region_name).Table(table_name)

    def save(self, venue: Venue) -> Venue:
        self._save_item(venue)
        return venue

    def create(self, venue: Venue) -> Venue:
        from botocore.exceptions import ClientError

        try:
            self._save_item(venue, condition="attribute_not_exists(PK)")
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ValueError("Venue already exists") from error
            raise
        return venue

    def _save_item(self, venue: Venue, condition: str | None = None) -> None:
        item: dict[str, Any] = {
            "PK": f"VENUE#{venue.venue_id}",
            "SK": "PROFILE",
            "venue_id": venue.venue_id,
            "name": venue.name,
            "is_active": venue.is_active,
            "created_at": venue.created_at.isoformat(),
            "GSI1PK": "ORG_STATUS#ACTIVE" if venue.is_active else "ORG_STATUS#INACTIVE",
            "GSI1SK": f"{venue.name.casefold()}#{venue.venue_id}",
        }
        if venue.organization_id:
            item["organization_id"] = venue.organization_id
        for field in ("organization_type", "address", "website", "lost_found_info"):
            value = getattr(venue, field)
            if value is not None:
                item[field] = value
        put_params: dict[str, Any] = {"Item": item}
        if condition:
            put_params["ConditionExpression"] = condition
        self._table.put_item(**put_params)

    def list_by_organization(self, organization_id: str) -> list[Venue]:
        venues: list[Venue] = []
        query: dict[str, Any] = {
            "IndexName": "GSI1",
            "KeyConditionExpression": Key("GSI1PK").eq("ORG_STATUS#ACTIVE"),
            "FilterExpression": Attr("organization_id").eq(organization_id),
        }
        while True:
            response = self._table.query(**query)
            venues.extend(self._deserialize(item) for item in response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                return venues
            query["ExclusiveStartKey"] = last_key

    def get_by_id(self, venue_id: str) -> Venue | None:
        response = self._table.get_item(
            Key={"PK": f"VENUE#{venue_id}", "SK": "PROFILE"},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return self._deserialize(item) if item else None

    def list_active(
        self,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Venue], str | None]:
        query: dict[str, Any] = {
            "IndexName": "GSI1",
            "KeyConditionExpression": Key("GSI1PK").eq("ORG_STATUS#ACTIVE"),
            "Limit": limit,
            "ScanIndexForward": True,
        }
        prefix = search.strip().casefold() if search else ""
        if prefix:
            query["KeyConditionExpression"] &= Key("GSI1SK").begins_with(prefix)
        if next_token:
            query["ExclusiveStartKey"] = self._decode_token(next_token)

        response = self._table.query(**query)
        venues = [self._deserialize(item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey")
        token = self._encode_token(last_key) if last_key else None
        return venues, token

    @staticmethod
    def _deserialize(item: dict[str, Any]) -> Venue:
        from datetime import datetime

        return Venue(
            venue_id=str(item["venue_id"]),
            name=str(item["name"]),
            is_active=item.get("is_active", True) is True,
            created_at=datetime.fromisoformat(str(item["created_at"])),
            organization_type=item.get("organization_type"),
            address=item.get("address"),
            website=item.get("website"),
            lost_found_info=item.get("lost_found_info"),
            organization_id=item.get("organization_id"),
        )

    @staticmethod
    def _encode_token(key: dict[str, Any]) -> str:
        encoded = json.dumps(key, separators=(",", ":"), sort_keys=True).encode()
        return base64.urlsafe_b64encode(encoded).decode().rstrip("=")

    @staticmethod
    def _decode_token(token: str) -> dict[str, Any]:
        padding = "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(token + padding)
        key = json.loads(decoded)
        if not isinstance(key, dict) or not {"PK", "SK", "GSI1PK", "GSI1SK"} <= key.keys():
            raise ValueError("Invalid organization pagination token")
        return key
