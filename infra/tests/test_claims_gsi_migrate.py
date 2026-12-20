import json
from collections import OrderedDict

import pytest
import yaml

from infra import claims_gsi_migrate as migration_module
from infra.claims_gsi_migrate import (
    CORS_ADDITIONAL_WEB_ORIGIN,
    CORS_ALLOW_ORIGINS,
    CORS_ORIGIN_JOIN,
    CORS_WEB_ORIGIN,
    ClaimsGsiMigration,
    MigrationSafetyError,
    build_cors_correction_template,
    build_cors_parameter_overrides,
    build_dependency_detachment_template,
    build_stage_template,
    parse_processed_api_body,
    parse_template_body,
    validate_cors_resource_changes,
    validate_dependency_detachment_changes,
    validate_processed_cors_transition,
    validate_resource_changes,
    wait_for_gsi_active,
)


def original_template() -> dict:
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Transform": "AWS::Serverless-2016-10-31",
        "Parameters": {"EnvironmentName": {"Type": "String", "Default": "dev"}},
        "Resources": {
            "ClaimsTable": {
                "Type": "AWS::DynamoDB::Table",
                "Properties": {
                    "TableName": {
                        "Fn::Sub": "${ProjectName}-${EnvironmentName}-claims"
                    },
                    "AttributeDefinitions": [
                        {"AttributeName": "PK", "AttributeType": "S"},
                        {"AttributeName": "SK", "AttributeType": "S"},
                    ],
                    "KeySchema": [
                        {"AttributeName": "PK", "KeyType": "HASH"},
                        {"AttributeName": "SK", "KeyType": "RANGE"},
                    ],
                    "BillingMode": "PAY_PER_REQUEST",
                },
            },
            "FoundlyApiFunction": {
                "Type": "AWS::Lambda::Function",
                "Properties": {
                    "Code": {"S3Bucket": "deployment-artifacts", "S3Key": "live.zip"},
                    "Role": {"Fn::GetAtt": "ExistingRole.Arn"},
                },
            },
            "ExistingRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {"RoleName": "foundly-live-role"},
            },
            "HttpApi": {
                "Type": "AWS::ApiGatewayV2::Api",
                "Properties": {"Name": "live-api"},
            },
            "UploadsBucket": {
                "Type": "AWS::S3::Bucket",
                "Properties": {"BucketName": "live"},
            },
            "UserPool": {
                "Type": "AWS::Cognito::UserPool",
                "Properties": {"UserPoolName": "live"},
            },
        },
    }


def cors_original_template() -> dict:
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Transform": "AWS::Serverless-2016-10-31",
        "Parameters": {
            "WebOrigin": {
                "Type": "String",
                "Default": "[Foundly](https://old.example)",
            },
            "ProjectName": {"Type": "String", "Default": "foundly"},
            "EnvironmentName": {"Type": "String", "Default": "dev"},
        },
        "Resources": {
            "FoundlyHttpApi": {
                "Type": "AWS::Serverless::HttpApi",
                "Properties": {
                    "CorsConfiguration": {
                        "AllowOrigins": {"Fn::Split": [",", {"Ref": "WebOrigin"}]},
                        "AllowMethods": ["GET", "POST"],
                        "AllowHeaders": ["Authorization", "Content-Type"],
                        "AllowCredentials": False,
                        "MaxAge": 600,
                    },
                    "Body": {"openapi": "3.0.1", "paths": {"/health": {}}},
                },
            },
            "FoundlyApiFunction": {
                "Type": "AWS::Serverless::Function",
                "Properties": {
                    "CodeUri": "../backend",
                    "Environment": {
                        "Variables": {
                            "KEEP": "unchanged",
                            "CORS_ORIGINS": {"Ref": "WebOrigin"},
                        }
                    },
                },
            },
            "FoundlyApiFunctionRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {"Policies": [{"PolicyName": "keep"}]},
            },
            "FoundlyUserPool": {
                "Type": "AWS::Cognito::UserPool",
                "Properties": {"UserPoolName": "keep"},
            },
            "FoundlyUploadsBucket": {
                "Type": "AWS::S3::Bucket",
                "Properties": {"BucketName": "keep"},
            },
            "ClaimsTable": {
                "Type": "AWS::DynamoDB::Table",
                "Properties": {"TableName": "keep"},
            },
        },
    }


def gsi_names(template: dict) -> list[str]:
    return [
        item["IndexName"]
        for item in template["Resources"]["ClaimsTable"]["Properties"].get(
            "GlobalSecondaryIndexes", []
        )
    ]


def dependency_template() -> dict:
    template = original_template()
    template["Parameters"]["ProjectName"] = {"Type": "String", "Default": "foundly"}
    function = template["Resources"]["FoundlyApiFunction"]
    function["Type"] = "AWS::Serverless::Function"
    function["Properties"].update(
        {
            "CodeUri": "../backend",
            "Handler": "app.lambda_handler.handler",
            "Environment": {"Variables": {"KEEP": "unchanged"}},
            "Policies": [
                {
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Action": [
                                "dynamodb:GetItem",
                                "dynamodb:PutItem",
                                "dynamodb:UpdateItem",
                                "dynamodb:Query",
                                "dynamodb:TransactWriteItems",
                            ],
                            "Resource": [{"Fn::Sub": "${ClaimsTable.Arn}"}],
                        },
                        {
                            "Effect": "Allow",
                            "Action": ["dynamodb:GetItem", "dynamodb:Query"],
                            "Resource": [
                                {"Fn::Sub": "${ReportsTable.Arn}"},
                                {"Fn::Sub": "${ReportsTable.Arn}/index/*"},
                            ],
                        },
                    ]
                }
            ],
        }
    )
    template["Resources"]["FoundlyHttpApi"] = {
        "Type": "AWS::Serverless::HttpApi",
        "Properties": {"StageName": "$default"},
    }
    return template


def dependency_detail(
    name: str,
    source: str,
    causing_entity: str | None = None,
    *,
    evaluation: str = "Static",
) -> dict:
    detail = {
        "Target": {
            "Attribute": "Properties",
            "Name": name,
            "RequiresRecreation": "Never",
        },
        "Evaluation": evaluation,
        "ChangeSource": source,
    }
    if causing_entity is not None:
        detail["CausingEntity"] = causing_entity
    return detail


def dependency_resource_change(
    logical_id: str,
    resource_type: str,
    details: list[dict],
    *,
    action: str = "Modify",
    replacement: str = "False",
) -> dict:
    return {
        "ResourceChange": {
            "Action": action,
            "LogicalResourceId": logical_id,
            "PhysicalResourceId": f"physical-{logical_id}",
            "ResourceType": resource_type,
            "Replacement": replacement,
            "Details": details,
        }
    }


def expected_dependency_changes() -> list[dict]:
    return [
        dependency_resource_change(
            "FoundlyApiFunctionRole",
            "AWS::IAM::Role",
            [dependency_detail("Policies", "DirectModification")],
        ),
        dependency_resource_change(
            "FoundlyApiFunction",
            "AWS::Lambda::Function",
            [
                dependency_detail(
                    "Role",
                    "ResourceAttribute",
                    "FoundlyApiFunctionRole.Arn",
                    evaluation="Dynamic",
                )
            ],
        ),
        dependency_resource_change(
            "FoundlyHttpApi",
            "AWS::ApiGatewayV2::Api",
            [
                dependency_detail(
                    "Body",
                    "ResourceAttribute",
                    "FoundlyApiFunction.Arn",
                    evaluation="Dynamic",
                )
            ],
        ),
    ]


