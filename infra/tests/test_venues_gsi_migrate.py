import copy
import json

import pytest

from infra import claims_gsi_migrate as migration_module
from infra.claims_gsi_migrate import (
    ClaimsGsiMigration,
    MigrationSafetyError,
    assert_only_venues_table_changed,
    build_venues_gsi_migration_template,
    parse_template_body,
    validate_venues_gsi_resource_changes,
)

TABLE_NAME = "foundly-dev-venues"
STACK_ID = (
    "arn:aws:cloudformation:ap-south-1:123456789012:"
    "stack/foundly-dev/01234567-89ab-cdef-0123-456789abcdef"
)
CHANGE_SET_DESCRIPTION = "Add VenuesTable GSI1 only; preserve existing venue items"
CHANGE_SET_ARN = (
    "arn:aws:cloudformation:ap-south-1:123456789012:changeSet/venues-gsi1/test"
)
VENUES_GSI1 = {
    "IndexName": "GSI1",
    "KeySchema": [
        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
    ],
    "Projection": {"ProjectionType": "ALL"},
}


def original_template() -> dict:
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Transform": "AWS::Serverless-2016-10-31",
        "Parameters": {
            "ProjectName": {"Type": "String", "Default": "foundly"},
            "EnvironmentName": {"Type": "String", "Default": "dev"},
            "UnrelatedParameter": {"Type": "String", "Default": "preserve"},
        },
        "Resources": {
            "VenuesTable": {
                "Type": "AWS::DynamoDB::Table",
                "Properties": {
                    "TableName": {
                        "Fn::Sub": "${ProjectName}-${EnvironmentName}-venues"
                    },
                    "BillingMode": "PAY_PER_REQUEST",
                    "AttributeDefinitions": [
                        {"AttributeName": "PK", "AttributeType": "S"},
                        {"AttributeName": "SK", "AttributeType": "S"},
                    ],
                    "KeySchema": [
                        {"AttributeName": "PK", "KeyType": "HASH"},
                        {"AttributeName": "SK", "KeyType": "RANGE"},
                    ],
                    "PointInTimeRecoverySpecification": {
                        "PointInTimeRecoveryEnabled": True
                    },
                },
            },
            "FoundlyApiFunction": {
                "Type": "AWS::Serverless::Function",
                "Properties": {"CodeUri": "../backend"},
            },
        },
    }


def venue_resource_change(
    *,
    action: str = "Modify",
    replacement: str = "False",
    details: list[dict] | None = None,
) -> dict:
    if details is None:
        details = [
            {
                "Target": {
                    "Attribute": "Properties",
                    "Name": "AttributeDefinitions",
                    "RequiresRecreation": "Never",
                },
                "Evaluation": "Static",
                "ChangeSource": "DirectModification",
            },
            {
                "Target": {
                    "Attribute": "Properties",
                    "Name": "GlobalSecondaryIndexes",
                    "RequiresRecreation": "Never",
                },
                "Evaluation": "Static",
                "ChangeSource": "DirectModification",
            },
        ]
    return {
        "Type": "Resource",
        "ResourceChange": {
            "Action": action,
            "LogicalResourceId": "VenuesTable",
            "PhysicalResourceId": TABLE_NAME,
            "ResourceType": "AWS::DynamoDB::Table",
            "Replacement": replacement,
            "Scope": ["Properties"],
            "Details": details,
        },
    }


class FakeWaiter:
    def __init__(self) -> None:
        self.calls = []

    def wait(self, **kwargs) -> None:
        self.calls.append(kwargs)


