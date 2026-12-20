import argparse
import sys
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import boto3
from boto3.dynamodb.types import TypeSerializer


class BootstrapError(RuntimeError):
    pass


BOOTSTRAP_KEY = {
    "PK": "SYSTEM#PLATFORM_ADMIN_BOOTSTRAP",
    "SK": "INITIAL",
}


def bootstrap_platform_admin(
    *,
    stack_name: str,
    environment: str,
    target_user_sub: str,
    approved: bool,
    recover: bool,
    cloudformation: Any,
    cognito: Any,
    dynamodb: Any,
    dynamodb_client: Any,
    sts: Any,
) -> str:
    if not approved:
        raise BootstrapError("Pass --approve to authorize this operator action.")

    stack = cloudformation.describe_stacks(StackName=stack_name)["Stacks"][0]
    if stack.get("StackStatus") not in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}:
        raise BootstrapError(
            "CloudFormation stack must be stable before administrator bootstrap."
        )
    parameters = {
        item["ParameterKey"]: item["ParameterValue"] for item in stack["Parameters"]
    }
    if parameters.get("EnvironmentName") != environment:
        raise BootstrapError(
            "The requested environment does not match the deployed stack."
        )
    if target_user_sub != parameters.get("PlatformAdminBootstrapOperatorUserSub"):
        raise BootstrapError(
            "Target Cognito sub is not the configured trusted operator."
        )

    trusted_role_arn = parameters.get("PlatformAdminBootstrapOperatorRoleArn", "")
    caller = sts.get_caller_identity()
    if not _is_configured_assumed_role(caller.get("Arn", ""), trusted_role_arn):
        raise BootstrapError(
            "The current AWS role is not the configured bootstrap operator."
        )

    resources = _stack_resources(cloudformation, stack_name)
    user_pool_id = resources.get("FoundlyUserPool")
    users_table_name = resources.get("UsersTable")
    audit_table_name = resources.get("AuditEventsTable")
    if not user_pool_id or not users_table_name or not audit_table_name:
        raise BootstrapError("Stack is missing required Cognito or audit resources.")

    cognito_user = _find_cognito_user(cognito, user_pool_id, target_user_sub)
    if cognito_user is None:
        raise BootstrapError("Configured Cognito user does not exist.")
    attributes = {
        item["Name"]: item["Value"] for item in cognito_user.get("Attributes", [])
    }
    email = attributes.get("email")
    if (
        cognito_user.get("UserStatus") != "CONFIRMED"
        or attributes.get("email_verified", "").lower() != "true"
        or not email
    ):
        raise BootstrapError(
            "Configured Cognito user must be confirmed with a verified email."
        )

    users_table = dynamodb.Table(users_table_name)
    marker_response = users_table.get_item(Key=BOOTSTRAP_KEY, ConsistentRead=True)
    marker = marker_response.get("Item")
    existing_user_response = users_table.get_item(
        Key={"PK": f"USER#{target_user_sub}", "SK": "PROFILE"},
        ConsistentRead=True,
    )
    existing_user = existing_user_response.get("Item")

    if marker:
        if marker.get("bootstrap_user_sub") != target_user_sub:
            raise BootstrapError(
                "The initial Platform Admin is already assigned to another user."
            )
        if existing_user and existing_user.get("application_role") == "PLATFORM_ADMIN":
            return "Platform Admin bootstrap is already complete."
        if not recover:
            raise BootstrapError(
                "Use --recover to restore the configured initial administrator."
            )
        other_admins = [
            item
            for item in _list_platform_admins(users_table)
            if item.get("user_id") != target_user_sub
        ]
        if other_admins:
            raise BootstrapError(
                "Another Platform Admin exists; recovery will not replace it."
            )
        _recover_profile(
            dynamodb_client,
            users_table_name,
            audit_table_name,
            target_user_sub,
            email,
            attributes.get("name", email),
            caller["Arn"],
        )
        return "Configured initial Platform Admin profile recovered."

    if recover:
        raise BootstrapError("--recover requires an existing bootstrap marker.")
    if _list_platform_admins(users_table):
        raise BootstrapError(
            "An existing Platform Admin was found; refusing to overwrite."
        )

    _create_initial_admin(
        dynamodb_client,
        users_table_name,
        audit_table_name,
        target_user_sub,
        email,
        attributes.get("name", email),
        caller["Arn"],
    )
    return "Initial Platform Admin bootstrapped successfully."


