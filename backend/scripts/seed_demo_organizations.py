import argparse
import sys
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

import boto3
from botocore.exceptions import ClientError

DEMO_SEED_ID = "foundly-development-organizations-v1"
PARUL_ORGANIZATION_ID = "demo-parul-university"
PENDING_APPLICATION_ID = "demo-foundly-institute-application"
DEMO_REPORT_IDS = ("demo-parul-lost-backpack", "demo-parul-found-backpack")
PENDING_DOCUMENT_KEYS = (
    "organization-submissions/demo-seed/demo-foundly-institute-application/registration.pdf",
    "organization-submissions/demo-seed/demo-foundly-institute-application/authorization.pdf",
)
VENUES = (
    ("demo-parul-main-academic-block", "Main Academic Block"),
    ("demo-parul-library", "Library"),
    ("demo-parul-cafeteria", "Cafeteria"),
    ("demo-parul-sports-complex", "Sports Complex"),
)
PARUL_LOST_VENUE_ID = "demo-parul-library"
PARUL_FOUND_VENUE_ID = "demo-parul-main-academic-block"


class SeedError(RuntimeError):
    pass


def build_seed_records(now: datetime | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    timestamp = (now or datetime.now(UTC)).isoformat()
    organization = {
        "PK": f"ORGANIZATION#{PARUL_ORGANIZATION_ID}",
        "SK": "PROFILE",
        "organization_id": PARUL_ORGANIZATION_ID,
        "name": "Parul University — DEMO",
        "GSI1PK": "STATUS#VERIFIED",
        "GSI1SK": f"parul university — demo#{PARUL_ORGANIZATION_ID}",
        "organization_type": "UNIVERSITY",
        "official_email": "parul-demo@example.com",
        "representative_user_id": "demo-seed-no-login",
        "representative_name": "Parul Demo Representative",
        "designation": "Demo Organization Coordinator",
        "contact_phone": "+1-202-555-0101",
        "address": "100 Demo Avenue",
        "city": "Example City",
        "state": "Test State",
        "website": "https://parul-demo.example.com",
        "description": (
            "Fictional Foundly development demo; not affiliated with or representing "
            "any real university."
        ),
        "status": "VERIFIED",
        "created_at": timestamp,
        "updated_at": timestamp,
        "demo_seed_id": DEMO_SEED_ID,
    }
    venues = [
        {
            "PK": f"VENUE#{venue_id}",
            "SK": "PROFILE",
            "venue_id": venue_id,
            "name": name,
            "is_active": True,
            "created_at": timestamp,
            "organization_id": PARUL_ORGANIZATION_ID,
            "organization_type": "UNIVERSITY",
            "address": f"{name}, 100 Demo Avenue, Example City, Test State",
            "website": "https://parul-demo.example.com",
            "lost_found_info": "Fictional demo location for Lost & Found testing.",
            "GSI1PK": "ORG_STATUS#ACTIVE",
            "GSI1SK": f"{name.casefold()}#{venue_id}",
            "demo_seed_id": DEMO_SEED_ID,
        }
        for venue_id, name in VENUES
    ]
    return organization, venues


def build_demo_reports(now: datetime | None = None) -> list[dict[str, Any]]:
    timestamp = (now or datetime.now(UTC)).isoformat()
    common = {
        "organization_id": PARUL_ORGANIZATION_ID,
        "report_type": "LOST",
        "category": "backpack",
        "item_name": "Black backpack",
        "approximate_colour": "black",
        "brand": "DEMO",
        "distinctive_features": ["red keychain"],
        "canonical_description_en": "A black backpack with a red keychain.",
        "private_attributes": {},
        "created_by": "demo-seed-no-login",
        "matching_metadata": {},
        "created_at": timestamp,
        "updated_at": timestamp,
        "demo_seed_id": DEMO_SEED_ID,
    }
    lost = {
        **common,
        "PK": f"REPORT#{DEMO_REPORT_IDS[0]}",
        "SK": "METADATA",
        "report_id": DEMO_REPORT_IDS[0],
        "venue_id": PARUL_LOST_VENUE_ID,
        "status": "ACTIVE",
        "public_description": (
            "A black demo backpack with a red keychain, last seen near the library."
        ),
        "location_zone": "Library entrance",
        "GSI1PK": PARUL_LOST_VENUE_ID,
        "GSI1SK": timestamp,
        "GSI2PK": "LOST#ACTIVE",
        "GSI2SK": timestamp,
        "GSI3PK": "demo-seed-no-login",
        "GSI3SK": timestamp,
        "GSI4PK": "backpack",
        "GSI4SK": f"{PARUL_LOST_VENUE_ID}#{timestamp}",
    }
    found = {
        **common,
        "PK": f"REPORT#{DEMO_REPORT_IDS[1]}",
        "SK": "METADATA",
        "report_id": DEMO_REPORT_IDS[1],
        "venue_id": PARUL_FOUND_VENUE_ID,
        "report_type": "FOUND",
        "status": "REPORTED",
        "public_description": (
            "A black demo backpack with a red keychain, found in the academic block."
        ),
        "location_zone": "Main lobby",
        "GSI1PK": PARUL_FOUND_VENUE_ID,
        "GSI1SK": timestamp,
        "GSI2PK": "FOUND#REPORTED",
        "GSI2SK": timestamp,
        "GSI3PK": "demo-seed-no-login",
        "GSI3SK": timestamp,
        "GSI4PK": "backpack",
        "GSI4SK": f"{PARUL_FOUND_VENUE_ID}#{timestamp}",
    }
    return [lost, found]


def seed_demo_data(
    *,
    environment: str,
    organizations_table: Any,
    venues_table: Any,
    applications_table: Any,
    reports_table: Any,
    s3_client: Any,
    bucket_name: str,
    now: datetime | None = None,
) -> None:
    if environment != "dev":
        raise SeedError("Demo organizations may only be seeded into the dev environment.")

    timestamp = (now or datetime.now(UTC)).isoformat()
    organization, venues = build_seed_records(datetime.fromisoformat(timestamp))
    _put_seed_item(organizations_table, organization)
    for venue in venues:
        _put_seed_item(venues_table, venue)
    for report in build_demo_reports(datetime.fromisoformat(timestamp)):
        _put_seed_item(reports_table, report)

    documents = [
        {
            "document_id": sha256(object_key.encode()).hexdigest()[:24],
            "object_key": object_key,
            "filename": filename,
            "content_type": "application/pdf",
            "size_bytes": len(_demo_pdf()),
        }
        for object_key, filename in zip(
            PENDING_DOCUMENT_KEYS,
            (
                "DEMO ONLY — NOT VALID registration.pdf",
                "DEMO ONLY — NOT VALID authorization.pdf",
            ),
            strict=True,
        )
    ]
    for object_key in PENDING_DOCUMENT_KEYS:
        _put_demo_document(s3_client, bucket_name, object_key)

    application = {
        "PK": f"APPLICATION#{PENDING_APPLICATION_ID}",
        "SK": "APPLICATION",
        "application_id": PENDING_APPLICATION_ID,
        "applicant_user_id": "demo-seed-no-login",
        "organization_name": "Foundly Demo Institute — DEMO",
        "organization_type": "EDUCATIONAL_INSTITUTION",
        "official_email": "foundly-demo-institute@example.com",
        "representative_name": "Taylor Demo Representative",
        "designation": "Demo Institute Coordinator",
        "contact_phone": "+1-202-555-0102",
        "address": "200 Test Road",
        "city": "Example City",
        "state": "Test State",
        "website": "https://foundly-demo.example.com",
        "description": ("Fictional pending organization used only for development review testing."),
        "documents": documents,
        "status": "PENDING_VERIFICATION",
        "GSI1PK": "STATUS#PENDING_VERIFICATION",
        "GSI1SK": f"{timestamp}#{PENDING_APPLICATION_ID}",
        "verified_email": "foundly-demo-institute@example.com",
        "email_verified_at": timestamp,
        "created_at": timestamp,
        "updated_at": timestamp,
        "demo_seed_id": DEMO_SEED_ID,
    }
    _put_seed_item(applications_table, application)


def reset_demo_data(
    *,
    environment: str,
    organizations_table: Any,
    venues_table: Any,
    applications_table: Any,
    reports_table: Any,
    s3_client: Any,
    bucket_name: str,
) -> None:
    if environment != "dev":
        raise SeedError("Demo seed reset is only permitted in the dev environment.")
    organization_key = {"PK": f"ORGANIZATION#{PARUL_ORGANIZATION_ID}", "SK": "PROFILE"}
    venue_keys = [{"PK": f"VENUE#{venue_id}", "SK": "PROFILE"} for venue_id, _ in VENUES]
    application_key = {
        "PK": f"APPLICATION#{PENDING_APPLICATION_ID}",
        "SK": "APPLICATION",
    }
    report_keys = [{"PK": f"REPORT#{report_id}", "SK": "METADATA"} for report_id in DEMO_REPORT_IDS]
    for table, key in [
        (organizations_table, organization_key),
        *((venues_table, key) for key in venue_keys),
        (applications_table, application_key),
        *((reports_table, key) for key in report_keys),
    ]:
        _verify_seed_item(table, key)
    for object_key in PENDING_DOCUMENT_KEYS:
        try:
            response = s3_client.head_object(Bucket=bucket_name, Key=object_key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in {"404", "NoSuchKey"}:
                continue
            raise
        if response.get("Metadata", {}).get("demo-seed-id") != DEMO_SEED_ID:
            raise SeedError(f"Refusing to delete unrecognized demo object {object_key}.")

    _delete_seed_item(organizations_table, organization_key)
    for key in venue_keys:
        _delete_seed_item(venues_table, key)
    _delete_seed_item(applications_table, application_key)
    for key in report_keys:
        _delete_seed_item(reports_table, key)
    for object_key in PENDING_DOCUMENT_KEYS:
        try:
            response = s3_client.head_object(Bucket=bucket_name, Key=object_key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in {"404", "NoSuchKey"}:
                continue
            raise
        s3_client.delete_object(Bucket=bucket_name, Key=object_key)


def _put_seed_item(table: Any, item: dict[str, Any]) -> None:
    table.put_item(
        Item=item,
        ConditionExpression="attribute_not_exists(PK) OR demo_seed_id = :seed_id",
        ExpressionAttributeValues={":seed_id": DEMO_SEED_ID},
    )


def _delete_seed_item(table: Any, key: dict[str, str]) -> None:
    if not _verify_seed_item(table, key):
        return
    table.delete_item(
        Key=key,
        ConditionExpression="demo_seed_id = :seed_id",
        ExpressionAttributeValues={":seed_id": DEMO_SEED_ID},
    )


def _verify_seed_item(table: Any, key: dict[str, str]) -> bool:
    item = table.get_item(Key=key, ConsistentRead=True).get("Item")
    if item is None:
        return False
    if item.get("demo_seed_id") != DEMO_SEED_ID:
        raise SeedError(f"Refusing to remove unrecognized demo record {key['PK']}.")
    return True


def _demo_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"% DEMO ONLY -- NOT VALID; fictional development fixture\n"
        b"1 0 obj << /Type /Catalog >> endobj\n"
        b"trailer << >>\n%%EOF\n"
    )


def _put_demo_document(s3_client: Any, bucket_name: str, object_key: str) -> None:
    try:
        existing = s3_client.head_object(Bucket=bucket_name, Key=object_key)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") not in {"404", "NoSuchKey"}:
            raise
    else:
        if existing.get("Metadata", {}).get("demo-seed-id") != DEMO_SEED_ID:
            raise SeedError(f"Refusing to overwrite unrecognized demo object {object_key}.")
    s3_client.put_object(
        Bucket=bucket_name,
        Key=object_key,
        Body=_demo_pdf(),
        ContentType="application/pdf",
        Tagging="lifecycle=submitted",
        Metadata={"demo-seed-id": DEMO_SEED_ID},
    )


def _resource_map(cloudformation: Any, stack_name: str) -> dict[str, str]:
    response = cloudformation.describe_stacks(StackName=stack_name)["Stacks"][0]
    parameters = {item["ParameterKey"]: item["ParameterValue"] for item in response["Parameters"]}
    if parameters.get("EnvironmentName") != "dev":
        raise SeedError("The target CloudFormation stack is not configured for dev.")
    resources = cloudformation.list_stack_resources(StackName=stack_name)
    return {
        item["LogicalResourceId"]: item["PhysicalResourceId"]
        for item in resources.get("StackResourceSummaries", [])
        if item.get("PhysicalResourceId")
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Foundly's development demo organizations.")
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--environment", choices=("dev",), required=True)
    parser.add_argument("--action", choices=("seed", "reset"), required=True)
    parser.add_argument("--confirm-reset", action="store_true")
    parser.add_argument("--region")
    args = parser.parse_args()
    if args.action == "reset" and not args.confirm_reset:
        parser.error("reset requires --confirm-reset; only demo-tagged records are removed")

    session = boto3.Session(region_name=args.region)
    cloudformation = session.client("cloudformation")
    try:
        resources = _resource_map(cloudformation, args.stack_name)
        seed_args = {
            "environment": args.environment,
            "organizations_table": session.resource("dynamodb").Table(
                resources["OrganizationsTable"]
            ),
            "venues_table": session.resource("dynamodb").Table(resources["VenuesTable"]),
            "applications_table": session.resource("dynamodb").Table(
                resources["OrganizationApplicationsTable"]
            ),
            "reports_table": session.resource("dynamodb").Table(resources["ReportsTable"]),
            "s3_client": session.client("s3"),
            "bucket_name": resources["FoundlyUploadsBucket"],
        }
        if args.action == "seed":
            seed_demo_data(**seed_args)
            print("Seeded two development demo organization scenarios.")
        else:
            reset_demo_data(**seed_args)
            print("Removed only demo-tagged seed records and documents.")
    except (KeyError, SeedError) as error:
        print(f"Demo data operation refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