class FakeCloudFormation:
    def __init__(self) -> None:
        self.live_template = json.dumps(original_template())
        self.submitted_template = None
        self.submitted_template_override = None
        self.created = []
        self.deleted = []
        self.executed = []
        self.calls = []
        self.change_set_descriptions = []
        self.created_change_set_name = None
        self.stack_status = "UPDATE_COMPLETE"
        self.create_stack_id = STACK_ID
        self.last_change_set_description = None
        self.changes = [venue_resource_change()]
        self.waiter = FakeWaiter()
        self.change_set_description = {
            "ChangeSetId": CHANGE_SET_ARN,
            "ChangeSetName": None,
            "StackName": "foundly-dev",
            "StackId": STACK_ID,
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "StatusReason": "",
            "Description": CHANGE_SET_DESCRIPTION,
        }
        self.stack_parameters = [
            {"ParameterKey": "ProjectName", "ParameterValue": "foundly"},
            {"ParameterKey": "EnvironmentName", "ParameterValue": "dev"},
            {"ParameterKey": "UnrelatedParameter", "ParameterValue": "preserve"},
        ]

    def describe_stacks(self, **_kwargs):
        self.calls.append("describe_stacks")
        return {
            "Stacks": [
                {
                    "StackName": "foundly-dev",
                    "StackId": STACK_ID,
                    "StackStatus": self.stack_status,
                    "Parameters": self.stack_parameters,
                }
            ]
        }

    def describe_stack_resource(self, **kwargs):
        self.calls.append("describe_stack_resource")
        return {
            "StackResourceDetail": {
                "LogicalResourceId": kwargs["LogicalResourceId"],
                "PhysicalResourceId": TABLE_NAME,
            }
        }

    def get_template(self, **kwargs):
        self.calls.append("get_template")
        if "ChangeSetName" in kwargs:
            return {"TemplateBody": self.submitted_template}
        return {"TemplateBody": self.live_template}

    def create_change_set(self, **kwargs):
        self.calls.append("create_change_set")
        self.created.append(kwargs)
        self.created_change_set_name = kwargs["ChangeSetName"]
        self.submitted_template = (
            self.submitted_template_override or kwargs["TemplateBody"]
        )
        return {"Id": CHANGE_SET_ARN, "StackId": self.create_stack_id}

    def describe_change_set(self, **kwargs):
        self.calls.append("describe_change_set")
        description = (
            self.change_set_descriptions.pop(0) if self.change_set_descriptions else {}
        )
        response = {
            **self.change_set_description,
            "ChangeSetName": self.created_change_set_name,
            **description,
            "Changes": description.get("Changes", self.changes),
        }
        self.last_change_set_description = response
        return response

    def delete_change_set(self, **kwargs):
        self.calls.append("delete_change_set")
        self.deleted.append(kwargs)

    def execute_change_set(self, **kwargs):
        self.calls.append("execute_change_set")
        self.executed.append(kwargs)
        self.live_template = self.submitted_template

    def get_waiter(self, name):
        self.calls.append(("get_waiter", name))
        return self.waiter


class FakeDynamoDB:
    def __init__(self, cloudformation: FakeCloudFormation) -> None:
        self.cloudformation = cloudformation
        self.calls = []
        self.overrides = {}

    def describe_table(self, **kwargs):
        table_name = kwargs["TableName"]
        self.calls.append(table_name)
        properties = parse_template_body(self.cloudformation.live_template)[
            "Resources"
        ]["VenuesTable"]["Properties"]
        table = {
            "TableName": table_name,
            "TableStatus": "ACTIVE",
            "AttributeDefinitions": properties["AttributeDefinitions"],
            "KeySchema": properties["KeySchema"],
            "GlobalSecondaryIndexes": [
                {**index, "IndexStatus": "ACTIVE"}
                for index in properties.get("GlobalSecondaryIndexes", [])
            ],
        }
        table.update(self.overrides)
        return {"Table": table}


def migration(
    cloudformation: FakeCloudFormation,
    dynamodb: FakeDynamoDB,
) -> ClaimsGsiMigration:
    return ClaimsGsiMigration(
        cloudformation,
        dynamodb,
        sleep=lambda _seconds: None,
    )


