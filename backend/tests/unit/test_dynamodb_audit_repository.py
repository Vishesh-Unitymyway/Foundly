from datetime import UTC, datetime

from app.domain.entities.audit import AuditEvent
from app.infrastructure.aws.dynamodb_audit_repository import DynamoDbAuditRepository


class FakeTable:
    def __init__(self) -> None:
        self.put_calls = []
        self.query_items = []

    def put_item(self, **kwargs):
        self.put_calls.append(kwargs)

    def query(self, **_kwargs):
        return {"Items": self.query_items}


def test_audit_events_are_stored_and_read_by_entity() -> None:
    table = FakeTable()
    repository = object.__new__(DynamoDbAuditRepository)
    repository._table = table
    event = AuditEvent(
        event_id="event-1",
        entity_id="report-1",
        actor_id="user-1",
        event_type="CUSTODY_CONFIRMED",
        previous_status="REPORTED",
        new_status="IN_CUSTODY",
        timestamp=datetime.now(UTC),
    )

    repository.append(event)
    table.query_items = [table.put_calls[0]["Item"]]
    restored = repository.list_for_entity("report-1")

    assert table.put_calls[0]["Item"]["PK"] == "ENTITY#report-1"
    assert restored == [event]
