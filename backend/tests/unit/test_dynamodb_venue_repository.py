from app.domain.entities.venue import Venue
from app.infrastructure.aws.dynamodb_venue_repository import DynamoDbVenueRepository


class FakeTable:
    def __init__(self) -> None:
        self.query_args = None
        self.put_args = None
        self.organization_items = []

    def query(self, **kwargs):
        self.query_args = kwargs
        if "FilterExpression" in kwargs:
            return {"Items": self.organization_items}
        return {
            "Items": [
                {
                    "venue_id": "campus-main",
                    "name": "Main Campus",
                    "is_active": True,
                    "created_at": "2026-01-01T00:00:00+00:00",
                    "organization_type": "UNIVERSITY",
                }
            ],
            "LastEvaluatedKey": {
                "PK": "VENUE#campus-main",
                "SK": "PROFILE",
                "GSI1PK": "ORG_STATUS#ACTIVE",
                "GSI1SK": "main campus#campus-main",
            },
        }

    def put_item(self, **kwargs):
        self.put_args = kwargs


def test_public_directory_uses_active_organization_index_and_opaque_cursor() -> None:
    table = FakeTable()
    repository = object.__new__(DynamoDbVenueRepository)
    repository._table = table

    venues, next_token = repository.list_active("Main", 10, None)

    assert table.query_args["IndexName"] == "GSI1"
    assert table.query_args["Limit"] == 10
    assert venues[0].venue_id == "campus-main"
    assert venues[0].organization_type == "UNIVERSITY"
    assert next_token
    assert DynamoDbVenueRepository._decode_token(next_token)["PK"] == "VENUE#campus-main"


def test_venue_write_and_organization_query_keep_the_domain_link():
    table = FakeTable()
    repository = object.__new__(DynamoDbVenueRepository)
    repository._table = table
    venue = Venue(
        venue_id="venue-1",
        name="Library",
        organization_id="org-1",
    )

    repository.create(venue)

    assert table.put_args["ConditionExpression"] == "attribute_not_exists(PK)"
    assert table.put_args["Item"]["organization_id"] == "org-1"
    assert "GSI2PK" not in table.put_args["Item"]

    table.organization_items = [
        {
            "venue_id": "venue-1",
            "name": "Library",
            "is_active": True,
            "created_at": "2026-01-01T00:00:00+00:00",
            "organization_id": "org-1",
        }
    ]
    venues = repository.list_by_organization("org-1")
    assert venues[0].organization_id == "org-1"
    assert table.query_args["IndexName"] == "GSI1"
    assert table.query_args["FilterExpression"].get_expression()["values"][0].name == (
        "organization_id"
    )