def test_venue_candidate_adds_only_gsi1_and_preserves_existing_table_properties() -> (
    None
):
    original = original_template()
    candidate = build_venues_gsi_migration_template(original)
    original_properties = original["Resources"]["VenuesTable"]["Properties"]
    candidate_properties = candidate["Resources"]["VenuesTable"]["Properties"]

    assert candidate_properties["GlobalSecondaryIndexes"] == [VENUES_GSI1]
    assert candidate_properties["AttributeDefinitions"] == [
        *original_properties["AttributeDefinitions"],
        {"AttributeName": "GSI1PK", "AttributeType": "S"},
        {"AttributeName": "GSI1SK", "AttributeType": "S"},
    ]
    for property_name in (
        "TableName",
        "BillingMode",
        "KeySchema",
        "PointInTimeRecoverySpecification",
    ):
        assert candidate_properties[property_name] == original_properties[property_name]
    assert (
        candidate["Resources"]["FoundlyApiFunction"]
        == original["Resources"]["FoundlyApiFunction"]
    )
    assert_only_venues_table_changed(original, candidate)


@pytest.mark.parametrize(
    "unexpected_change",
    ["function", "table_property", "index_shape"],
)
def test_venue_candidate_rejects_unrelated_or_unexpected_changes(
    unexpected_change: str,
) -> None:
    original = original_template()
    candidate = build_venues_gsi_migration_template(original)
    if unexpected_change == "function":
        candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Timeout"] = 60
    elif unexpected_change == "table_property":
        candidate["Resources"]["VenuesTable"]["Properties"][
            "DeletionProtectionEnabled"
        ] = True
    else:
        candidate["Resources"]["VenuesTable"]["Properties"]["GlobalSecondaryIndexes"][
            0
        ]["Projection"]["ProjectionType"] = "KEYS_ONLY"

    with pytest.raises(MigrationSafetyError):
        assert_only_venues_table_changed(original, candidate)


def test_venue_candidate_rejects_existing_gsi() -> None:
    original = original_template()
    properties = original["Resources"]["VenuesTable"]["Properties"]
    properties["GlobalSecondaryIndexes"] = [copy.deepcopy(VENUES_GSI1)]
    properties["AttributeDefinitions"].extend(
        [
            {"AttributeName": "GSI1PK", "AttributeType": "S"},
            {"AttributeName": "GSI1SK", "AttributeType": "S"},
        ]
    )

    with pytest.raises(MigrationSafetyError, match="already has an index"):
        build_venues_gsi_migration_template(original)


def test_venue_change_set_validation_rejects_replacement_deletion_and_unrelated_changes() -> (
    None
):
    valid = venue_resource_change()
    validate_venues_gsi_resource_changes([valid], TABLE_NAME)

    for invalid in (
        venue_resource_change(replacement="True"),
        venue_resource_change(action="Remove"),
        {
            "Type": "Resource",
            "ResourceChange": {
                **valid["ResourceChange"],
                "LogicalResourceId": "FoundlyApiFunction",
            },
        },
        {
            "Type": "Resource",
            "ResourceChange": {
                **valid["ResourceChange"],
                "Details": [
                    *valid["ResourceChange"]["Details"],
                    {
                        "Target": {
                            "Attribute": "Properties",
                            "Name": "BillingMode",
                            "RequiresRecreation": "Never",
                        },
                        "Evaluation": "Static",
                        "ChangeSource": "DirectModification",
                    },
                ],
            },
        },
    ):
        with pytest.raises(MigrationSafetyError):
            validate_venues_gsi_resource_changes([invalid], TABLE_NAME)

    with pytest.raises(MigrationSafetyError, match="exactly one"):
        validate_venues_gsi_resource_changes([valid, copy.deepcopy(valid)], TABLE_NAME)


def test_prepare_venues_gsi_change_set_preserves_parameters_and_validates_only_table() -> (
    None
):
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    change_set_id = migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert change_set_id.endswith("changeSet/venues-gsi1/test")
    request = cloudformation.created[0]
    assert request["ChangeSetType"] == "UPDATE"
    assert request["Description"] == CHANGE_SET_DESCRIPTION
    assert json.loads(request["TemplateBody"]) == build_venues_gsi_migration_template(
        original_template()
    )
    assert request["Parameters"] == [
        {"ParameterKey": "ProjectName", "UsePreviousValue": True},
        {"ParameterKey": "EnvironmentName", "UsePreviousValue": True},
        {"ParameterKey": "UnrelatedParameter", "UsePreviousValue": True},
    ]
    assert cloudformation.deleted == []
    assert cloudformation.executed == []
    assert dynamodb.calls == [TABLE_NAME]
    assert "ChangeSetType" not in cloudformation.last_change_set_description
    assert cloudformation.last_change_set_description["ExecutionStatus"] == "AVAILABLE"