def cors_resource_change(target_name: str = "Body") -> dict:
    return {
        "Type": "Resource",
        "ResourceChange": {
            "Action": "Modify",
            "LogicalResourceId": "FoundlyHttpApi",
            "PhysicalResourceId": "api-id",
            "ResourceType": "AWS::ApiGatewayV2::Api",
            "Replacement": "False",
            "Scope": ["Properties"],
            "Details": [
                {
                    "Target": {
                        "Attribute": "Properties",
                        "Name": target_name,
                        "RequiresRecreation": "Never",
                    },
                    "Evaluation": "Dynamic",
                    "ChangeSource": "DirectModification",
                },
                {
                    "Target": {
                        "Attribute": "Properties",
                        "Name": target_name,
                        "RequiresRecreation": "Never",
                    },
                    "Evaluation": "Dynamic",
                    "ChangeSource": "ResourceAttribute",
                    "CausingEntity": "FoundlyApiFunction.Arn",
                },
            ],
        },
    }


def cors_lambda_resource_change() -> dict:
    target = {
        "Attribute": "Properties",
        "Name": "Environment",
        "RequiresRecreation": "Never",
    }
    return {
        "Type": "Resource",
        "ResourceChange": {
            "Action": "Modify",
            "LogicalResourceId": "FoundlyApiFunction",
            "PhysicalResourceId": "function-arn",
            "ResourceType": "AWS::Lambda::Function",
            "Replacement": "False",
            "Scope": ["Properties"],
            "Details": [
                {
                    "Target": target.copy(),
                    "Evaluation": "Static",
                    "ChangeSource": "DirectModification",
                },
                {
                    "Target": target.copy(),
                    "Evaluation": "Dynamic",
                    "ChangeSource": "ParameterReference",
                    "CausingEntity": "WebOrigin",
                },
                {
                    "Target": target.copy(),
                    "Evaluation": "Dynamic",
                    "ChangeSource": "ParameterReference",
                    "CausingEntity": "AdditionalWebOrigin",
                },
            ],
        },
    }


def processed_cors_template() -> dict:
    template = {
        "Resources": {
            "FoundlyApiFunction": {
                "Type": "AWS::Lambda::Function",
                "Properties": {
                    "Code": {"S3Bucket": "deployment-artifacts", "S3Key": "live.zip"},
                    "Handler": "app.handler",
                    "Runtime": "python3.12",
                    "Role": {"Fn::GetAtt": ["FoundlyApiFunctionRole", "Arn"]},
                    "MemorySize": 512,
                    "Timeout": 30,
                    "Environment": {
                        "Variables": {
                            "KEEP": "unchanged",
                            "CORS_ORIGINS": {"Ref": "WebOrigin"},
                        }
                    },
                },
            },
            "FoundlyHttpApi": {
                "Type": "AWS::ApiGatewayV2::Api",
                "Properties": {
                    "Body": {
                        "openapi": "3.0.1",
                        "paths": {
                            "/health": {
                                "get": {
                                    "responses": {"200": {"description": "OK"}},
                                    "x-amazon-apigateway-integration": {
                                        "type": "aws_proxy",
                                        "uri": {"Fn::Sub": "${FoundlyApiFunction.Arn}"},
                                    },
                                }
                            }
                        },
                        "components": {
                            "securitySchemes": {
                                "FoundlyJwt": {
                                    "type": "oauth2",
                                    "x-amazon-apigateway-authorizer": {
                                        "type": "jwt",
                                        "jwtConfiguration": {
                                            "issuer": "https://issuer.example",
                                            "audience": ["foundly"],
                                        },
                                    },
                                }
                            }
                        },
                        "x-amazon-apigateway-cors": {
                            "allowOrigins": ["[Foundly](https://old.example)"],
                            "allowMethods": ["GET", "POST"],
                            "allowHeaders": ["Authorization", "Content-Type"],
                            "allowCredentials": False,
                            "maxAge": 600,
                        },
                    },
                },
            },
            "FoundlyApiFunctionRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {"Policies": [{"PolicyName": "keep"}]},
            },
            "FoundlyUploadsBucket": {
                "Type": "AWS::S3::Bucket",
                "Properties": {"BucketName": "keep"},
            },
        }
    }
    api_properties = template["Resources"]["FoundlyHttpApi"]["Properties"]
    body = api_properties["Body"]
    body["x-amazon-apigateway-cors"] = OrderedDict(
        body["x-amazon-apigateway-cors"].items()
    )
    api_properties["Body"] = OrderedDict(body.items())
    return template


def processed_cors_candidate() -> dict:
    template = processed_cors_template()
    template["Resources"]["FoundlyApiFunction"]["Properties"]["Environment"][
        "Variables"
    ]["CORS_ORIGINS"] = CORS_ORIGIN_JOIN
    template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"][
        "x-amazon-apigateway-cors"
    ]["allowOrigins"] = CORS_ALLOW_ORIGINS
    return template


def cors_parameter_values() -> dict[str, str]:
    return {
        "WebOrigin": CORS_WEB_ORIGIN,
        "AdditionalWebOrigin": CORS_ADDITIONAL_WEB_ORIGIN,
    }


class FakeCloudFormation:
    def __init__(self) -> None:
        self.live_template = json.dumps(
            build_dependency_detachment_template(dependency_template())
        )
        self.submitted_template = None
        self.live_processed_template = None
        self.submitted_processed_template = None
        self.created = []
        self.deleted = []
        self.get_template_calls = []
        self.stack_parameters = [
            {"ParameterKey": "EnvironmentName", "ParameterValue": "dev"},
            {"ParameterKey": "ProjectName", "ParameterValue": "foundly"},
            {"ParameterKey": "NoEchoSecret", "ParameterValue": "redacted"},
        ]
        self.changes = [
            {
                "ResourceChange": {
                    "Action": "Modify",
                    "LogicalResourceId": "ClaimsTable",
                    "PhysicalResourceId": "foundly-dev-claims",
                    "ResourceType": "AWS::DynamoDB::Table",
                    "Replacement": "False",
                }
            }
        ]

    def describe_stacks(self, **_kwargs):
        return {
            "Stacks": [
                {
                    "StackStatus": "UPDATE_COMPLETE",
                    "Parameters": self.stack_parameters,
                }
            ]
        }

    def describe_stack_resource(self, **_kwargs):
        return {
            "StackResourceDetail": {
                "LogicalResourceId": "ClaimsTable",
                "PhysicalResourceId": "foundly-dev-claims",
            }
        }

    def get_template(self, **kwargs):
        self.get_template_calls.append(kwargs)
        if "ChangeSetName" in kwargs:
            template = (
                self.submitted_processed_template
                if kwargs.get("TemplateStage") == "Processed"
                else self.submitted_template
            )
            return {"TemplateBody": template}
        if kwargs.get("TemplateStage") == "Processed":
            return {"TemplateBody": self.live_processed_template}
        return {"TemplateBody": self.live_template}

    def create_change_set(self, **kwargs):
        self.created.append(kwargs)
        self.submitted_template = kwargs["TemplateBody"]
        return {
            "Id": "arn:aws:cloudformation:ap-south-1:123456789012:changeSet/test/abc"
        }

    def describe_change_set(self, **_kwargs):
        return {"Status": "CREATE_COMPLETE", "Changes": self.changes}

    def delete_change_set(self, **kwargs):
        self.deleted.append(kwargs)


