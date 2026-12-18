import hashlib
import logging
import time
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.core.exceptions import DuplicateReportError
from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType

logger = logging.getLogger(__name__)


class DynamoDbReportRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(table_name)
        self._client = boto3.client("dynamodb", region_name=region_name)
        self._serializer = TypeSerializer()

    def create(self, report: Report, idempotency_key: str | None = None) -> Report:
        item = self._serialize(report)
        item["PK"] = f"REPORT#{report.report_id}"
        item["SK"] = "METADATA"
        item["GSI1PK"] = report.venue_id
        item["GSI1SK"] = report.created_at.isoformat()
        item["GSI2PK"] = f"{report.report_type}#{report.status}"
        item["GSI2SK"] = report.created_at.isoformat()
        item["GSI3PK"] = report.created_by
        item["GSI3SK"] = report.created_at.isoformat()
        item["GSI4PK"] = report.category
        item["GSI4SK"] = f"{report.venue_id}#{report.created_at.isoformat()}"

        try:
            if idempotency_key is None:
                self._table.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(PK)",
                )
            else:
                idempotency_pk = self._idempotency_pk(report.created_by, idempotency_key)
                idempotency_item = {
                    "PK": idempotency_pk,
                    "SK": "METADATA",
                    "report_id": report.report_id,
                    "expires_at": int(time.time()) + 24 * 60 * 60,
                }
                self._client.transact_write_items(
                    TransactItems=[
                        {
                            "Put": {
                                "TableName": self._table.name,
                                "Item": self._serialize_item(item),
                                "ConditionExpression": "attribute_not_exists(PK)",
                            }
                        },
                        {
                            "Put": {
                                "TableName": self._table.name,
                                "Item": self._serialize_item(idempotency_item),
                                "ConditionExpression": "attribute_not_exists(PK)",
                            }
                        },
                    ]
                )
        except ClientError as error:
            error_code = error.response["Error"]["Code"]
            if error_code == "ConditionalCheckFailedException":
                raise DuplicateReportError from error
            if error_code == "TransactionCanceledException":
                cancellation_reasons = error.response.get("CancellationReasons", [])
                logger.error(
                    "DynamoDB report transaction cancelled; reasons=%s",
                    [
                        {
                            "code": reason.get("Code"),
                            "message": reason.get("Message"),
                        }
                        for reason in cancellation_reasons
                    ],
                )
                if idempotency_key is not None:
                    previous = self._table.get_item(
                        Key={
                            "PK": self._idempotency_pk(report.created_by, idempotency_key),
                            "SK": "METADATA",
                        },
                        ConsistentRead=True,
                    ).get("Item")
                    if previous is not None:
                        existing_report = self.get_by_id(previous["report_id"])
                        if existing_report is not None:
                            return existing_report
            raise
        return report

    def get_by_id(self, report_id: str) -> Report | None:
        response = self._table.get_item(
            Key={"PK": f"REPORT#{report_id}", "SK": "METADATA"},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return self._deserialize(item) if item else None

    def list_by_user(self, user_id: str) -> list[Report]:
        items = self._query_all(
            IndexName="GSI3",
            KeyConditionExpression=Key("GSI3PK").eq(user_id),
            ScanIndexForward=False,
        )
        return [self._deserialize(item) for item in items]

    def list_by_venue(self, venue_id: str) -> list[Report]:
        items = self._query_all(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(venue_id),
            ScanIndexForward=False,
        )
        return [self._deserialize(item) for item in items]

    def list_active_by_venue_and_type(
        self,
        venue_id: str,
        report_type: str,
    ) -> list[Report]:
        report_type = str(report_type)
        if report_type.endswith("Found") or report_type == "FOUND":
            status_keys = ("FOUND#REPORTED", "FOUND#IN_CUSTODY")
        else:
            status_keys = ("LOST#ACTIVE",)

        reports: list[Report] = []
        for status_key in status_keys:
            items = self._query_all(
                IndexName="GSI2",
                KeyConditionExpression=Key("GSI2PK").eq(status_key),
            )
            for item in items:
                report = self._deserialize(item)
                if report.venue_id == venue_id:
                    reports.append(report)
        return reports

    def update(self, report: Report) -> Report:
        item = self._serialize(report)
        item["GSI1PK"] = report.venue_id
        item["GSI1SK"] = report.created_at.isoformat()
        item["GSI2PK"] = f"{report.report_type}#{report.status}"
        item["GSI2SK"] = report.created_at.isoformat()
        item["GSI3PK"] = report.created_by
        item["GSI3SK"] = report.created_at.isoformat()
        item["GSI4PK"] = report.category
        item["GSI4SK"] = f"{report.venue_id}#{report.created_at.isoformat()}"
        self._table.put_item(
            Item={
                "PK": f"REPORT#{report.report_id}",
                "SK": "METADATA",
                **item,
            },
        )
        return report

    def _query_all(self, **query_parameters: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        response = self._table.query(**query_parameters)
        items.extend(response.get("Items", []))
        while response.get("LastEvaluatedKey"):
            response = self._table.query(
                **query_parameters,
                ExclusiveStartKey=response["LastEvaluatedKey"],
            )
            items.extend(response.get("Items", []))
        return items

    def _serialize_item(self, item: dict[str, Any]) -> dict[str, Any]:
        return {key: self._serializer.serialize(value) for key, value in item.items()}

    @staticmethod
    def _idempotency_pk(user_id: str, idempotency_key: str) -> str:
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        return f"IDEMPOTENCY#{user_id}#{digest}"

    @staticmethod
    def _serialize(report: Report) -> dict[str, Any]:
        return {
            "report_id": report.report_id,
            "venue_id": report.venue_id,
            "report_type": str(report.report_type),
            "status": str(report.status),
            "public_description": report.public_description,
            "category": report.normalised_attributes.category,
            "canonical_description_en": report.normalised_attributes.canonical_description_en,
            "approximate_colour": report.normalised_attributes.approximate_colour,
            "brand": report.normalised_attributes.brand,
            "distinctive_features": list(report.normalised_attributes.distinctive_features),
            "uncertainties": list(report.normalised_attributes.uncertainties),
            "private_attributes": report.private_attributes,
            "location_zone": report.location_zone,
            "reported_time_range": report.reported_time_range,
            "image_object_keys": list(report.image_object_keys),
            "created_by": report.created_by,
            "matching_metadata": report.matching_metadata,
            "created_at": report.created_at.isoformat(),
            "updated_at": report.updated_at.isoformat(),
        }

    @staticmethod
    def _deserialize(item: dict[str, Any]) -> Report:
        report_type = ReportType(item["report_type"])
        if report_type == ReportType.LOST:
            status = LostReportStatus(item["status"])
        else:
            status = FoundReportStatus(item["status"])
        normalised = NormalisedAttributes(
            category=item["category"],
            canonical_description_en=item.get(
                "canonical_description_en", item["public_description"]
            ),
            approximate_colour=item.get("approximate_colour"),
            brand=item.get("brand"),
            distinctive_features=tuple(item.get("distinctive_features", [])),
            location_hint=item.get("location_zone"),
            uncertainties=tuple(item.get("uncertainties", [])),
        )
        from datetime import datetime

        return Report(
            report_id=item["report_id"],
            venue_id=item["venue_id"],
            report_type=report_type,
            public_description=item["public_description"],
            normalised_attributes=normalised,
            private_attributes=dict(item.get("private_attributes", {})),
            created_by=item["created_by"],
            status=status,
            location_zone=item.get("location_zone"),
            reported_time_range=item.get("reported_time_range"),
            image_object_keys=tuple(item.get("image_object_keys", [])),
            matching_metadata=dict(item.get("matching_metadata", {})),
            created_at=datetime.fromisoformat(item["created_at"]),
            updated_at=datetime.fromisoformat(item["updated_at"]),
        )