def test_prepare_venues_gsi_polls_until_change_set_is_complete() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.change_set_descriptions = [
        {
            "Status": "CREATE_IN_PROGRESS",
            "ExecutionStatus": "UNAVAILABLE",
            "StatusReason": "Change set is still being created",
        },
        {},
    ]
    dynamodb = FakeDynamoDB(cloudformation)

    change_set_id = migration(cloudformation, dynamodb).prepare_venues_gsi_change_set(
        poll_seconds=1
    )

    assert change_set_id == CHANGE_SET_ARN
    assert cloudformation.calls.count("describe_change_set") == 2
    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_prepare_venues_gsi_failed_change_set_reports_state_and_cleans_up() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.change_set_descriptions = [
        {
            "Status": "FAILED",
            "ExecutionStatus": "UNAVAILABLE",
            "StatusReason": "Template validation failed",
        }
    ]
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError) as error:
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    message = str(error.value)
    for diagnostic in (
        "Status='FAILED'",
        "ExecutionStatus='UNAVAILABLE'",
        "StatusReason='Template validation failed'",
    ):
        assert diagnostic in message
    assert cloudformation.deleted == [
        {"StackName": "foundly-dev", "ChangeSetName": CHANGE_SET_ARN}
    ]
    assert cloudformation.executed == []


def test_prepare_venues_gsi_timeout_reports_last_state_and_cleans_up() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.change_set_descriptions = [
        {
            "Status": "CREATE_IN_PROGRESS",
            "ExecutionStatus": "UNAVAILABLE",
            "StatusReason": "Still creating",
        }
    ]
    dynamodb = FakeDynamoDB(cloudformation)
    clock_values = iter((0.0, 2.0))
    helper = ClaimsGsiMigration(
        cloudformation,
        dynamodb,
        sleep=lambda _seconds: None,
        monotonic=lambda: next(clock_values),
    )

    with pytest.raises(TimeoutError) as error:
        helper.prepare_venues_gsi_change_set(
            wait_timeout_seconds=1,
            poll_seconds=1,
        )

    message = str(error.value)
    for diagnostic in (
        "Status='CREATE_IN_PROGRESS'",
        "ExecutionStatus='UNAVAILABLE'",
        "StatusReason='Still creating'",
    ):
        assert diagnostic in message
    assert len(cloudformation.deleted) == 1
    assert cloudformation.executed == []


@pytest.mark.parametrize(
    ("description_override", "message"),
    [
        ({"StackName": "other-stack"}, "does not belong to stack"),
        ({"StackId": "arn:aws:cloudformation:other-stack"}, "StackId"),
        ({"ChangeSetName": "unexpected-name"}, "Change set name"),
        ({"Description": "different migration"}, "description"),
    ],
)
def test_prepare_venues_gsi_rejects_mismatched_change_set_identity(
    description_override: dict,
    message: str,
) -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.change_set_descriptions = [description_override]
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match=message):
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert len(cloudformation.deleted) == 1
    assert cloudformation.executed == []


def test_prepare_venues_gsi_rejects_create_response_for_wrong_stack() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.create_stack_id = "arn:aws:cloudformation:other-stack"
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match="CreateChangeSet response StackId"):
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert len(cloudformation.deleted) == 1
    assert cloudformation.executed == []


def test_prepare_venues_gsi_rejects_wrong_submitted_template_and_cleans_up() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.submitted_template_override = json.dumps(original_template())
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match="template differs"):
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert len(cloudformation.deleted) == 1
    assert cloudformation.executed == []