def _find_cognito_user(
    cognito: Any, user_pool_id: str, user_sub: str
) -> dict[str, Any] | None:
    response = cognito.list_users(
        UserPoolId=user_pool_id,
        Filter=f'sub = "{user_sub}"',
        Limit=2,
    )
    matches = [
        user
        for user in response.get("Users", [])
        if any(
            attribute["Name"] == "sub" and attribute["Value"] == user_sub
            for attribute in user.get("Attributes", [])
        )
    ]
    if len(matches) > 1:
        raise BootstrapError("Cognito returned multiple users for the configured sub.")
    return matches[0] if matches else None


def _stack_resources(cloudformation: Any, stack_name: str) -> dict[str, str]:
    resources: dict[str, str] = {}
    token = None
    while True:
        params: dict[str, Any] = {"StackName": stack_name}
        if token:
            params["NextToken"] = token
        response = cloudformation.list_stack_resources(**params)
        resources.update(
            {
                item["LogicalResourceId"]: item["PhysicalResourceId"]
                for item in response.get("StackResourceSummaries", [])
                if item.get("PhysicalResourceId")
            }
        )
        token = response.get("NextToken")
        if not token:
            return resources


def _list_platform_admins(table: Any) -> list[dict[str, Any]]:
    admins: list[dict[str, Any]] = []
    params: dict[str, Any] = {
        "FilterExpression": "#role = :admin",
        "ExpressionAttributeNames": {"#role": "application_role"},
        "ExpressionAttributeValues": {":admin": "PLATFORM_ADMIN"},
    }
    while True:
        response = table.scan(**params)
        admins.extend(response.get("Items", []))
        token = response.get("LastEvaluatedKey")
        if not token:
            return admins
        params["ExclusiveStartKey"] = token