class FakeDynamoDB:
    def __init__(self, cloudformation: FakeCloudFormation) -> None:
        self._cloudformation = cloudformation
        self.overrides = {}

    def describe_table(self, **_kwargs):
        template = parse_template_body(self._cloudformation.live_template)
        properties = template["Resources"]["ClaimsTable"]["Properties"]
        table = {
            "Table": {
                "TableName": "foundly-dev-claims",
                "TableStatus": "ACTIVE",
                "AttributeDefinitions": properties["AttributeDefinitions"],
                "KeySchema": properties["KeySchema"],
                "GlobalSecondaryIndexes": [
                    {**index, "IndexStatus": "ACTIVE"}
                    for index in properties.get("GlobalSecondaryIndexes", [])
                ],
                "LocalSecondaryIndexes": properties.get("LocalSecondaryIndexes", []),
            }
        }
        table["Table"].update(self.overrides)
        return table


def test_yaml_cloudformation_intrinsics_are_parsed_as_json_intrinsics() -> None:
    template = parse_template_body(
        """
Resources:
  ClaimsTable:
    Type: AWS::DynamoDB::Table
    Properties:
      TableName: !Sub '${ProjectName}-${EnvironmentName}-claims'
      KeySchema:
        - AttributeName: PK
          KeyType: HASH
"""
    )

    assert (
        template["Resources"]["ClaimsTable"]["Properties"]["TableName"]["Fn::Sub"]
        == "${ProjectName}-${EnvironmentName}-claims"
    )


def test_stage_templates_add_only_the_next_gsi_and_preserve_every_other_resource() -> (
    None
):
    base = original_template()
    claimant = build_stage_template(base, "claimant")
    handover = build_stage_template(claimant, "claimant-and-handover")
    complete = build_stage_template(handover, "complete")

    assert gsi_names(claimant) == ["GSI2"]
    assert gsi_names(handover) == ["GSI2", "GSI4"]
    assert gsi_names(complete) == ["GSI2", "GSI4", "GSI5"]
    for template in (claimant, handover, complete):
        assert (
            template["Resources"]["FoundlyApiFunction"]
            == base["Resources"]["FoundlyApiFunction"]
        )
        assert (
            template["Resources"]["ExistingRole"] == base["Resources"]["ExistingRole"]
        )
        assert template["Resources"]["HttpApi"] == base["Resources"]["HttpApi"]
        assert (
            template["Resources"]["UploadsBucket"] == base["Resources"]["UploadsBucket"]
        )
        assert template["Resources"]["UserPool"] == base["Resources"]["UserPool"]

    for key in ("PK", "SK", "GSI2PK", "GSI2SK", "GSI4PK", "GSI4SK", "GSI5PK", "GSI5SK"):
        assert key in {
            definition["AttributeName"]
            for definition in complete["Resources"]["ClaimsTable"]["Properties"][
                "AttributeDefinitions"
            ]
        }


def test_dependency_detachment_uses_partition_aware_arns_and_limits_changes() -> None:
    original = dependency_template()
    candidate = build_dependency_detachment_template(original)
    original_function = original["Resources"]["FoundlyApiFunction"]["Properties"]
    candidate_function = candidate["Resources"]["FoundlyApiFunction"]["Properties"]
    statement = candidate_function["Policies"][0]["Statement"][0]

    assert statement["Action"] == [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:Query",
        "dynamodb:TransactWriteItems",
    ]
    assert statement["Resource"] == [
        {
            "Fn::Sub": (
                "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:"
                "table/${ProjectName}-${EnvironmentName}-claims"
            )
        },
        *[
            {
                "Fn::Sub": (
                    "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:"
                    f"table/${{ProjectName}}-${{EnvironmentName}}-claims/index/{index_name}"
                )
            }
            for index_name in ("GSI2", "GSI4", "GSI5")
        ],
    ]
    assert (
        candidate_function["Policies"][0]["Statement"][1]
        == original_function["Policies"][0]["Statement"][1]
    )
    assert candidate_function["CodeUri"] == original_function["CodeUri"]
    assert candidate_function["Environment"] == original_function["Environment"]
    assert candidate["Resources"]["ClaimsTable"] == original["Resources"]["ClaimsTable"]
    assert (
        candidate["Resources"]["FoundlyHttpApi"]
        == original["Resources"]["FoundlyHttpApi"]
    )
    assert candidate["Resources"]["UserPool"] == original["Resources"]["UserPool"]
    assert (
        candidate["Resources"]["UploadsBucket"]
        == original["Resources"]["UploadsBucket"]
    )


