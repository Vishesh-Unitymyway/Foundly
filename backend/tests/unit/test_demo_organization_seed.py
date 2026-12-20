import pytest
from botocore.exceptions import ClientError

from scripts.seed_demo_organizations import (
    DEMO_REPORT_IDS,
    DEMO_SEED_ID,
    PARUL_ORGANIZATION_ID,
    PENDING_APPLICATION_ID,
    VENUES,
    SeedError,
    reset_demo_data,
    seed_demo_data,
)


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, *, Item, **_kwargs):
        existing = self.items.get(Item["PK"])
        if existing and existing.get("demo_seed_id") != Item.get("demo_seed_id"):
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException"}},
                "PutItem",
            )
        self.items[Item["PK"]] = Item

    def get_item(self, *, Key, **_kwargs):
        item = self.items.get(Key["PK"])
        return {"Item": item} if item else {}

    def delete_item(self, *, Key, **_kwargs):
        self.items.pop(Key["PK"], None)


class FakeS3:
    def __init__(self):
        self.objects = {}

    def head_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"Metadata": self.objects[Key]["Metadata"]}

    def put_object(self, **kwargs):
        self.objects[kwargs["Key"]] = kwargs

    def delete_object(self, *, Bucket, Key):
        self.objects.pop(Key, None)


def resources():
    return FakeTable(), FakeTable(), FakeTable(), FakeTable(), FakeS3()


def test_seed_creates_only_the_two_demo_scenarios_idempotently_without_email():
    organizations, venues, applications, reports, s3 = resources()
    args = {
        "environment": "dev",
        "organizations_table": organizations,
        "venues_table": venues,
        "applications_table": applications,
        "reports_table": reports,
        "s3_client": s3,
        "bucket_name": "private-dev-bucket",
    }

    seed_demo_data(**args)
    seed_demo_data(**args)

    assert len(organizations.items) == 1
    assert organizations.items[f"ORGANIZATION#{PARUL_ORGANIZATION_ID}"]["status"] == "VERIFIED"
    assert organizations.items[f"ORGANIZATION#{PARUL_ORGANIZATION_ID}"]["name"] == (
        "Parul University — DEMO"
    )
    assert len(venues.items) == len(VENUES) == 4
    assert {item["name"] for item in venues.items.values()} == {name for _, name in VENUES}
    application = applications.items[f"APPLICATION#{PENDING_APPLICATION_ID}"]
    assert application["status"] == "PENDING_VERIFICATION"
    assert application["organization_name"] == "Foundly Demo Institute — DEMO"
    assert application["official_email"] == "foundly-demo-institute@example.com"
    assert all("DEMO ONLY — NOT VALID" in item["filename"] for item in application["documents"])
    assert len(s3.objects) == 2
    assert all(b"DEMO ONLY" in item["Body"] for item in s3.objects.values())
    assert all(item["demo_seed_id"] == DEMO_SEED_ID for item in venues.items.values())
    assert {item["report_id"] for item in reports.items.values()} == set(DEMO_REPORT_IDS)
    assert {item["GSI1PK"] for item in reports.items.values()} == {
        "demo-parul-library",
        "demo-parul-main-academic-block",
    }
    assert all("expires_at" not in item for item in reports.items.values())


def test_seed_refuses_non_development_environment_without_writes():
    organizations, venues, applications, reports, s3 = resources()
    with pytest.raises(SeedError):
        seed_demo_data(
            environment="prod",
            organizations_table=organizations,
            venues_table=venues,
            applications_table=applications,
            reports_table=reports,
            s3_client=s3,
            bucket_name="private",
        )
    assert not organizations.items
    assert not venues.items
    assert not applications.items
    assert not reports.items
    assert not s3.objects


def test_reset_is_idempotent_and_removes_only_tagged_demo_data():
    organizations, venues, applications, reports, s3 = resources()
    args = {
        "environment": "dev",
        "organizations_table": organizations,
        "venues_table": venues,
        "applications_table": applications,
        "reports_table": reports,
        "s3_client": s3,
        "bucket_name": "private-dev-bucket",
    }
    seed_demo_data(**args)
    reset_demo_data(**args)
    reset_demo_data(**args)
    assert not organizations.items
    assert not venues.items
    assert not applications.items
    assert not reports.items
    assert not s3.objects
