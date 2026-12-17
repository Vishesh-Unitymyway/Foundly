from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from app.domain.entities.match import Match
from app.domain.enums import MatchStatus


class DynamoDbMatchRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(table_name)

    def replace_for_report(self, report_id: str, matches: list[Match]) -> list[Match]:
        existing_items = self._query_items(report_id)
        delete_keys: set[tuple[str, str]] = set()
        for item in existing_items:
            lost_report_id = item["lost_report_id"]
            found_report_id = item["found_report_id"]
            match_id = item["match_id"]
            score = float(item["score"])
            delete_keys.add(self._key(lost_report_id, score, match_id))
            delete_keys.add(self._key(found_report_id, score, match_id))

        with self._table.batch_writer() as batch:
            for partition_key, sort_key in delete_keys:
                batch.delete_item(Key={"PK": partition_key, "SK": sort_key})
            for match in matches:
                item = self._serialize(match)
                batch.put_item(Item=item)
                batch.put_item(
                    Item={
                        **item,
                        "PK": f"REPORT#{match.found_report_id}",
                        "SK": self._key(match.found_report_id, match.score, match.match_id)[1],
                    }
                )
        return sorted(matches, key=lambda match: match.score, reverse=True)

    def list_for_report(self, report_id: str) -> list[Match]:
        return sorted(
            (self._deserialize(item) for item in self._query_items(report_id)),
            key=lambda match: match.score,
            reverse=True,
        )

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
            created_at=datetime.fromisoformat(item["created_at"]),
        )
