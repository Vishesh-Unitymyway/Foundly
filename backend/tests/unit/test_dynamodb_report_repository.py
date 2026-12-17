from datetime import UTC, datetime
from types import SimpleNamespace

from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.enums import FoundReportStatus, ReportType
from app.infrastructure.aws.dynamodb_report_repository import DynamoDbReportRepository


def report(report_id: str, created_by: str = "member-1") -> Report:
    now = datetime.now(UTC)
    return Report(
        report_id=report_id,
        venue_id="campus-main",
        report_type=ReportType.FOUND,
        public_description="A black backpack found near the library",
        normalised_attributes=NormalisedAttributes(
            category="backpack",
            canonical_description_en="A black backpack found near the library",
            approximate_colour="black",
        ),
        private_attributes={},
        created_by=created_by,
        status=FoundReportStatus.REPORTED,
        created_at=now,
        updated_at=now,
    )


class FakeTable:
    name = "reports"

    def __init__(self) -> None:
        self.meta = SimpleNamespace(client=FakeClient())
        self.put_calls = []
        self.items = {}

    def put_item(self, **kwargs):
        self.put_calls.append(kwargs)

    def get_item(self, *, Key, **_kwargs):
        return {"Item": self.items.get(Key["PK"])}


class FakeClient:
    def __init__(self) -> None:
        self.transaction_calls = []
        self.fail_transactions = False

    def transact_write_items(self, **kwargs):
        self.transaction_calls.append(kwargs)
        if self.fail_transactions:
            raise ClientError(
                {"Error": {"Code": "TransactionCanceledException", "Message": "duplicate"}},
                "TransactWriteItems",
            )


def repository(table: FakeTable) -> DynamoDbReportRepository:
    instance = object.__new__(DynamoDbReportRepository)
    instance._table = table
    instance._serializer = TypeSerializer()
    return instance


def test_update_restores_all_report_query_indexes() -> None:
    table = FakeTable()
    repository(table).update(report("report-1"))

    item = table.put_calls[0]["Item"]
    assert item["GSI1PK"] == "campus-main"
    assert item["GSI1SK"]
    assert item["GSI3PK"] == "member-1"
    assert item["GSI3SK"]


def test_create_writes_report_and_idempotency_record_in_one_transaction() -> None:
    table = FakeTable()
    repository(table).create(report("report-1"), "retry-key")

    transaction = table.meta.client.transaction_calls[0]["TransactItems"]
    assert len(transaction) == 2
    assert transaction[0]["Put"]["Item"]["PK"]["S"] == "REPORT#report-1"
    assert transaction[1]["Put"]["Item"]["report_id"]["S"] == "report-1"


def test_duplicate_idempotency_retry_returns_the_original_report() -> None:
    table = FakeTable()
    table.meta.client.fail_transactions = True
    original = report("original-report")
    serialized = DynamoDbReportRepository._serialize(original)
    serialized.update(PK="REPORT#original-report", SK="METADATA")

    instance = repository(table)
    idempotency_pk = instance._idempotency_pk("member-1", "retry-key")
    table.items[idempotency_pk] = {"report_id": "original-report"}
    table.items["REPORT#original-report"] = serialized

    retried = instance.create(report("new-report"), "retry-key")

    assert retried.report_id == "original-report"