def test_prepare_venues_gsi_change_set_deletes_unverified_change_set() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.changes.append(
        {
            "Type": "Resource",
            "ResourceChange": {
                "Action": "Modify",
                "LogicalResourceId": "FoundlyApiFunction",
                "ResourceType": "AWS::Lambda::Function",
            },
        }
    )
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match="exactly one"):
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert len(cloudformation.deleted) == 1
    assert cloudformation.executed == []


def test_prepare_venues_gsi_change_set_rejects_drift_before_creation() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    dynamodb.overrides["BillingModeSummary"] = {"BillingMode": "PROVISIONED"}
    dynamodb.overrides["AttributeDefinitions"] = [
        {"AttributeName": "PK", "AttributeType": "S"},
        {"AttributeName": "SK", "AttributeType": "S"},
        {"AttributeName": "UNEXPECTED", "AttributeType": "S"},
    ]

    with pytest.raises(MigrationSafetyError, match="AttributeDefinitions differ"):
        migration(cloudformation, dynamodb).prepare_venues_gsi_change_set()

    assert cloudformation.created == []


def test_execute_venues_gsi_requires_explicit_approval_before_aws_calls() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match="Explicit"):
        migration(cloudformation, dynamodb).execute_venues_gsi_change_set(
            "unreviewed-change-set",
            approved=False,
        )

    assert cloudformation.calls == []
    assert cloudformation.executed == []


def test_execute_venues_gsi_rejects_missing_arn_without_aws_calls() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)

    with pytest.raises(MigrationSafetyError, match="ARN is required"):
        migration(cloudformation, dynamodb).execute_venues_gsi_change_set(
            "",
            approved=True,
        )

    assert cloudformation.calls == []
    assert cloudformation.deleted == []
    assert cloudformation.executed == []


@pytest.mark.parametrize(
    ("description_override", "message"),
    [
        (
            {"ChangeSetId": "arn:aws:cloudformation:other-change-set"},
            "ChangeSetId does not match",
        ),
        (
            {"StackId": "arn:aws:cloudformation:other-stack"},
            "StackId does not match",
        ),
        ({"StackName": "other-stack"}, "does not belong to stack"),
        ({"ChangeSetName": "unexpected-name"}, "Change set name"),
        ({"Description": "different migration"}, "description"),
    ],
)
def test_execute_venues_gsi_validates_change_set_arn_and_stack_without_deleting(
    description_override: dict,
    message: str,
) -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    helper.prepare_venues_gsi_change_set()
    cloudformation.change_set_descriptions = [description_override]

    with pytest.raises(MigrationSafetyError, match=message):
        helper.execute_venues_gsi_change_set(
            CHANGE_SET_ARN,
            approved=True,
        )

    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_execute_venues_gsi_rejects_arn_outside_foundly_dev_without_deleting() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    helper.prepare_venues_gsi_change_set()
    other_stack_arn = (
        "arn:aws:cloudformation:us-east-1:999999999999:changeSet/venues-gsi1-other/id"
    )
    cloudformation.calls.clear()

    with pytest.raises(MigrationSafetyError, match="does not belong"):
        helper.execute_venues_gsi_change_set(other_stack_arn, approved=True)

    assert cloudformation.calls == ["describe_stacks"]
    assert cloudformation.deleted == []
    assert cloudformation.executed == []


