import pytest

from infra.bootstrap_platform_admin import (
    BOOTSTRAP_KEY,
    BootstrapError,
    bootstrap_platform_admin,
)

TRUSTED_ROLE = "arn:aws:iam::123456789012:role/FoundlyBootstrapOperator"
TRUSTED_USER_SUB = "cognito-sub-123"


class FakeCloudFormation:
    def __init__(self, environment="dev"):
        self.environment = environment

    def describe_stacks(self, **_kwargs):
        return {
            "Stacks": [
                {
                    "StackStatus": "UPDATE_COMPLETE",
                    "Parameters": [
                        {
                            "ParameterKey": "EnvironmentName",
                            "ParameterValue": self.environment,
                        },
                        {
                            "ParameterKey": "PlatformAdminBootstrapOperatorRoleArn",
                            "ParameterValue": TRUSTED_ROLE,
                        },
                        {
                            "ParameterKey": "PlatformAdminBootstrapOperatorUserSub",
                            "ParameterValue": TRUSTED_USER_SUB,
                        },
                    ],
                }
            ]
        }

    def list_stack_resources(self, **_kwargs):
        return {
            "StackResourceSummaries": [
                {
                    "LogicalResourceId": "FoundlyUserPool",
                    "PhysicalResourceId": "pool-id",
                },
                {"LogicalResourceId": "UsersTable", "PhysicalResourceId": "users"},
                {
                    "LogicalResourceId": "AuditEventsTable",
                    "PhysicalResourceId": "audit",
                },
            ]
        }


class FakeCognito:
    def __init__(self, include_user=True):
        self.include_user = include_user

    def list_users(self, **kwargs):
        assert kwargs["Filter"] == f'sub = "{TRUSTED_USER_SUB}"'
        if not self.include_user:
            return {"Users": []}
        return {
            "Users": [
                {
                    "UserStatus": "CONFIRMED",
                    "Attributes": [
                        {"Name": "sub", "Value": TRUSTED_USER_SUB},
                        {"Name": "email", "Value": "trusted@example.com"},
                        {"Name": "email_verified", "Value": "true"},
                        {"Name": "name", "Value": "Trusted Operator"},
                    ],
                }
            ]
        }


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, *, Key, **_kwargs):
        return (
            {"Item": self.items[tuple(Key.values())]}
            if tuple(Key.values()) in self.items
            else {}
        )

    def scan(self, **_kwargs):
        return {
            "Items": [
                item
                for item in self.items.values()
                if item.get("application_role") == "PLATFORM_ADMIN"
            ]
        }


class FakeDynamo:
    def __init__(self):
        self.tables = {"users": FakeTable()}
        self.transactions = []

    def Table(self, name):
        return self.tables[name]

    def transact_write_items(self, **kwargs):
        self.transactions.append(kwargs)


class FakeSTS:
    def __init__(
        self,
        role="arn:aws:sts::123456789012:assumed-role/FoundlyBootstrapOperator/session-1",
    ):
        self.role = role

    def get_caller_identity(self):
        return {"Arn": self.role}


def invoke(
    *,
    environment="dev",
    include_user=True,
    sts=None,
    dynamodb=None,
    approved=True,
    recover=False,
):
    dynamodb = dynamodb or FakeDynamo()
    result = bootstrap_platform_admin(
        stack_name="foundly-dev",
        environment=environment,
        target_user_sub=TRUSTED_USER_SUB,
        approved=approved,
        recover=recover,
        cloudformation=FakeCloudFormation(environment),
        cognito=FakeCognito(include_user),
        dynamodb=dynamodb,
        dynamodb_client=dynamodb,
        sts=sts or FakeSTS(),
    )
    return result, dynamodb


def test_initial_bootstrap_requires_explicit_approval_and_audits_atomic_update():
    with pytest.raises(BootstrapError, match="--approve"):
        invoke(approved=False)

    result, dynamodb = invoke()
    assert result == "Initial Platform Admin bootstrapped successfully."
    transaction = dynamodb.transactions[0]["TransactItems"]
    assert [next(iter(action)) for action in transaction] == ["Update", "Put", "Put"]
    assert transaction[0]["Update"]["ConditionExpression"] == (
        "attribute_not_exists(PK) OR application_role = :member"
    )
    assert transaction[1]["Put"]["Item"]["bootstrap_user_sub"] == {
        "S": TRUSTED_USER_SUB
    }
    assert transaction[2]["Put"]["Item"]["event_type"] == {
        "S": "PLATFORM_ADMIN_BOOTSTRAPPED"
    }


def test_bootstrap_refuses_wrong_operator_environment_or_missing_cognito_user():
    with pytest.raises(BootstrapError, match="current AWS role"):
        invoke(sts=FakeSTS("arn:aws:sts::123456789012:assumed-role/OtherRole/session"))
    with pytest.raises(BootstrapError, match="does not match"):
        bootstrap_platform_admin(
            stack_name="foundly-dev",
            environment="prod",
            target_user_sub=TRUSTED_USER_SUB,
            approved=True,
            recover=False,
            cloudformation=FakeCloudFormation("dev"),
            cognito=FakeCognito(),
            dynamodb=FakeDynamo(),
            dynamodb_client=FakeDynamo(),
            sts=FakeSTS(),
        )
    with pytest.raises(BootstrapError, match="does not exist"):
        invoke(include_user=False)


def test_existing_administrator_cannot_be_overwritten_and_same_admin_is_idempotent():
    dynamodb = FakeDynamo()
    dynamodb.tables["users"].items[("USER#existing-admin", "PROFILE")] = {
        "application_role": "PLATFORM_ADMIN",
        "user_id": "existing-admin",
    }
    with pytest.raises(BootstrapError, match="refusing to overwrite"):
        invoke(dynamodb=dynamodb)
    assert not dynamodb.transactions

    result, idempotent_store = invoke()
    idempotent_store.tables["users"].items[tuple(BOOTSTRAP_KEY.values())] = {
        **BOOTSTRAP_KEY,
        "bootstrap_user_sub": TRUSTED_USER_SUB,
    }
    idempotent_store.tables["users"].items[(f"USER#{TRUSTED_USER_SUB}", "PROFILE")] = {
        "application_role": "PLATFORM_ADMIN",
        "user_id": TRUSTED_USER_SUB,
    }
    idempotent_store.transactions.clear()
    result = bootstrap_platform_admin(
        stack_name="foundly-dev",
        environment="dev",
        target_user_sub=TRUSTED_USER_SUB,
        approved=True,
        recover=False,
        cloudformation=FakeCloudFormation(),
        cognito=FakeCognito(),
        dynamodb=idempotent_store,
        dynamodb_client=idempotent_store,
        sts=FakeSTS(),
    )
    assert result == "Platform Admin bootstrap is already complete."
    assert not idempotent_store.transactions


def test_recovery_restores_only_the_configured_initial_user():
    dynamodb = FakeDynamo()
    dynamodb.tables["users"].items[tuple(BOOTSTRAP_KEY.values())] = {
        **BOOTSTRAP_KEY,
        "bootstrap_user_sub": TRUSTED_USER_SUB,
    }
    result, _ = invoke(dynamodb=dynamodb, recover=True)
    assert result == "Configured initial Platform Admin profile recovered."
    actions = dynamodb.transactions[0]["TransactItems"]
    assert [next(iter(action)) for action in actions] == [
        "ConditionCheck",
        "Update",
        "Put",
    ]
    assert actions[0]["ConditionCheck"]["ConditionExpression"] == (
        "bootstrap_user_sub = :user_sub"
    )