def test_cors_template_adds_four_raw_origins_and_only_changes_cors_inputs() -> None:
    original = cors_original_template()
    candidate = build_cors_correction_template(original)
    cors = candidate["Resources"]["FoundlyHttpApi"]["Properties"]["CorsConfiguration"]

    assert cors["AllowOrigins"] == CORS_ALLOW_ORIGINS
    assert isinstance(cors["AllowOrigins"], list)
    assert cors["AllowMethods"] == ["GET", "POST"]
    assert cors["AllowHeaders"] == ["Authorization", "Content-Type"]
    assert cors["AllowCredentials"] is False
    assert cors["MaxAge"] == 600
    assert candidate["Parameters"]["WebOrigin"] == {
        **original["Parameters"]["WebOrigin"],
        "Default": CORS_WEB_ORIGIN,
    }
    assert candidate["Parameters"]["AdditionalWebOrigin"] == {
        "Type": "String",
        "Default": CORS_ADDITIONAL_WEB_ORIGIN,
    }
    for logical_id, resource in original["Resources"].items():
        if logical_id not in {"FoundlyHttpApi", "FoundlyApiFunction"}:
            assert candidate["Resources"][logical_id] == resource
    assert (
        candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Environment"][
            "Variables"
        ]["KEEP"]
        == "unchanged"
    )
    assert candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Environment"][
        "Variables"
    ]["CORS_ORIGINS"] == {
        "Fn::Join": [",", [{"Ref": "WebOrigin"}, {"Ref": "AdditionalWebOrigin"}]]
    }
    assert (
        candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
        == original["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
    )

    stack = {
        "Parameters": [
            {
                "ParameterKey": "WebOrigin",
                "ParameterValue": "[Foundly](https://old.example)",
            },
            {"ParameterKey": "EnvironmentName", "ParameterValue": "dev"},
            {"ParameterKey": "ProjectName", "ParameterValue": "foundly"},
            {"ParameterKey": "NoEchoSecret", "ParameterValue": "redacted"},
        ]
    }
    overrides = build_cors_parameter_overrides(stack)
    override_values = {
        parameter["ParameterKey"]: parameter.get("ParameterValue")
        for parameter in overrides
    }
    assert override_values == {
        "WebOrigin": "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        "EnvironmentName": None,
        "ProjectName": None,
        "NoEchoSecret": None,
        "AdditionalWebOrigin": (
            "https://main.d231r4qzom1ynt.amplifyapp.com,"
            "https://foundly-github.amplify.app,https://foundly.amplify.app"
        ),
    }
    origins = [
        override_values["WebOrigin"],
        *override_values["AdditionalWebOrigin"].split(","),
    ]
    assert origins == [
        "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        "https://main.d231r4qzom1ynt.amplifyapp.com",
        "https://foundly-github.amplify.app",
        "https://foundly.amplify.app",
    ]
    assert all(not any(mark in origin for mark in "[]()") for origin in origins)


def test_cors_origin_constants_are_exact_raw_values() -> None:
    assert CORS_WEB_ORIGIN == "https://main.d1h6x2ar0lufg9.amplifyapp.com"
    assert CORS_ADDITIONAL_WEB_ORIGIN == (
        "https://main.d231r4qzom1ynt.amplifyapp.com,"
        "https://foundly-github.amplify.app,"
        "https://foundly.amplify.app"
    )


@pytest.mark.parametrize(
    ("origin", "markdown_character"),
    [
        (origin, markdown_character)
        for origin in (CORS_WEB_ORIGIN, CORS_ADDITIONAL_WEB_ORIGIN)
        for markdown_character in ("[", "]", "(", ")")
    ],
)
def test_cors_origin_constants_exclude_each_markdown_character(
    origin: str,
    markdown_character: str,
) -> None:
    assert markdown_character not in origin


@pytest.mark.parametrize(
    ("parameter_name", "markdown_marker"),
    [
        (parameter_name, marker)
        for parameter_name in ("WebOrigin", "AdditionalWebOrigin")
        for marker in "[]()"
    ],
)
def test_cors_parameter_builder_rejects_markdown_syntax(
    monkeypatch: pytest.MonkeyPatch,
    parameter_name: str,
    markdown_marker: str,
) -> None:
    stack = {
        "Parameters": [
            {"ParameterKey": "WebOrigin"},
            {"ParameterKey": "AdditionalWebOrigin"},
        ]
    }
    constant_name = (
        "CORS_WEB_ORIGIN"
        if parameter_name == "WebOrigin"
        else "CORS_ADDITIONAL_WEB_ORIGIN"
    )
    raw_value = getattr(migration_module, constant_name)
    monkeypatch.setattr(
        migration_module,
        constant_name,
        f"{raw_value}{markdown_marker}",
    )

    with pytest.raises(
        MigrationSafetyError,
        match=f"{parameter_name} contains invalid Markdown syntax",
    ):
        build_cors_parameter_overrides(stack)


def test_cors_template_corrects_existing_parameter_defaults_without_losing_metadata() -> (
    None
):
    original = cors_original_template()
    original["Parameters"]["WebOrigin"]["Description"] = "primary origin"
    original["Parameters"]["AdditionalWebOrigin"] = {
        "Type": "String",
        "Default": "[Other](https://old.example)",
        "Description": "additional origins",
    }

    candidate = build_cors_correction_template(original)

    assert candidate["Parameters"]["WebOrigin"] == {
        "Type": "String",
        "Default": CORS_WEB_ORIGIN,
        "Description": "primary origin",
    }
    assert candidate["Parameters"]["AdditionalWebOrigin"] == {
        "Type": "String",
        "Default": CORS_ADDITIONAL_WEB_ORIGIN,
        "Description": "additional origins",
    }


def test_processed_cors_transition_preserves_lambda_code_and_openapi_routes() -> None:
    original = processed_cors_template()
    candidate = processed_cors_candidate()

    validate_processed_cors_transition(original, candidate, cors_parameter_values())

    function = candidate["Resources"]["FoundlyApiFunction"]["Properties"]
    assert (
        function["Code"]
        == original["Resources"]["FoundlyApiFunction"]["Properties"]["Code"]
    )
    assert function["Environment"]["Variables"]["CORS_ORIGINS"] == CORS_ORIGIN_JOIN
    expected_origins = [
        CORS_WEB_ORIGIN,
        *CORS_ADDITIONAL_WEB_ORIGIN.split(","),
    ]
    assert cors_parameter_values() == {
        "WebOrigin": expected_origins[0],
        "AdditionalWebOrigin": ",".join(expected_origins[1:]),
    }
    body = candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
    original_body = original["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
    assert isinstance(body, OrderedDict)
    assert set(candidate["Resources"]["FoundlyHttpApi"]["Properties"]) == {"Body"}
    assert body["x-amazon-apigateway-cors"]["allowOrigins"] == CORS_ALLOW_ORIGINS
    assert body["paths"] == original_body["paths"]
    assert body["components"] == original_body["components"]


def test_processed_cors_comparison_handles_ordered_mapping_keys() -> None:
    candidate = processed_cors_candidate()
    properties = candidate["Resources"]["FoundlyHttpApi"]["Properties"]
    body = properties["Body"]
    cors = body["x-amazon-apigateway-cors"]
    cors = OrderedDict(reversed(list(cors.items())))
    properties["Body"] = OrderedDict(reversed(list(body.items())))
    properties["Body"]["x-amazon-apigateway-cors"] = cors

    validate_processed_cors_transition(
        processed_cors_template(), candidate, cors_parameter_values()
    )


def test_confirmed_processed_fixture_extracts_existing_malformed_origin() -> None:
    body = processed_cors_template()["Resources"]["FoundlyHttpApi"]["Properties"][
        "Body"
    ]

    parsed, origins = parse_processed_api_body(
        body,
        template_stage="Stack Processed",
    )

    assert parsed["x-amazon-apigateway-cors"]["allowOrigins"] == origins
    assert origins == ["[Foundly](https://old.example)"]


@pytest.mark.parametrize("representation", ["mapping", "json", "yaml"])
def test_processed_cors_transition_supports_openapi_body_representations(
    representation: str,
) -> None:
    original = processed_cors_template()
    candidate = processed_cors_candidate()
    for template in (original, candidate):
        body = template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
        if representation == "json":
            template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"] = json.dumps(
                json.loads(json.dumps(body))
            )
        elif representation == "yaml":
            template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"] = (
                yaml.safe_dump(
                    json.loads(json.dumps(body)),
                    sort_keys=False,
                )
            )

    validate_processed_cors_transition(original, candidate, cors_parameter_values())


def test_processed_cors_transition_rejects_intrinsic_api_allow_origins() -> None:
    candidate = processed_cors_candidate()
    candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"][
        "x-amazon-apigateway-cors"
    ]["allowOrigins"] = {
        "Fn::Split": [
            ",",
            {
                "Fn::Join": [
                    ",",
                    [{"Ref": "WebOrigin"}, {"Ref": "AdditionalWebOrigin"}],
                ]
            },
        ]
    }

    with pytest.raises(MigrationSafetyError, match="four literal approved raw URLs"):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )


def test_processed_cors_transition_rejects_malformed_origins() -> None:
    candidate = processed_cors_candidate()
    candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"][
        "x-amazon-apigateway-cors"
    ]["allowOrigins"] = ["[Foundly](https://old.example)"]

    with pytest.raises(MigrationSafetyError, match="four literal approved raw URLs"):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )

    malformed_parameters = cors_parameter_values()
    malformed_parameters["WebOrigin"] = "[Foundly](https://old.example)"
    with pytest.raises(MigrationSafetyError, match="invalid Markdown syntax"):
        validate_processed_cors_transition(
            processed_cors_template(), processed_cors_candidate(), malformed_parameters
        )


def test_processed_cors_transition_rejects_duplicate_origins() -> None:
    candidate = processed_cors_candidate()
    candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"][
        "x-amazon-apigateway-cors"
    ]["allowOrigins"] = [
        CORS_WEB_ORIGIN,
        CORS_WEB_ORIGIN,
        *CORS_ADDITIONAL_WEB_ORIGIN.split(","),
    ]

    with pytest.raises(MigrationSafetyError, match="four literal approved raw URLs"):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )


@pytest.mark.parametrize(
    ("remove_extension", "expected_diagnostic"),
    [
        (True, "CORS extension exists=False"),
        (False, "allowOrigins type=<missing>"),
    ],
)
def test_processed_api_parser_rejects_missing_cors_structure_with_diagnostics(
    remove_extension: bool,
    expected_diagnostic: str,
) -> None:
    body = processed_cors_candidate()["Resources"]["FoundlyHttpApi"]["Properties"][
        "Body"
    ]
    if remove_extension:
        body.pop("x-amazon-apigateway-cors")
    else:
        body["x-amazon-apigateway-cors"].pop("allowOrigins")

    with pytest.raises(MigrationSafetyError) as error:
        parse_processed_api_body(
            body,
            template_stage="ChangeSet Processed",
        )

    message = str(error.value)
    assert "template stage='ChangeSet Processed'" in message
    assert "LogicalResourceId='FoundlyHttpApi'" in message
    assert "Body Python type=OrderedDict" in message
    assert "Body keys=" in message
    assert expected_diagnostic in message
    assert "allowOrigins contents=" in message
    assert len(message) < 1500


def test_processed_api_parser_rejects_malformed_yaml_with_context() -> None:
    with pytest.raises(MigrationSafetyError) as error:
        parse_processed_api_body(
            "openapi: [unterminated",
            template_stage="ChangeSet Processed",
        )

    message = str(error.value)
    assert "Unable to parse Processed API Body" in message
    assert "template stage='ChangeSet Processed'" in message
    assert "Body Python type=str" in message
    assert "Body keys=<unavailable>" in message
    assert "CORS extension exists=False" in message
    assert "allowOrigins type=<missing>" in message


def test_processed_cors_transition_rejects_other_lambda_environment_changes() -> None:
    candidate = processed_cors_candidate()
    candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Environment"][
        "Variables"
    ]["EXTRA"] = "not-allowed"

    with pytest.raises(MigrationSafetyError, match="Lambda changed outside"):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )


@pytest.mark.parametrize(
    "mutate_body",
    [
        lambda body: body["paths"].update({"/unexpected": {"get": {}}}),
        lambda body: body["paths"]["/health"]["get"][
            "x-amazon-apigateway-integration"
        ].update({"uri": "arn:unexpected"}),
        lambda body: body["components"]["securitySchemes"]["FoundlyJwt"][
            "x-amazon-apigateway-authorizer"
        ]["jwtConfiguration"].update({"issuer": "https://unexpected.example"}),
    ],
)
def test_processed_cors_transition_rejects_non_cors_openapi_changes(
    mutate_body,
) -> None:
    candidate = processed_cors_candidate()
    mutate_body(candidate["Resources"]["FoundlyHttpApi"]["Properties"]["Body"])

    with pytest.raises(
        MigrationSafetyError, match="Processed API changed outside CORS"
    ):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )


def test_processed_cors_transition_rejects_lambda_code_change() -> None:
    candidate = processed_cors_candidate()
    candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Code"]["S3Key"] = (
        "other.zip"
    )

    with pytest.raises(MigrationSafetyError, match="Lambda changed outside"):
        validate_processed_cors_transition(
            processed_cors_template(), candidate, cors_parameter_values()
        )


def test_cors_resource_change_validator_accepts_expected_lambda_and_api_changes() -> (
    None
):
    validate_cors_resource_changes(
        [cors_lambda_resource_change(), cors_resource_change()]
    )


