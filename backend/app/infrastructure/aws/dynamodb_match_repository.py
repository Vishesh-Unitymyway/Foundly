from dataclasses import replace
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.core.exceptions import MatchConflictError
from app.domain.entities.match import Match
from app.domain.enums import MatchStatus


class DynamoDbMatchRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(table_name)
        self._client = boto3.client("dynamodb", region_name=region_name)
        self._serializer = TypeSerializer()

    def replace_for_report(self, report_id: str, matches: list[Match]) -> list[Match]:
        existing_items = self._query_items(report_id)
        existing_by_id = {}
        for item in existing_items:
            existing_by_id[item["match_id"]] = self._deserialize(item)

        with self._table.batch_writer() as batch:
            for match in matches:
                existing = existing_by_id.get(match.match_id)
                current = (
                    replace(
                        match,
                        match_status=existing.match_status,
                        status_history=existing.status_history,
                        created_at=existing.created_at,
                    )
                    if existing
                    else match
                )
                item = self._serialize(current)
                batch.put_item(Item=item)
                batch.put_item(
                    Item={
                        **item,
                        "PK": f"REPORT#{current.found_report_id}",
                        "SK": self._key(
                            current.found_report_id,
                            current.score,
                            current.match_id,
                        )[1],
                    }
                )
        return sorted(matches, key=lambda match: match.score, reverse=True)

    def list_for_report(self, report_id: str) -> list[Match]:
        return sorted(
            (self._deserialize(item) for item in self._query_items(report_id)),
            key=lambda match: match.score,
            reverse=True,
        )

    def update_status_for_report(
        self,
        report_id: str,
        match_id: str,
        status: MatchStatus,
    ) -> Match:
        match = next(
            (item for item in self.list_for_report(report_id) if item.match_id == match_id),
            None,
        )
        if match is None:
            raise MatchConflictError
        if match.match_status == status:
            return match
        next_history = [*match.status_history, status.value]
        actions = [
            {
                "Update": {
                    "TableName": self._table.name,
                    "Key": self._serialize_item(
                        {
                            "PK": f"REPORT#{related_report_id}",
                            "SK": self._key(related_report_id, match.score, match.match_id)[1],
                        }
                    ),
                    "UpdateExpression": (
                        "SET match_status = :next_status, status_history = :history"
                    ),
                    "ConditionExpression": "match_status = :expected_status",
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":next_status": status,
                            ":history": next_history,
                            ":expected_status": match.match_status,
                        }
                    ),
                }
            }
            for related_report_id in (match.lost_report_id, match.found_report_id)
        ]
        try:
            self._client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in {
                "ConditionalCheckFailedException",
                "TransactionCanceledException",
            }:
                raise MatchConflictError from error
            raise
        return replace(match, match_status=status, status_history=tuple(next_history))

    def _query_items(self, report_id: str) -> list[dict]:
        items = []
        query = {
            "KeyConditionExpression": Key("PK").eq(f"REPORT#{report_id}"),
            "ConsistentRead": True,
            "ScanIndexForward": False,
        }
        response = self._table.query(**query)
        items.extend(response.get("Items", []))
        while response.get("LastEvaluatedKey"):
            response = self._table.query(
                **query,
                ExclusiveStartKey=response["LastEvaluatedKey"],
            )
            items.extend(response.get("Items", []))
        return items

    def _serialize(self, match: Match) -> dict:
        return {
            "PK": f"REPORT#{match.lost_report_id}",
            "SK": self._key(match.lost_report_id, match.score, match.match_id)[1],
            "match_id": match.match_id,
            "lost_report_id": match.lost_report_id,
            "found_report_id": match.found_report_id,
            "score": Decimal(str(match.score)),
            "score_breakdown": {
                key: Decimal(str(value)) for key, value in match.score_breakdown.items()
            },
            "explanation": match.explanation,
            "matching_reasons": list(match.matching_reasons),
            "conflicting_attributes": list(match.conflicting_attributes),
            "missing_information": list(match.missing_information),
            "matching_method": match.matching_method,
            "match_status": str(match.match_status),
            "status_history": list(match.status_history),
            "created_at": match.created_at.isoformat(),
        }

    @staticmethod
    def _key(report_id: str, score: float, match_id: str) -> tuple[str, str]:
        return f"REPORT#{report_id}", f"MATCH#{score:012.6f}#{match_id}"

    @staticmethod
    def _deserialize(item: dict) -> Match:
        from datetime import datetime

        return Match(
            match_id=item["match_id"],
            lost_report_id=item["lost_report_id"],
            found_report_id=item["found_report_id"],
            score=float(item["score"]),
            score_breakdown={key: float(value) for key, value in item["score_breakdown"].items()},
            explanation=item["explanation"],
            matching_reasons=tuple(item["matching_reasons"]),
            conflicting_attributes=tuple(item["conflicting_attributes"]),
            missing_information=tuple(item["missing_information"]),
            matching_method=item["matching_method"],
            match_status=MatchStatus(item["match_status"]),
            status_history=tuple(item.get("status_history", [item["match_status"]])),
            created_at=datetime.fromisoformat(item["created_at"]),
        )

    def _serialize_item(self, item: dict) -> dict:
        return {
            key: self._serializer.serialize(str(value) if isinstance(value, MatchStatus) else value)
            for key, value in item.items()
        }