@pytest.mark.parametrize(
    ("description_override", "expected_diagnostic"),
    [
        (
            {
                "Status": "FAILED",
                "ExecutionStatus": "UNAVAILABLE",
                "StatusReason": "Change set became unavailable",
            },
            "Status='FAILED'",
        ),
        (
            {
                "Status": "CREATE_COMPLETE",
                "ExecutionStatus": "UNAVAILABLE",
                "StatusReason": "Execution is unavailable",
            },
            "ExecutionStatus='UNAVAILABLE'",
        ),
        (
            {
                "Status": "CREATE_IN_PROGRESS",
                "ExecutionStatus": "UNAVAILABLE",
                "StatusReason": "Still creating",
            },
            "Status='CREATE_IN_PROGRESS'",
        ),
    ],
)
def test_execute_venues_gsi_preserves_reviewed_change_set_on_failed_precondition(
    description_override: dict,
    expected_diagnostic: str,
) -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    helper.prepare_venues_gsi_change_set()
    cloudformation.change_set_descriptions = [description_override]

    with pytest.raises(MigrationSafetyError) as error:
        helper.execute_venues_gsi_change_set(
            CHANGE_SET_ARN,
            approved=True,
        )

    assert expected_diagnostic in str(error.value)
    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_execute_venues_gsi_requires_update_complete_stack() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    change_set_id = helper.prepare_venues_gsi_change_set()
    cloudformation.stack_status = "CREATE_COMPLETE"

    with pytest.raises(MigrationSafetyError, match="UPDATE_COMPLETE"):
        helper.execute_venues_gsi_change_set(change_set_id, approved=True)

    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_execute_venues_gsi_rejects_wrong_submitted_template_without_deleting() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    change_set_id = helper.prepare_venues_gsi_change_set()
    cloudformation.submitted_template = json.dumps(original_template())

    with pytest.raises(MigrationSafetyError, match="template"):
        helper.execute_venues_gsi_change_set(change_set_id, approved=True)

    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_execute_venues_gsi_rejects_unexpected_resource_change_without_deleting() -> (
    None
):
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    change_set_id = helper.prepare_venues_gsi_change_set()
    cloudformation.changes.append(
        {
            "Type": "Resource",
            "ResourceChange": {
                "Action": "Modify",
                "LogicalResourceId": "FoundlyApiFunction",
                "ResourceType": "AWS::Lambda::Function",
            },
        }
    )

    with pytest.raises(MigrationSafetyError, match="exactly one"):
        helper.execute_venues_gsi_change_set(change_set_id, approved=True)

    assert cloudformation.deleted == []
    assert cloudformation.executed == []


def test_approved_venue_gsi_execution_waits_for_stack_and_index_active() -> None:
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    helper = migration(cloudformation, dynamodb)
    change_set_id = helper.prepare_venues_gsi_change_set()

    helper.execute_venues_gsi_change_set(
        change_set_id,
        approved=True,
        wait_timeout_seconds=60,
        poll_seconds=5,
    )

    assert cloudformation.executed == [
        {"StackName": "foundly-dev", "ChangeSetName": change_set_id}
    ]
    assert cloudformation.waiter.calls == [
        {
            "StackName": "foundly-dev",
            "WaiterConfig": {"Delay": 5, "MaxAttempts": 12},
        }
    ]
    assert dynamodb.calls == [TABLE_NAME, TABLE_NAME, TABLE_NAME]
    assert parse_template_body(cloudformation.live_template)["Resources"][
        "VenuesTable"
    ]["Properties"]["GlobalSecondaryIndexes"] == [VENUES_GSI1]


@pytest.mark.parametrize(
    ("arguments", "expected_table", "expected_index"),
    [
        (["--index-name", "GSI1"], TABLE_NAME, "GSI1"),
        (["--stage", "complete"], "foundly-dev-claims", "GSI5"),
    ],
)
def test_wait_active_cli_selects_the_requested_table_and_index(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    expected_table: str,
    expected_index: str,
) -> None:
    class ActiveIndexDynamoDB:
        def __init__(self) -> None:
            self.calls = []

        def describe_table(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "Table": {
                    "GlobalSecondaryIndexes": [
                        {"IndexName": expected_index, "IndexStatus": "ACTIVE"}
                    ]
                }
            }

    dynamodb = ActiveIndexDynamoDB()

    class FakeSession:
        def client(self, service_name: str):
            assert service_name == "dynamodb"
            return dynamodb

    monkeypatch.setattr(
        migration_module.boto3,
        "Session",
        lambda *, region_name: FakeSession(),
    )

    assert migration_module.main(["wait-active", *arguments]) == 0
    assert dynamodb.calls == [{"TableName": expected_table}]
    assert f"{expected_index} is ACTIVE on {expected_table}" in capsys.readouterr().out