@pytest.mark.parametrize(
    "changes",
    [
        [
            cors_lambda_resource_change(),
            cors_resource_change(),
            dependency_resource_change("FoundlyApiFunctionRole", "AWS::IAM::Role", []),
        ],
        [cors_lambda_resource_change(), cors_resource_change("Code")],
        [
            {
                "ResourceChange": {
                    **cors_resource_change()["ResourceChange"],
                    "Replacement": "True",
                }
            },
            cors_lambda_resource_change(),
        ],
    ],
)
def test_cors_resource_change_validator_rejects_unrelated_or_unsafe_changes(
    changes: list[dict],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_cors_resource_changes(changes)


def test_cors_resource_change_validator_rejects_duplicate_resource_entries() -> None:
    with pytest.raises(
        MigrationSafetyError, match="Expected exactly two CORS resource changes"
    ):
        validate_cors_resource_changes(
            [
                cors_lambda_resource_change(),
                cors_resource_change(),
                cors_resource_change(),
            ]
        )


def test_cors_resource_change_validator_rejects_iam_or_s3_resource_changes() -> None:
    for unrelated in (
        dependency_resource_change("FoundlyApiFunctionRole", "AWS::IAM::Role", []),
        dependency_resource_change("FoundlyUploadsBucket", "AWS::S3::Bucket", []),
    ):
        with pytest.raises(MigrationSafetyError):
            validate_cors_resource_changes([cors_lambda_resource_change(), unrelated])


def test_resource_change_pagination_includes_first_page_once_and_follows_tokens() -> (
    None
):
    class PaginatedCloudFormation:
        def __init__(self) -> None:
            self.calls = []
            self.pages = {
                "page-1": {
                    "Changes": [dependency_resource_change("First", "Type::First", [])],
                    "NextToken": "page-2",
                },
                "page-2": {
                    "Changes": [
                        dependency_resource_change("Second", "Type::Second", [])
                    ]
                },
            }

        def describe_change_set(self, **kwargs):
            self.calls.append(kwargs)
            return self.pages[kwargs["NextToken"]]

    cloudformation = PaginatedCloudFormation()
    migration = ClaimsGsiMigration(cloudformation, FakeDynamoDB(FakeCloudFormation()))
    first_change = cors_resource_change()
    first_page = {"Changes": [first_change], "NextToken": "page-1"}

    result = migration._all_resource_changes(
        first_page,
        "change-set-id",
        "foundly-dev",
        wait_polls=1,
    )

    assert result.resource_changes == [
        first_change,
        dependency_resource_change("First", "Type::First", []),
        dependency_resource_change("Second", "Type::Second", []),
    ]
    assert result.entries_per_page == [1, 1, 1]
    assert result.entry_pages == [1, 2, 3]
    assert result.page_count == 3
    assert result.pagination_calls == 2
    assert result.describe_change_set_calls == 3
    assert [call["NextToken"] for call in cloudformation.calls] == ["page-1", "page-2"]


def test_two_resource_changes_report_each_entry_and_pagination_counts() -> None:
    class PaginatedCloudFormation:
        def describe_change_set(self, **_kwargs):
            return {
                "Changes": [
                    cors_resource_change(),
                    dependency_resource_change(
                        "FoundlyApiFunction",
                        "AWS::Lambda::Function",
                        [{"Target": {"Name": "Code"}}],
                    ),
                    dependency_resource_change(
                        "FoundlyUploadsBucket", "AWS::S3::Bucket", []
                    ),
                ]
            }

    migration = ClaimsGsiMigration(
        PaginatedCloudFormation(), FakeDynamoDB(FakeCloudFormation())
    )
    lambda_change = dependency_resource_change(
        "FoundlyApiFunction",
        "AWS::Lambda::Function",
        [{"Target": {"Name": "Code"}}],
    )
    s3_change = dependency_resource_change(
        "FoundlyUploadsBucket", "AWS::S3::Bucket", []
    )
    retrieved = migration._all_resource_changes(
        {"Changes": [cors_resource_change(), lambda_change, s3_change]},
        "change-set-id",
        "foundly-dev",
        wait_polls=1,
    )

    with pytest.raises(MigrationSafetyError) as error:
        validate_cors_resource_changes(retrieved)

    diagnostic = str(error.value)
    assert "found 3 top-level Changes entries" in diagnostic
    assert "DescribeChangeSet API calls=1" in diagnostic
    assert "pages retrieved=1" in diagnostic
    assert "raw Changes entries per page=[3]" in diagnostic
    assert "duplicate resource-change signatures=no" in diagnostic
    assert "Change.Type='<missing>'" in diagnostic
    assert "LogicalResourceId='FoundlyHttpApi'" in diagnostic
    assert "LogicalResourceId='FoundlyApiFunction'" in diagnostic
    assert '"Name": "Code"' in diagnostic


def test_duplicate_resource_changes_across_pages_are_reported_not_deduplicated() -> (
    None
):
    duplicate = cors_resource_change()

    class PaginatedCloudFormation:
        def describe_change_set(self, **kwargs):
            assert kwargs["NextToken"] == "page-1"
            return {"Changes": [duplicate]}

    migration = ClaimsGsiMigration(
        PaginatedCloudFormation(), FakeDynamoDB(FakeCloudFormation())
    )
    retrieved = migration._all_resource_changes(
        {"Changes": [duplicate], "NextToken": "page-1"},
        "change-set-id",
        "foundly-dev",
        wait_polls=1,
    )

    assert len(retrieved.resource_changes) == 2
    assert retrieved.entries_per_page == [1, 1]
    with pytest.raises(MigrationSafetyError) as error:
        validate_cors_resource_changes(retrieved)

    diagnostic = str(error.value)
    assert "pages retrieved=2" in diagnostic
    assert "raw Changes entries per page=[1, 1]" in diagnostic
    assert "duplicate resource-change signatures=yes" in diagnostic
    assert "entry 1 (page 1)" in diagnostic
    assert "entry 2 (page 2)" in diagnostic
    assert '"Evaluation": "Dynamic"' in diagnostic
    assert '"ChangeSource": "ResourceAttribute"' in diagnostic
    assert '"Target":' in diagnostic


def test_resource_change_pagination_rejects_repeated_next_token() -> None:
    class RepeatingTokenCloudFormation:
        def __init__(self) -> None:
            self.calls = []

        def describe_change_set(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "Changes": [cors_resource_change()],
                "NextToken": "same-token",
            }

    cloudformation = RepeatingTokenCloudFormation()
    migration = ClaimsGsiMigration(cloudformation, FakeDynamoDB(FakeCloudFormation()))

    with pytest.raises(MigrationSafetyError, match="pagination repeated a NextToken"):
        migration._all_resource_changes(
            {"Changes": [cors_resource_change()], "NextToken": "same-token"},
            "change-set-id",
            "foundly-dev",
            wait_polls=1,
        )

    assert len(cloudformation.calls) == 1
    assert cloudformation.calls[0]["NextToken"] == "same-token"


@pytest.mark.parametrize("body_representation", ["mapping", "json", "yaml"])
def test_cors_preparation_supplies_raw_values_and_preserves_other_parameters(
    body_representation: str,
) -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.live_template = json.dumps(cors_original_template())
    live_processed = processed_cors_template()
    submitted_processed = processed_cors_candidate()
    for template in (live_processed, submitted_processed):
        body = template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"]
        if body_representation == "json":
            template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"] = json.dumps(
                body
            )
        elif body_representation == "yaml":
            template["Resources"]["FoundlyHttpApi"]["Properties"]["Body"] = (
                yaml.safe_dump(
                    json.loads(json.dumps(body)),
                    sort_keys=False,
                )
            )
    cloudformation.live_processed_template = json.dumps(live_processed)
    cloudformation.submitted_processed_template = json.dumps(submitted_processed)
    cloudformation.stack_parameters = [
        {"ParameterKey": "WebOrigin", "ParameterValue": "[main](https://old.example)"},
        {"ParameterKey": "EnvironmentName", "ParameterValue": "dev"},
        {"ParameterKey": "ProjectName", "ParameterValue": "foundly"},
        {"ParameterKey": "NoEchoSecret", "ParameterValue": "redacted"},
    ]
    cloudformation.changes = [cors_lambda_resource_change(), cors_resource_change()]
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    change_set_arn = migration.prepare_cors_correction_change_set()

    create_call = cloudformation.created[0]
    assert change_set_arn.endswith(":changeSet/test/abc")
    assert create_call["ChangeSetType"] == "UPDATE"
    assert json.loads(create_call["TemplateBody"]) == build_cors_correction_template(
        cors_original_template()
    )
    assert create_call["Parameters"] == [
        {
            "ParameterKey": "WebOrigin",
            "ParameterValue": "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        },
        {"ParameterKey": "EnvironmentName", "UsePreviousValue": True},
        {"ParameterKey": "ProjectName", "UsePreviousValue": True},
        {"ParameterKey": "NoEchoSecret", "UsePreviousValue": True},
        {
            "ParameterKey": "AdditionalWebOrigin",
            "ParameterValue": (
                "https://main.d231r4qzom1ynt.amplifyapp.com,"
                "https://foundly-github.amplify.app,https://foundly.amplify.app"
            ),
        },
    ]
    request_origins = {
        parameter["ParameterKey"]: parameter["ParameterValue"]
        for parameter in create_call["Parameters"]
        if parameter.get("ParameterKey") in {"WebOrigin", "AdditionalWebOrigin"}
    }
    assert request_origins == {
        "WebOrigin": "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        "AdditionalWebOrigin": (
            "https://main.d231r4qzom1ynt.amplifyapp.com,"
            "https://foundly-github.amplify.app,https://foundly.amplify.app"
        ),
    }
    submitted_origins = [
        request_origins["WebOrigin"],
        *request_origins["AdditionalWebOrigin"].split(","),
    ]
    assert submitted_origins == [
        "https://main.d1h6x2ar0lufg9.amplifyapp.com",
        "https://main.d231r4qzom1ynt.amplifyapp.com",
        "https://foundly-github.amplify.app",
        "https://foundly.amplify.app",
    ]
    assert all(
        not any(mark in value for mark in "[]()") for value in request_origins.values()
    )
    assert [call["TemplateStage"] for call in cloudformation.get_template_calls] == [
        "Original",
        "Processed",
        "Original",
        "Processed",
    ]
    assert cloudformation.deleted == []
    assert not hasattr(cloudformation, "execute_change_set")


def test_cors_preparation_deletes_unverified_change_set() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.live_template = json.dumps(cors_original_template())
    cloudformation.live_processed_template = json.dumps(processed_cors_template())
    cloudformation.submitted_processed_template = json.dumps(processed_cors_candidate())
    cloudformation.stack_parameters = [
        {"ParameterKey": "WebOrigin", "ParameterValue": "[main](https://old.example)"}
    ]
    cloudformation.changes = [
        cors_lambda_resource_change(),
        cors_resource_change("UnexpectedProperty"),
    ]
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(MigrationSafetyError, match="Unexpected change detail"):
        migration.prepare_cors_correction_change_set()

    assert len(cloudformation.deleted) == 1


