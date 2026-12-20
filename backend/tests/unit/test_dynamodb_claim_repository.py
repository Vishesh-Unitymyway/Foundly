from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.core.exceptions import (
    ClaimConflictError,
    HandoverExpiredError,
    HandoverInvalidError,
    HandoverLimitError,
)
from app.domain.entities.claim import Claim
from app.domain.entities.handover import HandoverSession
from app.domain.entities.match import Match
from app.domain.enums import ClaimStatus, MatchStatus
from app.infrastructure.aws.dynamodb_claim_repository import DynamoDbClaimRepository


class FakeTable:
    name = "claims"

    def __init__(self) -> None:
        self.items = {}
        self.queries = []
        self.update_calls = []
        self.raise_update_error = False

    def query(self, **kwargs):
        self.queries.append(kwargs)
        index_name = kwargs.get("IndexName")
        if index_name == "GSI2":
            items = [item for item in self.items.values() if "GSI2PK" in item]
        elif index_name == "GSI4":
            items = [item for item in self.items.values() if "GSI4PK" in item]
        elif index_name == "GSI5":
            items = [item for item in self.items.values() if "GSI5PK" in item]
        else:
            items = [item for item in self.items.values() if item.get("entity_type") == "CLAIM"]
        return {"Items": deepcopy(items)}

    def get_item(self, *, Key, **_kwargs):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": deepcopy(item)} if item else {}

    def update_item(self, *, Key, UpdateExpression, ConditionExpression, ExpressionAttributeValues):
        self.update_calls.append(
            {
                "Key": Key,
                "UpdateExpression": UpdateExpression,
                "ConditionExpression": ConditionExpression,
                "ExpressionAttributeValues": ExpressionAttributeValues,
            }
        )
        if self.raise_update_error:
            raise conditional_error()
        item = self.items[(Key["PK"], Key["SK"])]
        item["attempt_count"] = item.get("attempt_count", 0) + 1


class FakeReportsTable:
    name = "reports"

    def __init__(self, report=None) -> None:
        self.items = {}
        if report is not None:
            self.items[(report["PK"], report["SK"])] = report

    def get_item(self, *, Key, **_kwargs):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": deepcopy(item)} if item else {}


class FakeClient:
    def __init__(self, error=None, on_success=None) -> None:
        self.error = error
        self.on_success = on_success
        self.calls = []

    def transact_write_items(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        if self.on_success:
            self.on_success(kwargs["TransactItems"])


def conditional_error() -> ClientError:
    return ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Conditional operation failed",
            }
        },
        "TransactWriteItems",
    )


def repository(claims=None, reports=None, client=None) -> DynamoDbClaimRepository:
    instance = object.__new__(DynamoDbClaimRepository)
    instance._table = claims or FakeTable()
    instance._reports_table = reports or FakeReportsTable()
    instance._client = client or FakeClient()
    instance._serializer = TypeSerializer()
    instance._matches_table = FakeTable()
    instance._matches_table.name = "matches"
    return instance


def make_claim(
    claim_id: str,
    status: ClaimStatus = ClaimStatus.SUBMITTED,
    found_report_id: str = "found-1",
    claimant_id: str = "claimant-1",
) -> Claim:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return Claim(
        claim_id=claim_id,
        found_report_id=found_report_id,
        claimant_user_id=claimant_id,
        venue_id="campus-main",
        responses_to_private_questions={"serial": "private-value"},
        supporting_evidence_keys=("users/claimant-1/evidence/private.png",),
        claim_status=status,
        created_at=now,
        updated_at=now,
    )


def make_session(
    expires_at: datetime | None = None,
    completed: bool = False,
    attempts: int = 0,
) -> HandoverSession:
    return HandoverSession(
        session_id="session-1",
        found_report_id="found-1",
        claim_id="claim-1",
        venue_id="campus-main",
        code_hash="hashed-otp",
        expires_at=expires_at or datetime.now(UTC) + timedelta(minutes=10),
        completed=completed,
        attempt_count=attempts,
    )


def store_session(table: FakeTable, session: HandoverSession) -> dict:
    item = DynamoDbClaimRepository._serialize_session(session)
    table.items[(item["PK"], item["SK"])] = item
    return item


def store_claim(table: FakeTable, claim: Claim) -> dict:
    item = DynamoDbClaimRepository._serialize_claim(claim)
    table.items[(item["PK"], item["SK"])] = item
    locator = DynamoDbClaimRepository._serialize_claim_locator(item)
    table.items[(locator["PK"], locator["SK"])] = locator
    return item


