from datetime import UTC, datetime

from app.domain.entities.match import Match
from app.infrastructure.aws.dynamodb_match_repository import DynamoDbMatchRepository


class FakeBatchWriter:
    def __init__(self, table) -> None:
        self._table = table

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def put_item(self, *, Item):
        self._table.items[(Item["PK"], Item["SK"])] = Item

    def delete_item(self, *, Key):
        self._table.items.pop((Key["PK"], Key["SK"]), None)


class FakeTable:
    def __init__(self) -> None:
        self.items = {}
        self.query_partition = ""

    def query(self, **_kwargs):
        return {
            "Items": [
                item.copy()
                for (partition_key, _sort_key), item in self.items.items()
                if partition_key == self.query_partition
            ]
        }

    def batch_writer(self):
        return FakeBatchWriter(self)


def test_match_is_readable_from_both_report_views_after_repository_recreation() -> None:
    table = FakeTable()
    table.query_partition = "REPORT#lost-1"
    repository = object.__new__(DynamoDbMatchRepository)
    repository._table = table
    match = Match(
        match_id="match-1",
        lost_report_id="lost-1",
        found_report_id="found-1",
        score=0.82,
        score_breakdown={"category": 0.9},
        explanation="Similar backpack details",
        matching_reasons=("Same category",),
        conflicting_attributes=(),
        missing_information=(),
        matching_method="deterministic_embedding_fallback",
        created_at=datetime.now(UTC),
    )

    repository.replace_for_report("lost-1", [match])

    recreated_repository = object.__new__(DynamoDbMatchRepository)
    recreated_repository._table = table
    lost_side_matches = recreated_repository.list_for_report("lost-1")
    table.query_partition = "REPORT#found-1"
    found_side_matches = recreated_repository.list_for_report("found-1")

    assert lost_side_matches == [match]
    assert found_side_matches == [match]