@pytest.mark.parametrize(
    "extra_reference",
    [
        {"Fn::Sub": "${ClaimsTable.Arn}"},
        {"Fn::Sub": "${ClaimsTable.Arn}/index/*"},
        {"Fn::Sub": "${ClaimsTable.Arn}/index/GSI2"},
        {"Fn::Sub": "${ClaimsTable.Arn}/unexpected"},
    ],
)
def test_dependency_detachment_rejects_duplicate_or_unexpected_claims_references(
    extra_reference: dict,
) -> None:
    original = dependency_template()
    resource = original["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"][0][
        "Statement"
    ][0]["Resource"]
    resource.append(extra_reference)

    with pytest.raises(MigrationSafetyError):
        build_dependency_detachment_template(original)


def test_dependency_detachment_rejects_non_list_resource_collection() -> None:
    original = dependency_template()
    original["Resources"]["FoundlyApiFunction"]["Properties"]["Policies"][0][
        "Statement"
    ][0]["Resource"] = {"Fn::Sub": "${ClaimsTable.Arn}"}

    with pytest.raises(MigrationSafetyError, match="Resource list"):
        build_dependency_detachment_template(original)


def test_dependency_detachment_change_validation_reports_indirect_updates() -> None:
    indirect_updates = validate_dependency_detachment_changes(
        expected_dependency_changes()
    )

    assert indirect_updates == [
        "FoundlyApiFunction: Role <- FoundlyApiFunctionRole.Arn",
        "FoundlyHttpApi: Body <- FoundlyApiFunction.Arn",
    ]


@pytest.mark.parametrize(
    ("logical_id", "resource_type"),
    [
        ("ClaimsTable", "AWS::DynamoDB::Table"),
        ("FoundlyUserPool", "AWS::Cognito::UserPool"),
        ("FoundlyUploadsBucket", "AWS::S3::Bucket"),
    ],
)
def test_dependency_detachment_rejects_table_cognito_and_s3_changes(
    logical_id: str,
    resource_type: str,
) -> None:
    changes = expected_dependency_changes()
    changes.append(dependency_resource_change(logical_id, resource_type, []))

    with pytest.raises(MigrationSafetyError, match="unexpected resource"):
        validate_dependency_detachment_changes(changes)


@pytest.mark.parametrize("property_name", ["Code", "Environment"])
def test_dependency_detachment_rejects_lambda_code_or_environment_changes(
    property_name: str,
) -> None:
    changes = expected_dependency_changes()
    changes[1] = dependency_resource_change(
        "FoundlyApiFunction",
        "AWS::Lambda::Function",
        [dependency_detail(property_name, "DirectModification")],
    )

    with pytest.raises(MigrationSafetyError, match="Unexpected change detail"):
        validate_dependency_detachment_changes(changes)


@pytest.mark.parametrize(
    ("source", "evaluation", "causing_entity"),
    [
        ("ResourceReference", "Dynamic", "FoundlyApiFunctionRole.Arn"),
        ("ResourceAttribute", "Static", "FoundlyApiFunctionRole.Arn"),
        ("ResourceAttribute", "Dynamic", "OtherRole.Arn"),
    ],
)
def test_dependency_detachment_rejects_nonmatching_lambda_role_dependency(
    source: str,
    evaluation: str,
    causing_entity: str,
) -> None:
    changes = expected_dependency_changes()
    changes[1] = dependency_resource_change(
        "FoundlyApiFunction",
        "AWS::Lambda::Function",
        [
            dependency_detail(
                "Role",
                source,
                causing_entity,
                evaluation=evaluation,
            )
        ],
    )

    with pytest.raises(
        MigrationSafetyError, match="Unexpected change detail|not caused by"
    ):
        validate_dependency_detachment_changes(changes)


@pytest.mark.parametrize(
    ("name", "causing_entity"),
    [
        ("StageName", "FoundlyApiFunction.Arn"),
        ("Body", "DifferentFunction.Arn"),
    ],
)
def test_dependency_detachment_rejects_unexpected_api_configuration(
    name: str,
    causing_entity: str,
) -> None:
    changes = expected_dependency_changes()
    changes[2] = dependency_resource_change(
        "FoundlyHttpApi",
        "AWS::ApiGatewayV2::Api",
        [
            dependency_detail(
                name,
                "ResourceAttribute",
                causing_entity,
                evaluation="Dynamic",
            )
        ],
    )

    with pytest.raises(
        MigrationSafetyError, match="Unexpected change detail|not caused by"
    ):
        validate_dependency_detachment_changes(changes)


@pytest.mark.parametrize(
    ("starting_stage", "requested_stage"),
    [
        (None, "claimant-and-handover"),
        (None, "complete"),
        ("claimant", "claimant"),
        ("claimant", "complete"),
        ("claimant-and-handover", "claimant-and-handover"),
    ],
)
def test_out_of_order_or_repeated_stages_fail_closed(
    starting_stage, requested_stage
) -> None:
    template = original_template()
    if starting_stage == "claimant":
        template = build_stage_template(template, "claimant")
    elif starting_stage == "claimant-and-handover":
        template = build_stage_template(template, "claimant")
        template = build_stage_template(template, "claimant-and-handover")

    with pytest.raises(MigrationSafetyError):
        build_stage_template(template, requested_stage)


@pytest.mark.parametrize(
    "resource_change",
    [
        {
            "Action": "Modify",
            "LogicalResourceId": "FoundlyApiFunction",
            "PhysicalResourceId": "function",
            "ResourceType": "AWS::Lambda::Function",
            "Replacement": "False",
        },
        {
            "Action": "Remove",
            "LogicalResourceId": "ClaimsTable",
            "PhysicalResourceId": "foundly-dev-claims",
            "ResourceType": "AWS::DynamoDB::Table",
            "Replacement": "True",
        },
        {
            "Action": "Modify",
            "LogicalResourceId": "ClaimsTable",
            "PhysicalResourceId": "foundly-dev-claims",
            "ResourceType": "AWS::DynamoDB::Table",
            "Replacement": "Conditional",
        },
    ],
)
def test_non_table_deletion_or_replacement_change_is_rejected(resource_change) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_resource_changes(
            [{"ResourceChange": resource_change}], "foundly-dev-claims"
        )


def test_multiple_resource_changes_are_rejected() -> None:
    change = {
        "ResourceChange": {
            "Action": "Modify",
            "LogicalResourceId": "ClaimsTable",
            "PhysicalResourceId": "foundly-dev-claims",
            "ResourceType": "AWS::DynamoDB::Table",
            "Replacement": "False",
        }
    }
    with pytest.raises(MigrationSafetyError):
        validate_resource_changes([change, change], "foundly-dev-claims")