def store_handover_claim(table: FakeTable) -> None:
    store_claim(
        table,
        replace(make_claim("claim-1", ClaimStatus.APPROVED), lost_report_id="lost-1"),
    )


def handover_reports(found_status: str = "RESERVED") -> FakeReportsTable:
    reports = FakeReportsTable(
        {
            "PK": "REPORT#found-1",
            "SK": "METADATA",
            "report_type": "FOUND",
            "status": found_status,
            "venue_id": "campus-main",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    )
    lost_report = {
        "PK": "REPORT#lost-1",
        "SK": "METADATA",
        "report_type": "LOST",
        "status": "ACTIVE",
        "organization_id": "demo-parul-university",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    reports.items[(lost_report["PK"], lost_report["SK"])] = lost_report
    return reports


def transaction_operation_table_pairs(actions: list[dict]) -> list[tuple[str, str]]:
    return [(operation, entry[operation]["TableName"]) for entry in actions for operation in entry]


def test_claim_deserialization_and_indexes_support_id_report_and_claimant_reads() -> None:
    table = FakeTable()
    claim = make_claim("claim-1")
    store_claim(table, claim)
    repo = repository(claims=table)

    assert repo.get_claim("claim-1") == claim
    assert repo.list_for_found_report("found-1") == [claim]
    assert repo.list_by_claimant("claimant-1") == [claim]
    assert table.queries[0]["ConsistentRead"] is True
    assert table.queries[1]["IndexName"] == "GSI2"


def test_claim_creation_writes_claim_and_strong_id_locator_in_one_transaction() -> None:
    client = FakeClient()
    repo = repository(client=client)

    repo.create_claim(make_claim("claim-1"))

    actions = client.calls[0]["TransactItems"]
    assert transaction_operation_table_pairs(actions) == [
        ("Put", "claims"),
        ("Put", "claims"),
        ("Update", "claims"),
        ("ConditionCheck", "reports"),
    ]
    locator = actions[1]["Put"]
    assert locator["Item"]["PK"]["S"] == "CLAIM#claim-1"
    assert locator["Item"]["SK"]["S"] == "LOOKUP"
    assert locator["Item"]["claim_pk"]["S"] == "REPORT#found-1"
    assert locator["ConditionExpression"] == "attribute_not_exists(PK)"


def test_claim_and_match_status_are_created_atomically() -> None:
    client = FakeClient()
    repo = repository(client=client)
    claim = replace(make_claim("claim-1"), lost_report_id="lost-1")
    match = Match(
        match_id="match-1",
        lost_report_id="lost-1",
        found_report_id="found-1",
        score=0.82,
        score_breakdown={"category": 1.0},
        matching_reasons=("matching category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic",
    )

    assert repo.create_claim_with_match(claim, match) is True

    actions = client.calls[0]["TransactItems"]
    assert transaction_operation_table_pairs(actions) == [
        ("Put", "claims"),
        ("Put", "claims"),
        ("Update", "claims"),
        ("ConditionCheck", "reports"),
        ("Update", "matches"),
        ("Update", "matches"),
    ]
    assert all(
        action["Update"]["ConditionExpression"] == "match_status = :expected_status"
        for action in actions[-2:]
    )
    assert all(
        action["Update"]["ExpressionAttributeValues"][":expected_status"] == {"S": "SUGGESTED"}
        for action in actions[-2:]
    )


def test_claim_and_match_transaction_rejects_an_already_claimed_match() -> None:
    client = FakeClient()
    repo = repository(client=client)
    claim = replace(make_claim("claim-1"), lost_report_id="lost-1")
    match = Match(
        match_id="match-1",
        lost_report_id="lost-1",
        found_report_id="found-1",
        score=0.82,
        score_breakdown={"category": 1.0},
        matching_reasons=("matching category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic",
        match_status=MatchStatus.CLAIMED,
    )

    with pytest.raises(ClaimConflictError):
        repo.create_claim_with_match(claim, match)

    assert client.calls == []


def test_generic_claim_update_cannot_bypass_atomic_approval() -> None:
    repo = repository()
    claim = replace(make_claim("claim-1"), claim_status=ClaimStatus.APPROVED)

    with pytest.raises(ClaimConflictError):
        repo.update_claim(claim, ClaimStatus.UNDER_REVIEW)


def test_organization_listing_queries_only_the_requested_venue_index() -> None:
    table = FakeTable()
    claim = make_claim("claim-1")
    store_claim(table, claim)
    repo = repository(claims=table)

    assert repo.list_for_venue("campus-main") == [claim]
    assert table.queries[-1]["IndexName"] == "GSI5"


def test_approval_is_one_transaction_that_rejects_competing_claims_and_reserves_report() -> None:
    table = FakeTable()
    selected = make_claim("claim-1", ClaimStatus.UNDER_REVIEW)
    other = make_claim("claim-2", ClaimStatus.SUBMITTED, claimant_id="claimant-2")
    store_claim(table, selected)
    store_claim(table, other)
    reports = FakeReportsTable(
        {
            "PK": "REPORT#found-1",
            "SK": "METADATA",
            "report_type": "FOUND",
            "status": "IN_CUSTODY",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    )
    client = FakeClient()
    repo = repository(table, reports, client)
    approved = replace(
        selected,
        claim_status=ClaimStatus.APPROVED,
        reviewed_by="admin-1",
        reviewer_notes="Verified",
        updated_at=datetime(2026, 1, 2, tzinfo=UTC),
    )

    repo.approve_claim_atomically(approved, ClaimStatus.UNDER_REVIEW)

    actions = client.calls[0]["TransactItems"]
    assert len(actions) == 4
    assert transaction_operation_table_pairs(actions) == [
        ("Update", "claims"),
        ("Update", "claims"),
        ("Update", "reports"),
        ("Update", "claims"),
    ]
    assert sum("Update" in action for action in actions) == 4
    report_update = next(
        action["Update"]
        for action in actions
        if action.get("Update", {}).get("TableName") == "reports"
    )
    assert "#status = :in_custody" in report_update["ConditionExpression"]
    assert report_update["ExpressionAttributeValues"][":reserved"]["S"] == "RESERVED"
    counter_update = next(
        action["Update"]
        for action in actions
        if "claim_count" in action.get("Update", {}).get("UpdateExpression", "")
    )
    assert counter_update["ConditionExpression"] == "claim_count = :count"
    assert any(
        "Rejected because another claimant was approved."
        in str(action.get("Update", {}).get("ExpressionAttributeValues", {}))
        for action in actions
    )


def test_claim_update_transaction_uses_only_claims_table_update() -> None:
    table = FakeTable()
    current = make_claim("claim-1", ClaimStatus.SUBMITTED)
    store_claim(table, current)
    client = FakeClient()
    repo = repository(table, client=client)
    updated = replace(current, claim_status=ClaimStatus.UNDER_REVIEW)

    repo.update_claim(updated, ClaimStatus.SUBMITTED)

    assert transaction_operation_table_pairs(client.calls[0]["TransactItems"]) == [
        ("Update", "claims")
    ]


def test_concurrent_claim_approval_cancellation_maps_to_domain_conflict() -> None:
    table = FakeTable()
    claim = make_claim("claim-1", ClaimStatus.UNDER_REVIEW)
    store_claim(table, claim)
    reports = FakeReportsTable(
        {
            "PK": "REPORT#found-1",
            "SK": "METADATA",
            "report_type": "FOUND",
            "status": "IN_CUSTODY",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    )
    repo = repository(table, reports, FakeClient(error=conditional_error()))
    approved = replace(
        claim,
        claim_status=ClaimStatus.APPROVED,
        reviewed_by="admin-1",
        updated_at=datetime(2026, 1, 2, tzinfo=UTC),
    )

    with pytest.raises(ClaimConflictError):
        repo.approve_claim_atomically(approved, ClaimStatus.UNDER_REVIEW)


def test_session_serialization_persists_hash_and_session_indexes() -> None:
    session = make_session()
    item = DynamoDbClaimRepository._serialize_session(session)

    assert item["code_hash"] == "hashed-otp"
    assert "one_time_code" not in item
    assert item["GSI4PK"] == "REPORT#found-1"
    assert "GSI3PK" not in item
    assert DynamoDbClaimRepository._deserialize_session(item) == session


def test_session_creation_uses_conditional_active_lock_and_verified_claim() -> None:
    table = FakeTable()
    claim = make_claim("claim-1", ClaimStatus.APPROVED)
    store_claim(table, claim)
    reports = FakeReportsTable(
        {
            "PK": "REPORT#found-1",
            "SK": "METADATA",
            "status": "RESERVED",
            "venue_id": "campus-main",
        }
    )
    client = FakeClient()
    repo = repository(table, reports, client)

    repo.add_handover_session(make_session())

    actions = client.calls[0]["TransactItems"]
    assert transaction_operation_table_pairs(actions) == [
        ("Put", "claims"),
        ("Put", "claims"),
        ("ConditionCheck", "reports"),
        ("ConditionCheck", "claims"),
    ]
    lock_write = actions[1]["Put"]
    assert "expires_at <= :now" in lock_write["ConditionExpression"]
    assert any("ConditionCheck" in action for action in actions)
    assert "hashed-otp" in str(actions[0]["Put"]["Item"])


def test_duplicate_active_handover_session_is_rejected() -> None:
    table = FakeTable()
    claim = make_claim("claim-1", ClaimStatus.APPROVED)
    store_claim(table, claim)
    reports = FakeReportsTable(
        {
            "PK": "REPORT#found-1",
            "SK": "METADATA",
            "status": "RESERVED",
            "venue_id": "campus-main",
        }
    )
    repo = repository(
        table,
        reports,
        FakeClient(error=conditional_error()),
    )

    with pytest.raises(ClaimConflictError):
        repo.add_handover_session(make_session())


def test_wrong_code_attempt_increment_is_atomic_and_expires_at_is_checked() -> None:
    table = FakeTable()
    session = make_session()
    item = store_session(table, session)
    repo = repository(claims=table)

    updated = repo.increment_handover_attempts(session.session_id, datetime.now(UTC))

    assert updated.attempt_count == 1
    assert item["attempt_count"] == 1
    assert "attempt_count < :maximum" in table.update_calls[0]["ConditionExpression"]
    assert "expires_at > :now" in table.update_calls[0]["ConditionExpression"]


@pytest.mark.parametrize(
    ("session", "now", "error"),
    [
        (
            make_session(expires_at=datetime.now(UTC) - timedelta(seconds=1)),
            datetime.now(UTC),
            HandoverExpiredError,
        ),
        (make_session(attempts=5), datetime.now(UTC), HandoverLimitError),
    ],
)
def test_failed_attempt_condition_maps_expired_and_exhausted_sessions(session, now, error) -> None:
    table = FakeTable()
    store_session(table, session)
    table.raise_update_error = True
    repo = repository(claims=table)

    with pytest.raises(error):
        repo.increment_handover_attempts(session.session_id, now)


def test_handover_completion_transaction_updates_session_report_and_releases_lock() -> None:
    table = FakeTable()
    session = make_session()
    store_session(table, session)
    store_handover_claim(table)
    reports = handover_reports()
    client = FakeClient()
    repo = repository(table, reports, client)

    completed = repo.complete_handover_atomically(session, "admin-1", datetime.now(UTC))

    actions = client.calls[0]["TransactItems"]
    assert completed.completed is True
    assert len(actions) == 4
    assert transaction_operation_table_pairs(actions) == [
        ("Update", "claims"),
        ("Update", "reports"),
        ("Delete", "claims"),
        ("Update", "reports"),
    ]
    assert "attempt_count = :attempts" in actions[0]["Update"]["ConditionExpression"]
    assert "status = :reserved" in actions[1]["Update"]["ConditionExpression"]
    assert actions[2]["Delete"]["ConditionExpression"] == "session_id = :session"


def test_replayed_handover_completion_is_rejected_after_concurrent_completion() -> None:
    table = FakeTable()
    session = make_session()
    item = store_session(table, session)
    store_handover_claim(table)
    reports = handover_reports()

    def complete_on_first_attempt(_actions):
        item["completed"] = True

    client = FakeClient(on_success=complete_on_first_attempt)
    repo = repository(table, reports, client)
    repo.complete_handover_atomically(session, "admin-1", datetime.now(UTC))

    client.error = conditional_error()
    with pytest.raises(HandoverInvalidError):
        repo.complete_handover_atomically(session, "admin-2", datetime.now(UTC))


def test_handover_completion_conflicts_if_report_is_no_longer_reserved() -> None:
    table = FakeTable()
    session = make_session()
    store_session(table, session)
    store_handover_claim(table)
    reports = handover_reports(found_status="RETURNED")
    repo = repository(table, reports, FakeClient(error=conditional_error()))

    with pytest.raises(ClaimConflictError):
        repo.complete_handover_atomically(session, "admin-1", datetime.now(UTC))


def test_generic_session_update_cannot_bypass_atomic_completion() -> None:
    repo = repository()
    session = replace(make_session(), completed=True)

    with pytest.raises(HandoverInvalidError):
        repo.update_handover_session(session)


def test_generic_session_update_cannot_reset_failed_attempts() -> None:
    table = FakeTable()
    session = make_session(attempts=2)
    store_session(table, session)
    repo = repository(claims=table)

    with pytest.raises(HandoverInvalidError):
        repo.update_handover_session(replace(session, attempt_count=0))
