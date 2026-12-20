import ast
import re
from pathlib import Path
from urllib.parse import urlsplit

from infra.claims_gsi_migrate import (
    CORS_ADDITIONAL_WEB_ORIGIN,
    CORS_ORIGIN_JOIN,
    CORS_WEB_ORIGIN,
    parse_template_body,
    validate_claims_arns_detached,
)

TEMPLATE = Path(__file__).parents[1] / "template.yaml"


def _parameter_default(template: str, name: str) -> str:
    match = re.search(
        rf"(?m)^  {re.escape(name)}:\n    Type: String\n    Default: ([^\n]+)$",
        template,
    )
    assert match is not None, f"Missing string parameter default: {name}"
    return match.group(1)


def test_frontend_origins_are_raw_https_urls() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    web_origin = _parameter_default(template, "WebOrigin")
    additional_origins = _parameter_default(template, "AdditionalWebOrigin").split(",")

    assert web_origin == "https://main.d1h6x2ar0lufg9.amplifyapp.com"
    assert additional_origins == [
        "https://main.d231r4qzom1ynt.amplifyapp.com",
        "https://foundly-github.amplify.app",
        "https://foundly.amplify.app",
    ]

    for origin in [web_origin, *additional_origins]:
        parsed = urlsplit(origin)
        assert parsed.scheme == "https"
        assert parsed.netloc
        assert parsed.path == ""
        assert not re.search(r"[\[\]()<>\s]", origin)


def test_http_api_cors_uses_literal_origins_and_lambda_uses_parameter_join() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    resources = template["Resources"]
    api_cors = resources["FoundlyHttpApi"]["Properties"]["CorsConfiguration"]
    function_cors = resources["FoundlyApiFunction"]["Properties"]["Environment"][
        "Variables"
    ]["CORS_ORIGINS"]
    expected_origins = [CORS_WEB_ORIGIN, *CORS_ADDITIONAL_WEB_ORIGIN.split(",")]

    assert api_cors["AllowOrigins"] == expected_origins
    assert not isinstance(api_cors["AllowOrigins"], dict)
    assert function_cors == CORS_ORIGIN_JOIN
    assert f"{CORS_WEB_ORIGIN},{CORS_ADDITIONAL_WEB_ORIGIN}" == ",".join(
        expected_origins
    )


def test_claim_table_declares_only_required_gsis_and_key_attributes() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    claims_table = template.split("  ClaimsTable:\n", 1)[1].split(
        "\n  AuditEventsTable:", 1
    )[0]
    index_names = re.findall(r"(?m)^        - IndexName: (GSI\d+)$", claims_table)

    assert index_names == ["GSI2", "GSI4", "GSI5"]
    for attribute in ("GSI2PK", "GSI2SK", "GSI4PK", "GSI4SK", "GSI5PK", "GSI5SK"):
        assert f"AttributeName: {attribute}" in claims_table