def test_unexpected_change_count_reports_each_resource_change_field() -> None:
    changes = [
        {
            "ResourceChange": {
                "LogicalResourceId": "ClaimsTable",
                "ResourceType": "AWS::DynamoDB::Table",
                "Action": "Modify",
                "Replacement": "False",
                "Scope": ["Properties"],
            }
        },
        {
            "ResourceChange": {
                "LogicalResourceId": "FoundlyApiFunction",
                "ResourceType": "AWS::Lambda::Function",
                "Action": "Modify",
                "Replacement": "False",
                "Scope": ["Properties"],
            }
        },
        {
            "ResourceChange": {
                "LogicalResourceId": "UploadsBucket",
                "ResourceType": "AWS::S3::Bucket",
                "Action": "Add",
                "Replacement": "False",
                "Scope": ["Properties"],
            }
        },
        {
            "ResourceChange": {
                "LogicalResourceId": "OldTable",
                "ResourceType": "AWS::DynamoDB::Table",
                "Action": "Remove",
                "Replacement": "True",
                "Scope": ["Properties"],
            }
        },
    ]

    with pytest.raises(MigrationSafetyError) as error:
        validate_resource_changes(changes, "foundly-dev-claims")

    message = str(error.value)
    assert "found 4" in message
    expected_diagnostics = (
        (
            "1: LogicalResourceId='ClaimsTable', ResourceType='AWS::DynamoDB::Table', "
            "Action='Modify', Replacement='False', Scope=['Properties']"
        ),
        (
            "2: LogicalResourceId='FoundlyApiFunction', ResourceType='AWS::Lambda::Function', "
            "Action='Modify', Replacement='False', Scope=['Properties']"
        ),
        (
            "3: LogicalResourceId='UploadsBucket', ResourceType='AWS::S3::Bucket', "
            "Action='Add', Replacement='False', Scope=['Properties']"
        ),
        (
            "4: LogicalResourceId='OldTable', ResourceType='AWS::DynamoDB::Table', "
            "Action='Remove', Replacement='True', Scope=['Properties']"
        ),
    )
    for diagnostic in expected_diagnostics:
        assert diagnostic in message


def test_prepare_change_set_preserves_parameters_and_only_returns_validated_arn() -> (
    None
):
    cloudformation = FakeCloudFormation()
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    change_set_arn = migration.prepare_change_set("claimant")

    assert change_set_arn.endswith(":changeSet/test/abc")
    create_call = cloudformation.created[0]
    assert create_call["ChangeSetType"] == "UPDATE"
    assert create_call["Parameters"] == [
        {"ParameterKey": "EnvironmentName", "UsePreviousValue": True},
        {"ParameterKey": "ProjectName", "UsePreviousValue": True},
        {"ParameterKey": "NoEchoSecret", "UsePreviousValue": True},
    ]
    assert create_call["Capabilities"] == ["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"]
    assert gsi_names(json.loads(create_call["TemplateBody"])) == ["GSI2"]
    assert cloudformation.get_template_calls[0]["TemplateStage"] == "Original"
    assert cloudformation.get_template_calls[1]["TemplateStage"] == "Original"
    assert cloudformation.deleted == []
    assert not hasattr(cloudformation, "execute_change_set")


def test_dependency_detachment_preparation_uses_original_and_preserves_parameters() -> (
    None
):
    cloudformation = FakeCloudFormation()
    cloudformation.live_template = json.dumps(dependency_template())
    cloudformation.changes = expected_dependency_changes()
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    change_set_arn, indirect_updates = (
        migration.prepare_dependency_detachment_change_set()
    )

    submitted = json.loads(cloudformation.created[0]["TemplateBody"])
    expected = build_dependency_detachment_template(dependency_template())
    assert change_set_arn.endswith(":changeSet/test/abc")
    assert submitted == expected
    assert indirect_updates == [
        "FoundlyApiFunction: Role <- FoundlyApiFunctionRole.Arn",
        "FoundlyHttpApi: Body <- FoundlyApiFunction.Arn",
    ]
    assert cloudformation.created[0]["ChangeSetType"] == "UPDATE"
    assert cloudformation.created[0]["Parameters"] == [
        {"ParameterKey": "EnvironmentName", "UsePreviousValue": True},
        {"ParameterKey": "ProjectName", "UsePreviousValue": True},
        {"ParameterKey": "NoEchoSecret", "UsePreviousValue": True},
    ]
    assert cloudformation.get_template_calls[0]["TemplateStage"] == "Original"
    assert cloudformation.get_template_calls[1]["TemplateStage"] == "Original"
    assert cloudformation.deleted == []


def test_dependency_detachment_preparation_cleans_up_unsafe_change_set() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.live_template = json.dumps(dependency_template())
    cloudformation.changes = expected_dependency_changes() + [
        dependency_resource_change("ClaimsTable", "AWS::DynamoDB::Table", [])
    ]
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(MigrationSafetyError, match="unexpected resource"):
        migration.prepare_dependency_detachment_change_set()

    assert len(cloudformation.deleted) == 1


def test_gsi_preparation_requires_completed_dependency_detachment() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.live_template = json.dumps(dependency_template())
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(MigrationSafetyError, match="must be detached"):
        migration.prepare_change_set("claimant")

    assert cloudformation.created == []


def test_prepare_change_set_deletes_change_set_when_resource_changes_are_unsafe() -> (
    None
):
    cloudformation = FakeCloudFormation()
    cloudformation.changes.append(
        {
            "ResourceChange": {
                "Action": "Modify",
                "LogicalResourceId": "FoundlyApiFunction",
                "PhysicalResourceId": "function",
                "ResourceType": "AWS::Lambda::Function",
                "Replacement": "False",
            }
        }
    )
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(MigrationSafetyError):
        migration.prepare_change_set("claimant")

    assert len(cloudformation.deleted) == 1


def test_prepare_change_set_deletes_change_set_when_inspection_times_out() -> None:
    cloudformation = FakeCloudFormation()
    cloudformation.describe_change_set = lambda **_kwargs: {
        "Status": "CREATE_IN_PROGRESS"
    }
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(TimeoutError, match="Timed out waiting"):
        migration.prepare_change_set("claimant", wait_timeout_seconds=0)

    assert len(cloudformation.deleted) == 1


def test_prepare_change_set_fails_if_live_table_differs_from_original_template() -> (
    None
):
    cloudformation = FakeCloudFormation()
    dynamodb = FakeDynamoDB(cloudformation)
    dynamodb.overrides["GlobalSecondaryIndexes"] = [
        {
            "IndexName": "GSI5",
            "KeySchema": [
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
            "IndexStatus": "ACTIVE",
        }
    ]
    dynamodb.overrides["AttributeDefinitions"] = [
        {"AttributeName": "PK", "AttributeType": "S"},
        {"AttributeName": "SK", "AttributeType": "S"},
    ]
    migration = ClaimsGsiMigration(
        cloudformation, dynamodb, sleep=lambda _seconds: None
    )

    with pytest.raises(MigrationSafetyError, match="Live GSI definitions"):
        migration.prepare_change_set("claimant")

    assert cloudformation.created == []


def test_prepare_next_stage_uses_latest_original_stack_template() -> None:
    cloudformation = FakeCloudFormation()
    migration = ClaimsGsiMigration(
        cloudformation,
        FakeDynamoDB(cloudformation),
        sleep=lambda _seconds: None,
    )
    migration.prepare_change_set("claimant")
    cloudformation.live_template = cloudformation.submitted_template

    migration.prepare_change_set("claimant-and-handover")

    assert gsi_names(json.loads(cloudformation.created[1]["TemplateBody"])) == [
        "GSI2",
        "GSI4",
    ]


def test_wait_for_gsi_active_polls_until_ready() -> None:
    class FakeDynamoDb:
        def __init__(self) -> None:
            self.statuses = iter(["CREATING", "ACTIVE"])

        def describe_table(self, **_kwargs):
            return {
                "Table": {
                    "GlobalSecondaryIndexes": [
                        {"IndexName": "GSI2", "IndexStatus": next(self.statuses)}
                    ]
                }
            }

    sleeps = []
    wait_for_gsi_active(
        FakeDynamoDb(),
        "foundly-dev-claims",
        "GSI2",
        sleep=sleeps.append,
        monotonic=iter([0, 1, 2]).__next__,
    )
    assert sleeps == [10]