def _create_initial_admin(
    dynamodb_client: Any,
    users_table_name: str,
    audit_table_name: str,
    user_sub: str,
    email: str,
    display_name: str,
    actor_arn: str,
) -> None:
    now = datetime.now(UTC).isoformat()
    serializer = TypeSerializer()
    update = {
        "TableName": users_table_name,
        "Key": _serialize(
            serializer,
            {"PK": f"USER#{user_sub}", "SK": "PROFILE"},
        ),
        "UpdateExpression": (
            "SET user_id = :user_id, email = :email, display_name = :name, "
            "application_role = :admin, updated_at = :now, "
            "created_at = if_not_exists(created_at, :now) "
            "REMOVE authorised_venue_ids, authorised_organization_ids"
        ),
        "ConditionExpression": "attribute_not_exists(PK) OR application_role = :member",
        "ExpressionAttributeValues": _serialize(
            serializer,
            {
                ":user_id": user_sub,
                ":email": email,
                ":name": display_name,
                ":admin": "PLATFORM_ADMIN",
                ":member": "MEMBER",
                ":now": now,
            },
        ),
    }
    marker = {
        **BOOTSTRAP_KEY,
        "bootstrap_user_sub": user_sub,
        "created_at": now,
    }
    dynamodb_client.transact_write_items(
        TransactItems=[
            {"Update": update},
            {
                "Put": {
                    "TableName": users_table_name,
                    "Item": _serialize(serializer, marker),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
            {
                "Put": {
                    "TableName": audit_table_name,
                    "Item": _audit_item(
                        serializer,
                        actor_arn,
                        user_sub,
                        "PLATFORM_ADMIN_BOOTSTRAPPED",
                        now,
                    ),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
        ]
    )


def _recover_profile(
    dynamodb_client: Any,
    users_table_name: str,
    audit_table_name: str,
    user_sub: str,
    email: str,
    display_name: str,
    actor_arn: str,
) -> None:
    now = datetime.now(UTC).isoformat()
    serializer = TypeSerializer()
    dynamodb_client.transact_write_items(
        TransactItems=[
            {
                "ConditionCheck": {
                    "TableName": users_table_name,
                    "Key": _serialize(serializer, BOOTSTRAP_KEY),
                    "ConditionExpression": "bootstrap_user_sub = :user_sub",
                    "ExpressionAttributeValues": _serialize(
                        serializer,
                        {":user_sub": user_sub},
                    ),
                }
            },
            {
                "Update": {
                    "TableName": users_table_name,
                    "Key": _serialize(
                        serializer,
                        {"PK": f"USER#{user_sub}", "SK": "PROFILE"},
                    ),
                    "UpdateExpression": (
                        "SET user_id = :user_id, email = :email, display_name = :name, "
                        "application_role = :admin, updated_at = :now, "
                        "created_at = if_not_exists(created_at, :now) "
                        "REMOVE authorised_venue_ids, authorised_organization_ids"
                    ),
                    "ConditionExpression": (
                        "attribute_not_exists(PK) OR application_role = :member"
                    ),
                    "ExpressionAttributeValues": _serialize(
                        serializer,
                        {
                            ":user_id": user_sub,
                            ":email": email,
                            ":name": display_name,
                            ":admin": "PLATFORM_ADMIN",
                            ":member": "MEMBER",
                            ":now": now,
                        },
                    ),
                }
            },
            {
                "Put": {
                    "TableName": audit_table_name,
                    "Item": _audit_item(
                        serializer,
                        actor_arn,
                        user_sub,
                        "PLATFORM_ADMIN_BOOTSTRAP_RECOVERED",
                        now,
                    ),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
        ]
    )


def _audit_item(
    serializer: TypeSerializer,
    actor_arn: str,
    user_sub: str,
    event_type: str,
    timestamp: str,
) -> dict[str, dict[str, Any]]:
    event_id = str(uuid4())
    return _serialize(
        serializer,
        {
            "PK": "ENTITY#PLATFORM_ADMIN_BOOTSTRAP",
            "SK": f"EVENT#{timestamp}#{event_id}",
            "event_id": event_id,
            "entity_id": "PLATFORM_ADMIN_BOOTSTRAP",
            "actor_id": actor_arn,
            "event_type": event_type,
            "previous_status": None,
            "new_status": "PLATFORM_ADMIN",
            "metadata": {"user_sub": user_sub},
            "timestamp": timestamp,
        },
    )


def _serialize(serializer: TypeSerializer, values: dict[str, Any]) -> dict[str, Any]:
    return {key: serializer.serialize(value) for key, value in values.items()}


def _is_configured_assumed_role(caller_arn: str, configured_role_arn: str) -> bool:
    caller_parts = caller_arn.split(":", 5)
    configured_parts = configured_role_arn.split(":", 5)
    if len(caller_parts) != 6 or len(configured_parts) != 6:
        return False
    caller_resource = caller_parts[5].split("/")
    configured_resource = configured_parts[5].split("/")
    return (
        caller_parts[0] == configured_parts[0]
        and caller_parts[4] == configured_parts[4]
        and caller_parts[2] == "sts"
        and caller_resource[0] == "assumed-role"
        and configured_parts[2] == "iam"
        and configured_resource[0] == "role"
        and len(caller_resource) >= 3
        and caller_resource[1] == configured_resource[-1]
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Provision Foundly's initial Platform Admin."
    )
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--environment", choices=("dev", "test", "prod"), required=True)
    parser.add_argument("--target-sub", required=True)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--recover", action="store_true")
    parser.add_argument("--region")
    args = parser.parse_args()
    session = boto3.Session(region_name=args.region)
    try:
        result = bootstrap_platform_admin(
            stack_name=args.stack_name,
            environment=args.environment,
            target_user_sub=args.target_sub,
            approved=args.approve,
            recover=args.recover,
            cloudformation=session.client("cloudformation"),
            cognito=session.client("cognito-idp"),
            dynamodb=session.resource("dynamodb"),
            dynamodb_client=session.client("dynamodb"),
            sts=session.client("sts"),
        )
    except BootstrapError as error:
        print(f"Bootstrap refused: {error}", file=sys.stderr)
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
