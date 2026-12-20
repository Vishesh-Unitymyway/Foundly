import logging
from datetime import UTC, datetime
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.core.exceptions import (
    ClaimConflictError,
    ClaimNotFoundError,
    CustodyNotConfirmedError,
    HandoverExpiredError,
    HandoverInvalidError,
    HandoverLimitError,
)
from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.entities.match import Match
from app.domain.enums import ClaimStatus, FoundReportStatus, LostReportStatus, MatchStatus

logger = logging.getLogger(__name__)

ELIGIBLE_CLAIM_STATUSES = {
    ClaimStatus.SUBMITTED,
    ClaimStatus.UNDER_REVIEW,
    ClaimStatus.DISPUTED,
    ClaimStatus.NEEDS_INFORMATION,
}
TERMINAL_CLAIM_STATUSES = {ClaimStatus.APPROVED, ClaimStatus.REJECTED, ClaimStatus.WITHDRAWN}
MAX_ACTIVE_CLAIMS_PER_REPORT = 98


class DynamoDbClaimRepository:
    def __init__(
        self,
        claims_table_name: str,
        reports_table_name: str,
        region_name: str | None = None,
        matches_table_name: str | None = None,
    ) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(claims_table_name)
        self._reports_table = dynamodb.Table(reports_table_name)
        self._matches_table = dynamodb.Table(matches_table_name) if matches_table_name else None
        self._client = boto3.client("dynamodb", region_name=region_name)
        self._serializer = TypeSerializer()

    def create_claim(self, claim: Claim) -> Claim:
        return self._create_claim(claim)

    def create_claim_with_match(self, claim: Claim, match: Match) -> bool:
        if self._matches_table is None:
            raise RuntimeError("MATCHES_TABLE_NAME is required for matched claim creation")
        if (
            match.match_status != MatchStatus.SUGGESTED
            or match.lost_report_id != claim.lost_report_id
            or match.found_report_id != claim.found_report_id
        ):
            raise ClaimConflictError
        self._create_claim(claim, match)
        return True

    def _create_claim(self, claim: Claim, match: Match | None = None) -> Claim:
        item = self._serialize_claim(claim)
        report_key = {"PK": f"REPORT#{claim.found_report_id}", "SK": "METADATA"}
        actions = [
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
                    "Item": self._serialize_item(self._serialize_claim_locator(item)),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
            {
                "Update": {
                    "TableName": self._table.name,
                    "Key": self._serialize_item(
                        {
                            "PK": f"REPORT#{claim.found_report_id}",
                            "SK": "CLAIM_COUNTER",
                        }
                    ),
                    "UpdateExpression": (
                        "SET claim_count = if_not_exists(claim_count, :zero) + :one"
                    ),
                    "ConditionExpression": (
                        "attribute_not_exists(claim_count) OR claim_count < :maximum"
                    ),
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":zero": 0,
                            ":one": 1,
                            ":maximum": MAX_ACTIVE_CLAIMS_PER_REPORT,
                        }
                    ),
                }
            },
            {
                "ConditionCheck": {
                    "TableName": self._reports_table.name,
                    "Key": self._serialize_item(report_key),
                    "ConditionExpression": (
                        "report_type = :found AND #status IN (:reported, :in_custody)"
                    ),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":found": "FOUND",
                            ":reported": FoundReportStatus.REPORTED,
                            ":in_custody": FoundReportStatus.IN_CUSTODY,
                        }
                    ),
                }
            },
        ]
        if match is not None:
            actions.extend(self._match_claim_actions(match))
        try:
            self._client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            if self._is_transaction_conflict(error):
                raise ClaimConflictError from error
            raise
        return claim

    def _match_claim_actions(self, match: Match) -> list[dict[str, Any]]:
        if self._matches_table is None:
            raise RuntimeError("MATCHES_TABLE_NAME is required for matched claim creation")
        history = [*match.status_history, MatchStatus.CLAIMED.value]
        actions = []
        for report_id in (match.lost_report_id, match.found_report_id):
            actions.append(
                {
                    "Update": {
                        "TableName": self._matches_table.name,
                        "Key": self._serialize_item(
                            {
                                "PK": f"REPORT#{report_id}",
                                "SK": f"MATCH#{match.score:012.6f}#{match.match_id}",
                            }
                        ),
                        "UpdateExpression": (
                            "SET match_status = :next_status, status_history = :history"
                        ),
                        "ConditionExpression": "match_status = :expected_status",
                        "ExpressionAttributeValues": self._serialize_item(
                            {
                                ":next_status": MatchStatus.CLAIMED,
                                ":history": history,
                                ":expected_status": MatchStatus.SUGGESTED,
                            }
                        ),
                    }
                }
            )
        return actions

    def get_claim(self, claim_id: str) -> Claim | None:
        locator = self._consistent_get(f"CLAIM#{claim_id}", "LOOKUP")
        if locator is None:
            return None
        item = self._consistent_get(locator["claim_pk"], locator["claim_sk"])
        return self._deserialize_claim(item) if item else None

    def list_for_found_report(self, found_report_id: str) -> list[Claim]:
        items = self._query_all(
            KeyConditionExpression=Key("PK").eq(f"REPORT#{found_report_id}")
            & Key("SK").begins_with("CLAIM#"),
            ConsistentRead=True,
            ScanIndexForward=True,
        )
        return [self._deserialize_claim(item) for item in items]

    def list_by_claimant(self, claimant_user_id: str) -> list[Claim]:
        items = self._query_all(
            IndexName="GSI2",
            KeyConditionExpression=Key("GSI2PK").eq(f"CLAIMANT#{claimant_user_id}"),
            ScanIndexForward=False,
        )
        return [self._deserialize_claim(item) for item in items]

    def list_for_venue(self, venue_id: str) -> list[Claim]:
        items = self._query_all(
            IndexName="GSI5",
            KeyConditionExpression=Key("GSI5PK").eq(f"VENUE#{venue_id}"),
            ScanIndexForward=False,
        )
        return [self._deserialize_claim(item) for item in items]

    def approve_claim_atomically(
        self,
        claim: Claim,
        expected_status: ClaimStatus,
    ) -> Claim:
        selected = self.get_claim(claim.claim_id)
        if selected is None:
            raise ClaimNotFoundError
        if selected.claim_status != expected_status:
            raise ClaimConflictError

        report = self._reports_table.get_item(
            Key={"PK": f"REPORT#{claim.found_report_id}", "SK": "METADATA"},
            ConsistentRead=True,
        ).get("Item")
        if report is None:
            raise ClaimNotFoundError
        if report.get("status") != FoundReportStatus.IN_CUSTODY:
            raise CustodyNotConfirmedError

        report_claims = self.list_for_found_report(claim.found_report_id)
        eligible = [item for item in report_claims if item.claim_status in ELIGIBLE_CLAIM_STATUSES]
        if selected.claim_id not in {item.claim_id for item in eligible}:
            raise ClaimConflictError
        if len(eligible) > MAX_ACTIVE_CLAIMS_PER_REPORT:
            raise ClaimConflictError

        items_by_id = {item.claim_id: self._serialize_claim(item) for item in report_claims}
        now = claim.updated_at.isoformat()
        transact_items = [
            self._claim_update_action(
                items_by_id[claim.claim_id],
                claim,
                expected_status,
            )
        ]
        for other in eligible:
            if other.claim_id == claim.claim_id:
                continue
            other_item = items_by_id[other.claim_id]
            transact_items.append(self._claim_reject_action(other_item, claim.reviewed_by, now))

        transact_items.append(
            {
                "Update": {
                    "TableName": self._reports_table.name,
                    "Key": self._serialize_item({"PK": report["PK"], "SK": report["SK"]}),
                    "UpdateExpression": (
                        "SET #status = :reserved, GSI2PK = :reserved_index, updated_at = :now"
                    ),
                    "ConditionExpression": (
                        "#status = :in_custody AND report_type = :found "
                        "AND updated_at = :expected_updated_at"
                    ),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":reserved": FoundReportStatus.RESERVED,
                            ":reserved_index": "FOUND#RESERVED",
                            ":now": now,
                            ":in_custody": FoundReportStatus.IN_CUSTODY,
                            ":found": "FOUND",
                            ":expected_updated_at": report["updated_at"],
                        }
                    ),
                }
            }
        )
        transact_items.append(
            {
                "Update": {
                    "TableName": self._table.name,
                    "Key": self._serialize_item(
                        {
                            "PK": f"REPORT#{claim.found_report_id}",
                            "SK": "CLAIM_COUNTER",
                        }
                    ),
                    "UpdateExpression": "SET claim_count = claim_count - :count",
                    "ConditionExpression": "claim_count = :count",
                    "ExpressionAttributeValues": self._serialize_item({":count": len(eligible)}),
                }
            }
        )
        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as error:
            if self._is_transaction_conflict(error):
                raise self._approval_conflict(claim.found_report_id) from error
            raise
        return claim

    def update_claim(self, claim: Claim, expected_status: ClaimStatus) -> Claim:
        if claim.claim_status == ClaimStatus.APPROVED:
            raise ClaimConflictError
        current = self.get_claim(claim.claim_id)
        if current is None:
            raise ClaimNotFoundError
        if current.claim_status != expected_status:
            raise ClaimConflictError
        actions: list[dict[str, Any]] = [
            self._claim_update_action(
                self._serialize_claim(current),
                claim,
                expected_status,
            )
        ]
        if current.claim_status in ELIGIBLE_CLAIM_STATUSES and (
            claim.claim_status in TERMINAL_CLAIM_STATUSES
        ):
            actions.append(self._counter_decrement_action(claim.found_report_id, 1))
        try:
            self._client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            if self._is_transaction_conflict(error):
                raise ClaimConflictError from error
            raise
        return claim

    def add_handover_session(self, session: HandoverSession) -> HandoverSession:
        now = datetime.now(UTC).isoformat()
        session_item = self._serialize_session(session)
        lock_key = {
            "PK": f"REPORT#{session.found_report_id}",
            "SK": "HANDOVER_ACTIVE",
        }
        lock_item = {
            **lock_key,
            "session_id": session.session_id,
            "expires_at": session.expires_at.isoformat(),
        }
        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self._table.name,
                            "Item": self._serialize_item(session_item),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self._table.name,
                            "Item": self._serialize_item(lock_item),
                            "ConditionExpression": (
                                "attribute_not_exists(PK) OR expires_at <= :now"
                            ),
                            "ExpressionAttributeValues": self._serialize_item({":now": now}),
                        }
                    },
                    {
                        "ConditionCheck": {
                            "TableName": self._reports_table.name,
                            "Key": self._serialize_item(
                                {"PK": f"REPORT#{session.found_report_id}", "SK": "METADATA"}
                            ),
                            "ConditionExpression": "#status = :reserved AND venue_id = :venue",
                            "ExpressionAttributeNames": {"#status": "status"},
                            "ExpressionAttributeValues": self._serialize_item(
                                {
                                    ":reserved": FoundReportStatus.RESERVED,
                                    ":venue": session.venue_id,
                                }
                            ),
                        }
                    },
                    {
                        "ConditionCheck": {
                            "TableName": self._table.name,
                            "Key": self._serialize_item(
                                {
                                    "PK": f"REPORT#{session.found_report_id}",
                                    "SK": self._claim_sort_key_for_claim_id(
                                        session.found_report_id,
                                        session.claim_id,
                                    ),
                                }
                            ),
                            "ConditionExpression": (
                                "claim_status = :approved AND found_report_id = :report"
                            ),
                            "ExpressionAttributeValues": self._serialize_item(
                                {
                                    ":approved": ClaimStatus.APPROVED,
                                    ":report": session.found_report_id,
                                }
                            ),
                        }
                    },
                ]
            )
        except ClientError as error:
            if self._is_transaction_conflict(error):
                raise ClaimConflictError from error
            raise
        return session

    def get_handover_session(self, session_id: str) -> HandoverSession | None:
        item = self._consistent_get(f"SESSION#{session_id}", "METADATA")
        return self._deserialize_session(item) if item else None

    def list_handover_sessions_for_report(
        self,
        found_report_id: str,
    ) -> list[HandoverSession]:
        items = self._query_all(
            IndexName="GSI4",
            KeyConditionExpression=Key("GSI4PK").eq(f"REPORT#{found_report_id}"),
            ScanIndexForward=False,
        )
        return [self._deserialize_session(item) for item in items]

    def update_handover_session(self, session: HandoverSession) -> HandoverSession:
        current = self.get_handover_session(session.session_id)
        if (
            current is None
            or current.completed
            or session.completed
            or session.attempt_count != current.attempt_count
            or session.expires_at > current.expires_at
        ):
            raise HandoverInvalidError
        try:
            self._table.update_item(
                Key=self._session_key(session),
                UpdateExpression="SET expires_at = :expires_at",
                ConditionExpression=(
                    "completed = :false AND attempt_count = :expected_attempts "
                    "AND expires_at = :expected_expires_at AND :expires_at <= expires_at"
                ),
                ExpressionAttributeValues={
                    ":false": False,
                    ":expires_at": session.expires_at.isoformat(),
                    ":expected_attempts": current.attempt_count,
                    ":expected_expires_at": current.expires_at.isoformat(),
                },
            )
        except ClientError as error:
            if self._is_conditional_conflict(error):
                raise HandoverInvalidError from error
            raise
        return session

    def increment_handover_attempts(
        self,
        session_id: str,
        now: datetime,
    ) -> HandoverSession:
        session = self.get_handover_session(session_id)
        if session is None:
            raise HandoverInvalidError
        now_string = now.isoformat()
        try:
            self._table.update_item(
                Key=self._session_key(session),
                UpdateExpression=("SET attempt_count = if_not_exists(attempt_count, :zero) + :one"),
                ConditionExpression=(
                    "completed = :false AND attempt_count < :maximum AND expires_at > :now"
                ),
                ExpressionAttributeValues={
                    ":zero": 0,
                    ":one": 1,
                    ":false": False,
                    ":maximum": 5,
                    ":now": now_string,
                },
            )
        except ClientError as error:
            if self._is_conditional_conflict(error):
                self._raise_handover_state_error(session_id, now)
            raise
        session = self.get_handover_session(session_id)
        if session is None:
            raise HandoverInvalidError
        return session

    def complete_handover_atomically(
        self,
        session: HandoverSession,
        completed_by: str,
        now: datetime,
    ) -> HandoverSession:
        now_string = now.isoformat()
        report = self._reports_table.get_item(
            Key={"PK": f"REPORT#{session.found_report_id}", "SK": "METADATA"},
            ConsistentRead=True,
        ).get("Item")
        if report is None:
            raise ClaimNotFoundError
        completed = HandoverSession(
            found_report_id=session.found_report_id,
            claim_id=session.claim_id,
            venue_id=session.venue_id,
            code_hash=session.code_hash,
            expires_at=session.expires_at,
            session_id=session.session_id,
            completed=True,
            completed_at=now,
            completed_by=completed_by,
            attempt_count=session.attempt_count,
        )
        claim = self.get_claim(session.claim_id)
        if claim is None:
            raise ClaimNotFoundError
        lost_report = (
            self._reports_table.get_item(
                Key={"PK": f"REPORT#{claim.lost_report_id}", "SK": "METADATA"},
                ConsistentRead=True,
            ).get("Item")
            if claim.lost_report_id
            else None
        )
        if claim.lost_report_id and lost_report is None:
            raise ClaimNotFoundError
        if lost_report is not None and lost_report.get("status") != LostReportStatus.ACTIVE:
            raise ClaimConflictError
        try:
            transact_items = [
                {
                    "Update": {
                        "TableName": self._table.name,
                        "Key": self._serialize_item(self._session_key(session)),
                        "UpdateExpression": (
                            "SET completed = :true, completed_at = :now, completed_by = :actor"
                        ),
                        "ConditionExpression": (
                            "completed = :false AND attempt_count = :attempts "
                            "AND attempt_count < :maximum AND expires_at > :now"
                        ),
                        "ExpressionAttributeValues": self._serialize_item(
                            {
                                ":true": True,
                                ":false": False,
                                ":now": now_string,
                                ":actor": completed_by,
                                ":attempts": session.attempt_count,
                                ":maximum": 5,
                            }
                        ),
                    }
                },
                {
                    "Update": {
                        "TableName": self._reports_table.name,
                        "Key": self._serialize_item({"PK": report["PK"], "SK": report["SK"]}),
                        "UpdateExpression": (
                            "SET #status = :returned, GSI2PK = :returned_index, updated_at = :now"
                        ),
                        "ConditionExpression": (
                            "#status = :reserved AND report_type = :found "
                            "AND venue_id = :venue AND updated_at = :expected_updated_at"
                        ),
                        "ExpressionAttributeNames": {"#status": "status"},
                        "ExpressionAttributeValues": self._serialize_item(
                            {
                                ":returned": FoundReportStatus.RETURNED,
                                ":returned_index": "FOUND#RETURNED",
                                ":now": now_string,
                                ":reserved": FoundReportStatus.RESERVED,
                                ":found": "FOUND",
                                ":venue": session.venue_id,
                                ":expected_updated_at": report["updated_at"],
                            }
                        ),
                    }
                },
                {
                    "Delete": {
                        "TableName": self._table.name,
                        "Key": self._serialize_item(
                            {
                                "PK": f"REPORT#{session.found_report_id}",
                                "SK": "HANDOVER_ACTIVE",
                            }
                        ),
                        "ConditionExpression": "session_id = :session",
                        "ExpressionAttributeValues": self._serialize_item(
                            {":session": session.session_id}
                        ),
                    }
                },
            ]
            if lost_report is not None:
                transact_items.append(
                    {
                        "Update": {
                            "TableName": self._reports_table.name,
                            "Key": self._serialize_item(
                                {"PK": lost_report["PK"], "SK": lost_report["SK"]}
                            ),
                            "UpdateExpression": (
                                "SET #status = :resolved, GSI2PK = :resolved_index, "
                                "updated_at = :now"
                            ),
                            "ConditionExpression": (
                                "#status = :active AND report_type = :lost "
                                "AND organization_id = :organization_id "
                                "AND updated_at = :expected_updated_at"
                            ),
                            "ExpressionAttributeNames": {"#status": "status"},
                            "ExpressionAttributeValues": self._serialize_item(
                                {
                                    ":resolved": LostReportStatus.RESOLVED,
                                    ":resolved_index": "LOST#RESOLVED",
                                    ":now": now_string,
                                    ":active": LostReportStatus.ACTIVE,
                                    ":lost": "LOST",
                                    ":organization_id": report.get("organization_id"),
                                    ":expected_updated_at": lost_report["updated_at"],
                                }
                            ),
                        }
                    }
                )
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as error:
            if self._is_transaction_conflict(error):
                self._raise_handover_state_error(
                    session.session_id,
                    now,
                    require_reserved_report=True,
                )
            raise
        return completed

    def _claim_update_action(
        self,
        current_item: dict[str, Any],
        claim: Claim,
        expected_status: ClaimStatus,
    ) -> dict[str, Any]:
        return {
            "Update": {
                "TableName": self._table.name,
                "Key": self._serialize_item({"PK": current_item["PK"], "SK": current_item["SK"]}),
                "UpdateExpression": (
                    "SET claim_status = :new_status, reviewed_by = :reviewed_by, "
                    "reviewer_notes = :reviewer_notes, updated_at = :updated_at"
                ),
                "ConditionExpression": (
                    "claim_status = :expected_status AND updated_at = :expected_updated_at"
                ),
                "ExpressionAttributeValues": self._serialize_item(
                    {
                        ":new_status": claim.claim_status,
                        ":reviewed_by": claim.reviewed_by,
                        ":reviewer_notes": claim.reviewer_notes,
                        ":updated_at": claim.updated_at.isoformat(),
                        ":expected_status": expected_status,
                        ":expected_updated_at": current_item["updated_at"],
                    }
                ),
            }
        }

    def _claim_reject_action(
        self,
        current_item: dict[str, Any],
        reviewer_id: str | None,
        updated_at: str,
    ) -> dict[str, Any]:
        return {
            "Update": {
                "TableName": self._table.name,
                "Key": self._serialize_item({"PK": current_item["PK"], "SK": current_item["SK"]}),
                "UpdateExpression": (
                    "SET claim_status = :rejected, reviewed_by = :reviewer, "
                    "reviewer_notes = :notes, updated_at = :updated_at"
                ),
                "ConditionExpression": (
                    "claim_status = :previous_status AND updated_at = :previous_updated_at"
                ),
                "ExpressionAttributeValues": self._serialize_item(
                    {
                        ":rejected": ClaimStatus.REJECTED,
                        ":reviewer": reviewer_id,
                        ":notes": "Rejected because another claimant was approved.",
                        ":updated_at": updated_at,
                        ":previous_status": current_item["claim_status"],
                        ":previous_updated_at": current_item["updated_at"],
                    }
                ),
            }
        }

    def _counter_decrement_action(self, found_report_id: str, amount: int) -> dict[str, Any]:
        return {
            "Update": {
                "TableName": self._table.name,
                "Key": self._serialize_item(
                    {"PK": f"REPORT#{found_report_id}", "SK": "CLAIM_COUNTER"}
                ),
                "UpdateExpression": (
                    "SET claim_count = if_not_exists(claim_count, :amount) - :amount"
                ),
                "ConditionExpression": (
                    "attribute_not_exists(claim_count) OR claim_count >= :amount"
                ),
                "ExpressionAttributeValues": self._serialize_item({":amount": amount}),
            }
        }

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

    def _consistent_get(self, partition_key: str, sort_key: str) -> dict[str, Any] | None:
        return self._table.get_item(
            Key={"PK": partition_key, "SK": sort_key},
            ConsistentRead=True,
        ).get("Item")

    def _approval_conflict(self, found_report_id: str) -> Exception:
        report = self._reports_table.get_item(
            Key={"PK": f"REPORT#{found_report_id}", "SK": "METADATA"},
            ConsistentRead=True,
        ).get("Item")
        if report is None:
            return ClaimNotFoundError
        if report.get("status") != FoundReportStatus.IN_CUSTODY:
            return CustodyNotConfirmedError
        return ClaimConflictError

    def _raise_handover_state_error(
        self,
        session_id: str,
        now: datetime,
        require_reserved_report: bool = False,
    ) -> None:
        session = self.get_handover_session(session_id)
        if session is None or session.completed:
            raise HandoverInvalidError
        if session.expires_at <= now:
            raise HandoverExpiredError
        if session.attempt_count >= 5:
            raise HandoverLimitError
        if require_reserved_report:
            report = self._reports_table.get_item(
                Key={"PK": f"REPORT#{session.found_report_id}", "SK": "METADATA"},
                ConsistentRead=True,
            ).get("Item")
            if report is None:
                raise ClaimNotFoundError
            if report.get("status") != FoundReportStatus.RESERVED:
                raise ClaimConflictError
        raise HandoverInvalidError

    @staticmethod
    def _is_transaction_conflict(error: ClientError) -> bool:
        return error.response.get("Error", {}).get("Code") in {
            "ConditionalCheckFailedException",
            "TransactionCanceledException",
        }

    @staticmethod
    def _is_conditional_conflict(error: ClientError) -> bool:
        return error.response.get("Error", {}).get("Code") in {
            "ConditionalCheckFailedException",
            "TransactionCanceledException",
        }

    def _claim_sort_key_for_claim_id(self, found_report_id: str, claim_id: str) -> str:
        claim = next(
            (
                item
                for item in self.list_for_found_report(found_report_id)
                if item.claim_id == claim_id
            ),
            None,
        )
        if claim is None:
            raise ClaimNotFoundError
        return f"CLAIM#{claim.created_at.isoformat()}#{claim.claim_id}"

    @staticmethod
    def _session_key(session: HandoverSession) -> dict[str, str]:
        return {"PK": f"SESSION#{session.session_id}", "SK": "METADATA"}

    @staticmethod
    def _serialize_claim(claim: Claim) -> dict[str, Any]:
        item: dict[str, Any] = {
            "PK": f"REPORT#{claim.found_report_id}",
            "SK": f"CLAIM#{claim.created_at.isoformat()}#{claim.claim_id}",
            "entity_type": "CLAIM",
            "claim_id": claim.claim_id,
            "found_report_id": claim.found_report_id,
            "lost_report_id": claim.lost_report_id,
            "claimant_user_id": claim.claimant_user_id,
            "responses_to_private_questions": claim.responses_to_private_questions,
            "supporting_evidence_keys": list(claim.supporting_evidence_keys),
            "claim_status": claim.claim_status,
            "reviewed_by": claim.reviewed_by,
            "reviewer_notes": claim.reviewer_notes,
            "created_at": claim.created_at.isoformat(),
            "updated_at": claim.updated_at.isoformat(),
            "GSI2PK": f"CLAIMANT#{claim.claimant_user_id}",
            "GSI2SK": f"{claim.created_at.isoformat()}#{claim.claim_id}",
        }
        if claim.venue_id:
            item["venue_id"] = claim.venue_id
            item["GSI5PK"] = f"VENUE#{claim.venue_id}"
            item["GSI5SK"] = f"{claim.created_at.isoformat()}#{claim.claim_id}"
        return item

    @staticmethod
    def _serialize_claim_locator(claim_item: dict[str, Any]) -> dict[str, Any]:
        return {
            "PK": f"CLAIM#{claim_item['claim_id']}",
            "SK": "LOOKUP",
            "entity_type": "CLAIM_LOOKUP",
            "claim_pk": claim_item["PK"],
            "claim_sk": claim_item["SK"],
        }

    @staticmethod
    def _serialize_session(session: HandoverSession) -> dict[str, Any]:
        created_at = session.expires_at.isoformat()
        return {
            "PK": f"SESSION#{session.session_id}",
            "SK": "METADATA",
            "entity_type": "HANDOVER_SESSION",
            "session_id": session.session_id,
            "found_report_id": session.found_report_id,
            "claim_id": session.claim_id,
            "venue_id": session.venue_id,
            "code_hash": session.code_hash,
            "expires_at": session.expires_at.isoformat(),
            "completed": session.completed,
            "completed_at": session.completed_at.isoformat() if session.completed_at else None,
            "completed_by": session.completed_by,
            "attempt_count": session.attempt_count,
            "GSI4PK": f"REPORT#{session.found_report_id}",
            "GSI4SK": f"SESSION#{created_at}#{session.session_id}",
        }

    @staticmethod
    def _deserialize_claim(item: dict[str, Any]) -> Claim:
        return Claim(
            found_report_id=item["found_report_id"],
            claimant_user_id=item["claimant_user_id"],
            responses_to_private_questions=dict(item.get("responses_to_private_questions", {})),
            venue_id=item.get("venue_id"),
            lost_report_id=item.get("lost_report_id"),
            claim_id=item["claim_id"],
            supporting_evidence_keys=tuple(item.get("supporting_evidence_keys", [])),
            claim_status=ClaimStatus(item["claim_status"]),
            reviewed_by=item.get("reviewed_by"),
            reviewer_notes=item.get("reviewer_notes"),
            created_at=datetime.fromisoformat(item["created_at"]),
            updated_at=datetime.fromisoformat(item["updated_at"]),
        )

    @staticmethod
    def _deserialize_session(item: dict[str, Any]) -> HandoverSession:
        return HandoverSession(
            found_report_id=item["found_report_id"],
            claim_id=item["claim_id"],
            venue_id=item["venue_id"],
            code_hash=item["code_hash"],
            expires_at=datetime.fromisoformat(item["expires_at"]),
            session_id=item["session_id"],
            completed=item["completed"],
            completed_at=(
                datetime.fromisoformat(item["completed_at"]) if item.get("completed_at") else None
            ),
            completed_by=item.get("completed_by"),
            attempt_count=int(item.get("attempt_count", 0)),
        )

    def _serialize_item(self, item: dict[str, Any]) -> dict[str, Any]:
        serialized = {}
        for key, value in item.items():
            if isinstance(value, (ClaimStatus, FoundReportStatus, LostReportStatus, MatchStatus)):
                value = str(value)
            serialized[key] = self._serializer.serialize(value)
        return serialized