def test_venues_table_declares_gsi1_after_isolated_migration() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    venue_properties = template["Resources"]["VenuesTable"]["Properties"]

    assert venue_properties["GlobalSecondaryIndexes"] == [
        {
            "IndexName": "GSI1",
            "KeySchema": [
                {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
        },
    ]


def test_claims_iam_policy_uses_deterministic_partition_aware_arns() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    policies = template["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"]
    statements = [statement for policy in policies for statement in policy["Statement"]]
    table_statement = next(
        statement
        for statement in statements
        if "dynamodb:ConditionCheckItem" in statement.get("Action", [])
        and "${EnvironmentName}-claims" in repr(statement.get("Resource", []))
    )

    assert table_statement["Action"] == [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:Query",
        "dynamodb:DeleteItem",
        "dynamodb:ConditionCheckItem",
    ]
    claim_table_arn = (
        "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:"
        "table/${ProjectName}-${EnvironmentName}-claims"
    )
    assert table_statement["Resource"] == {"Fn::Sub": claim_table_arn}
    claim_index_arns = [
        {"Fn::Sub": f"{claim_table_arn}/index/{index_name}"}
        for index_name in ("GSI2", "GSI4", "GSI5")
    ]
    claim_index_statement = next(
        statement
        for statement in statements
        if statement.get("Resource") == claim_index_arns
    )
    assert claim_index_statement["Action"] == ["dynamodb:Query"]
    validate_claims_arns_detached(template)


def test_application_iam_scopes_table_writes_and_index_queries() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    policies = template["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"]
    statements = [statement for policy in policies for statement in policy["Statement"]]

    def statement_for(resource: dict) -> dict:
        matches = [
            statement for statement in statements if statement["Resource"] == resource
        ]
        assert len(matches) == 1
        return matches[0]

    expected_actions = {
        "reports_table": [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:UpdateItem",
            "dynamodb:ConditionCheckItem",
        ],
        "reports_index": ["dynamodb:Query"],
        "venues_table": [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
        ],
        "venues_index": ["dynamodb:Query"],
        "audit_table": [
            "dynamodb:PutItem",
            "dynamodb:Query",
        ],
        "users_table": [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:UpdateItem",
        ],
        "applications_table": [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:UpdateItem",
        ],
        "applications_index": ["dynamodb:Query"],
        "organizations_table": ["dynamodb:GetItem", "dynamodb:PutItem"],
        "outbox_table": [
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:UpdateItem",
        ],
        "outbox_index": ["dynamodb:Query"],
    }
    expected_resources = {
        "reports_table": {"Fn::Sub": "${ReportsTable.Arn}"},
        "reports_index": [
            {"Fn::Sub": f"${{ReportsTable.Arn}}/index/{index_name}"}
            for index_name in ("GSI1", "GSI2", "GSI3")
        ],
        "venues_table": {"Fn::Sub": "${VenuesTable.Arn}"},
        "venues_index": {"Fn::Sub": "${VenuesTable.Arn}/index/GSI1"},
        "audit_table": {"Fn::Sub": "${AuditEventsTable.Arn}"},
        "users_table": {"Fn::Sub": "${UsersTable.Arn}"},
        "applications_table": {"Fn::Sub": "${OrganizationApplicationsTable.Arn}"},
        "applications_index": {
            "Fn::Sub": "${OrganizationApplicationsTable.Arn}/index/GSI1"
        },
        "organizations_table": {"Fn::Sub": "${OrganizationsTable.Arn}"},
        "outbox_table": {"Fn::Sub": "${EmailOutboxTable.Arn}"},
        "outbox_index": {"Fn::Sub": "${EmailOutboxTable.Arn}/index/GSI1"},
    }
    for name, resource in expected_resources.items():
        assert statement_for(resource)["Action"] == expected_actions[name]
    assert all(
        "/index/*" not in repr(statement.get("Resource", []))
        for statement in statements
    )

    assert all(
        "dynamodb:*" not in statement.get("Action", []) for statement in statements
    )
    assert all(
        "dynamodb:TransactWriteItems" not in statement.get("Action", [])
        for statement in statements
    )


def test_transaction_entries_are_authorized_on_each_participating_table() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    statements = template["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"][
        0
    ]["Statement"]
    table_arns = {
        "ClaimsTable": {
            "Fn::Sub": (
                "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:"
                "table/${ProjectName}-${EnvironmentName}-claims"
            )
        },
        "MatchesTable": {"Fn::Sub": "${MatchesTable.Arn}"},
        "ReportsTable": {"Fn::Sub": "${ReportsTable.Arn}"},
        "OrganizationApplicationsTable": {
            "Fn::Sub": "${OrganizationApplicationsTable.Arn}"
        },
        "VenuesTable": {"Fn::Sub": "${VenuesTable.Arn}"},
        "UsersTable": {"Fn::Sub": "${UsersTable.Arn}"},
        "AuditEventsTable": {"Fn::Sub": "${AuditEventsTable.Arn}"},
        "OrganizationsTable": {"Fn::Sub": "${OrganizationsTable.Arn}"},
        "EmailOutboxTable": {"Fn::Sub": "${EmailOutboxTable.Arn}"},
    }
    transaction_operations = {
        "DynamoDbReportRepository.create(idempotency)": [
            ("ReportsTable", "Put"),
            ("ReportsTable", "Put"),
        ],
        "DynamoDbClaimRepository.create_claim": [
            ("ClaimsTable", "Put"),
            ("ClaimsTable", "Put"),
            ("ClaimsTable", "Update"),
            ("ReportsTable", "ConditionCheck"),
        ],
        "DynamoDbClaimRepository.create_claim_with_match": [
            ("ClaimsTable", "Put"),
            ("ClaimsTable", "Put"),
            ("ClaimsTable", "Update"),
            ("ReportsTable", "ConditionCheck"),
            ("MatchesTable", "Update"),
            ("MatchesTable", "Update"),
        ],
        "DynamoDbClaimRepository.approve_claim_atomically": [
            ("ClaimsTable", "Update"),
            ("ClaimsTable", "Update"),
            ("ReportsTable", "Update"),
            ("ClaimsTable", "Update"),
        ],
        "DynamoDbClaimRepository.update_claim": [
            ("ClaimsTable", "Update"),
            ("ClaimsTable", "Update"),
        ],
        "DynamoDbClaimRepository.add_handover_session": [
            ("ClaimsTable", "Put"),
            ("ClaimsTable", "Put"),
            ("ReportsTable", "ConditionCheck"),
            ("ClaimsTable", "ConditionCheck"),
        ],
        "DynamoDbClaimRepository.complete_handover_atomically": [
            ("ClaimsTable", "Update"),
            ("ReportsTable", "Update"),
            ("ClaimsTable", "Delete"),
        ],
        "DynamoDbOrganizationApplicationRepository.create": [
            ("OrganizationApplicationsTable", "Put"),
            ("AuditEventsTable", "Put"),
            ("EmailOutboxTable", "Put"),
        ],
        "DynamoDbOrganizationApplicationRepository.rotate_verification_token": [
            ("OrganizationApplicationsTable", "Update"),
            ("AuditEventsTable", "Put"),
            ("EmailOutboxTable", "Put"),
        ],
        "DynamoDbOrganizationApplicationRepository.verify_email": [
            ("OrganizationApplicationsTable", "Update"),
            ("AuditEventsTable", "Put"),
            ("EmailOutboxTable", "Put"),
        ],
        "DynamoDbOrganizationApplicationRepository.approve": [
            ("OrganizationApplicationsTable", "Update"),
            ("OrganizationsTable", "Put"),
            ("UsersTable", "Update"),
            ("AuditEventsTable", "Put"),
            ("EmailOutboxTable", "Put"),
        ],
        "DynamoDbOrganizationApplicationRepository.reject": [
            ("OrganizationApplicationsTable", "Update"),
            ("AuditEventsTable", "Put"),
            ("EmailOutboxTable", "Put"),
        ],
    }
    permission_by_operation = {
        "Put": "dynamodb:PutItem",
        "Update": "dynamodb:UpdateItem",
        "Delete": "dynamodb:DeleteItem",
        "Get": "dynamodb:GetItem",
        "ConditionCheck": "dynamodb:ConditionCheckItem",
    }

    callsites = (
        TEMPLATE.parents[1]
        / "backend/app/infrastructure/aws/dynamodb_claim_repository.py",
        TEMPLATE.parents[1]
        / "backend/app/infrastructure/aws/dynamodb_report_repository.py",
    )
    call_count = 0
    for path in callsites:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        call_count += sum(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "transact_write_items"
            for node in ast.walk(tree)
        )
    assert call_count == 6
    organization_repository = (
        TEMPLATE.parents[1]
        / "backend/app/infrastructure/aws/dynamodb_organization_application_repository.py"
    )
    organization_tree = ast.parse(organization_repository.read_text(encoding="utf-8"))
    assert (
        sum(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "transact_write_items"
            for node in ast.walk(organization_tree)
        )
        == 1
    )

    for transaction_name, entries in transaction_operations.items():
        for table_name, operation in entries:
            resource = table_arns[table_name]
            matching_statements = [
                statement
                for statement in statements
                if statement.get("Resource") == resource
            ]
            assert len(matching_statements) == 1, transaction_name
            assert (
                permission_by_operation[operation] in matching_statements[0]["Action"]
            ), transaction_name

    for table_name in (
        "ClaimsTable",
        "ReportsTable",
        "OrganizationApplicationsTable",
        "VenuesTable",
        "UsersTable",
    ):
        resource = table_arns[table_name]
        matching_statements = [
            statement
            for statement in statements
            if statement.get("Resource") == resource
        ]
        assert len(matching_statements) == 1
        assert "dynamodb:GetItem" in matching_statements[0]["Action"]


def test_s3_cors_keeps_four_origins_and_working_upload_settings() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    cors_rules = template["Resources"]["FoundlyUploadsBucket"]["Properties"][
        "CorsConfiguration"
    ]["CorsRules"]

    assert cors_rules == [
        {
            "AllowedOrigins": {
                "Fn::Split": [
                    ",",
                    {"Fn::Sub": "${WebOrigin},${AdditionalWebOrigin}"},
                ]
            },
            "AllowedMethods": ["PUT"],
            "AllowedHeaders": ["*"],
            "ExposedHeaders": ["ETag"],
            "MaxAge": 300,
        }
    ]
    assert [CORS_WEB_ORIGIN, *CORS_ADDITIONAL_WEB_ORIGIN.split(",")] == [
        "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        "https://main.d231r4qzom1ynt.amplifyapp.com",
        "https://foundly-github.amplify.app",
        "https://foundly.amplify.app",
    ]


def test_cognito_client_preserves_auth_flows_and_minimal_profile_attributes() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    client = template["Resources"]["FoundlyUserPoolClient"]["Properties"]

    assert client["ExplicitAuthFlows"] == [
        "ALLOW_USER_SRP_AUTH",
        "ALLOW_REFRESH_TOKEN_AUTH",
    ]
    assert client["ReadAttributes"] == ["email", "email_verified", "name"]
    assert client["WriteAttributes"] == ["email", "name"]
    assert not {
        "custom:application_role",
        "custom:authorised_venue_ids",
    } & set(client["WriteAttributes"])
    assert "CallbackURLs" not in client
    assert "LogoutURLs" not in client
    assert "AllowedOAuthFlows" not in client
    assert "AllowedOAuthScopes" not in client
    assert "SupportedIdentityProviders" not in client


def test_reports_ttl_is_configured_for_expiry_marker_attribute() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    ttl = template["Resources"]["ReportsTable"]["Properties"]["TimeToLiveSpecification"]

    assert ttl == {"AttributeName": "expires_at", "Enabled": True}


def test_organization_applications_table_has_private_status_index() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    properties = template["Resources"]["OrganizationApplicationsTable"]["Properties"]

    assert properties["KeySchema"] == [
        {"AttributeName": "PK", "KeyType": "HASH"},
        {"AttributeName": "SK", "KeyType": "RANGE"},
    ]
    assert properties["GlobalSecondaryIndexes"] == [
        {
            "IndexName": "GSI1",
            "KeySchema": [
                {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
        }
    ]


def test_organizations_and_email_outbox_are_separate_and_retained_safely() -> None:
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    resources = template["Resources"]
    organization = resources["OrganizationsTable"]["Properties"]
    outbox = resources["EmailOutboxTable"]["Properties"]

    assert organization["KeySchema"] == [
        {"AttributeName": "PK", "KeyType": "HASH"},
        {"AttributeName": "SK", "KeyType": "RANGE"},
    ]
    assert organization["GlobalSecondaryIndexes"] == [
        {
            "IndexName": "GSI1",
            "KeySchema": [
                {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
        }
    ]
    assert outbox["TimeToLiveSpecification"] == {
        "AttributeName": "expires_at",
        "Enabled": True,
    }
    assert outbox["GlobalSecondaryIndexes"][0]["IndexName"] == "GSI1"
    worker = resources["FoundlyEmailNotificationWorkerFunction"]["Properties"]
    assert worker["Handler"] == "app.notification_worker.handler"
    assert worker["Events"]["RetryPendingNotifications"]["Properties"]["Schedule"] == (
        "rate(1 minute)"
    )


def test_private_organization_document_lifecycle_cleans_staged_uploads_and_retains_records():
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    rules = template["Resources"]["FoundlyUploadsBucket"]["Properties"][
        "LifecycleConfiguration"
    ]["Rules"]
    retention = {
        rule["Id"]: rule for rule in rules if rule["Id"] != "RemoveIncompleteUploads"
    }
    assert retention["ExpireAbandonedOrganizationDocuments"]["ExpirationInDays"] == 7
    assert retention["RetainSubmittedOrganizationDocuments"]["ExpirationInDays"] == 2555
    assert retention["RetainApprovedOrganizationDocuments"]["ExpirationInDays"] == 2555
    assert retention["ExpireRejectedOrganizationDocuments"]["ExpirationInDays"] == 90
    assert all(
        rule["Prefix"] == "organization-submissions/" for rule in retention.values()
    )
    assert {rule_id: rule["TagFilters"] for rule_id, rule in retention.items()} == {
        "ExpireAbandonedOrganizationDocuments": [
            {"Key": "lifecycle", "Value": "staged"}
        ],
        "RetainSubmittedOrganizationDocuments": [
            {"Key": "lifecycle", "Value": "submitted"}
        ],
        "RetainApprovedOrganizationDocuments": [
            {"Key": "lifecycle", "Value": "approved"}
        ],
        "ExpireRejectedOrganizationDocuments": [
            {"Key": "lifecycle", "Value": "rejected"}
        ],
    }


def test_onboarding_email_configuration_is_required_and_verify_route_is_public() -> (
    None
):
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    parameters = template["Parameters"]
    assert parameters["SesFromEmail"]["Type"] == "String"
    assert parameters["PlatformAdminVerificationEmail"]["Type"] == "String"
    assert "Default" not in parameters["SesFromEmail"]
    assert "Default" not in parameters["PlatformAdminVerificationEmail"]

    function = template["Resources"]["FoundlyApiFunction"]["Properties"]
    assert function["Environment"]["Variables"]["SES_FROM_EMAIL"] == {
        "Ref": "SesFromEmail"
    }
    assert function["Environment"]["Variables"][
        "PLATFORM_ADMIN_VERIFICATION_EMAIL"
    ] == {"Ref": "PlatformAdminVerificationEmail"}
    verify_event = function["Events"]["VerifyOrganizationEmail"]["Properties"]
    assert verify_event["Path"] == (
        "/api/v1/organization-applications/{application_id}/verify-email"
    )
    assert verify_event["Auth"] == {"Authorizer": "NONE"}


def test_onboarding_iam_is_scoped_to_private_documents_and_configured_ses_identity() -> (
    None
):
    template = parse_template_body(TEMPLATE.read_text(encoding="utf-8"))
    statements = template["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"][
        0
    ]["Statement"]
    s3_statement = next(
        statement
        for statement in statements
        if statement.get("Resource")
        == {"Fn::Sub": "${FoundlyUploadsBucket.Arn}/organization-submissions/*"}
    )
    assert s3_statement["Action"] == [
        "s3:PutObject",
        "s3:GetObject",
        "s3:PutObjectTagging",
    ]
    ses_statement = next(
        statement for statement in statements if "ses:SendEmail" in statement["Action"]
    )
    assert ses_statement["Action"] == ["ses:SendEmail"]
    assert ses_statement["Resource"] == {
        "Fn::Sub": (
            "arn:${AWS::Partition}:ses:${AWS::Region}:${AWS::AccountId}:"
            "identity/${SesFromEmail}"
        )
    }
