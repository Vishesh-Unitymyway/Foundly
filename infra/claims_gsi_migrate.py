#!/usr/bin/env python3
"""Prepare isolated Foundly change sets; venue GSI execution requires explicit approval."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

import boto3
import yaml
from botocore.exceptions import ClientError, WaiterError
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

DEFAULT_STACK_NAME = "foundly-dev"
DEFAULT_REGION = "ap-south-1"
DEFAULT_TABLE_NAME = "foundly-dev-claims"
DEFAULT_VENUES_TABLE_NAME = "foundly-dev-venues"
VENUES_GSI_CHANGE_SET_PREFIX = "venues-gsi1-"
VENUES_GSI_CHANGE_SET_DESCRIPTION = (
    "Add VenuesTable GSI1 only; preserve existing venue items"
)
MAX_TEMPLATE_BODY_BYTES = 51_200
ACTIVE_STACK_STATUSES = {"CREATE_COMPLETE", "UPDATE_COMPLETE"}

INDEX_SPECS: dict[str, dict[str, Any]] = {
    "GSI2": {
        "IndexName": "GSI2",
        "KeySchema": [
            {"AttributeName": "GSI2PK", "KeyType": "HASH"},
            {"AttributeName": "GSI2SK", "KeyType": "RANGE"},
        ],
        "Projection": {"ProjectionType": "ALL"},
    },
    "GSI4": {
        "IndexName": "GSI4",
        "KeySchema": [
            {"AttributeName": "GSI4PK", "KeyType": "HASH"},
            {"AttributeName": "GSI4SK", "KeyType": "RANGE"},
        ],
        "Projection": {"ProjectionType": "ALL"},
    },
    "GSI5": {
        "IndexName": "GSI5",
        "KeySchema": [
            {"AttributeName": "GSI5PK", "KeyType": "HASH"},
            {"AttributeName": "GSI5SK", "KeyType": "RANGE"},
        ],
        "Projection": {"ProjectionType": "ALL"},
    },
}
VENUES_GSI1_SPEC: dict[str, Any] = {
    "IndexName": "GSI1",
    "KeySchema": [
        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
    ],
    "Projection": {"ProjectionType": "ALL"},
}
STAGE_INDEXES = {
    "claimant": ("GSI2",),
    "claimant-and-handover": ("GSI2", "GSI4"),
    "complete": ("GSI2", "GSI4", "GSI5"),
}
STAGE_PREVIOUS_INDEXES = {
    "claimant": (),
    "claimant-and-handover": ("GSI2",),
    "complete": ("GSI2", "GSI4"),
}
CLAIMS_TABLE_ARN_SUB = (
    "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:"
    "table/${ProjectName}-${EnvironmentName}-claims"
)
CLAIMS_INDEX_NAMES = ("GSI2", "GSI4", "GSI5")
CLAIMS_INDEX_ARN_SUBS = {
    index_name: f"{CLAIMS_TABLE_ARN_SUB}/index/{index_name}"
    for index_name in CLAIMS_INDEX_NAMES
}
CLAIMS_ARN_REFERENCES = {
    "${ClaimsTable.Arn}": CLAIMS_TABLE_ARN_SUB,
    **{
        f"${{ClaimsTable.Arn}}/index/{index_name}": arn
        for index_name, arn in CLAIMS_INDEX_ARN_SUBS.items()
    },
}
CORS_WEB_ORIGIN = "https://main.d1h6x2ar0lufg9.amplifyapp.com"
CORS_ADDITIONAL_WEB_ORIGIN = (
    "https://main.d231r4qzom1ynt.amplifyapp.com,"
    "https://foundly-github.amplify.app,"
    "https://foundly.amplify.app"
)
CORS_ORIGIN_VALUES = (CORS_WEB_ORIGIN, *CORS_ADDITIONAL_WEB_ORIGIN.split(","))
CORS_ALLOW_ORIGINS = list(CORS_ORIGIN_VALUES)
CORS_ORIGIN_VALUE = ",".join(CORS_ORIGIN_VALUES)
CORS_ORIGIN_JOIN = {
    "Fn::Join": [",", [{"Ref": "WebOrigin"}, {"Ref": "AdditionalWebOrigin"}]]
}
OPENAPI_CORS_EXTENSION = "x-amazon-apigateway-cors"


class MigrationSafetyError(RuntimeError):
    """Raised when a requested migration cannot be proven safe."""


@dataclass(frozen=True)
class ChangeSetChangePages:
    resource_changes: list[dict[str, Any]]
    entries_per_page: list[int]
    entry_pages: list[int]
    wait_polls: int
    pagination_calls: int

    @property
    def page_count(self) -> int:
        return len(self.entries_per_page)

    @property
    def describe_change_set_calls(self) -> int:
        return self.wait_polls + self.pagination_calls


class CloudFormationTemplateLoader(yaml.SafeLoader):
    pass


def _construct_cloudformation_tag(
    loader: CloudFormationTemplateLoader,
    tag_suffix: str,
    node: yaml.nodes.Node,
) -> dict[str, Any]:
    if isinstance(node, ScalarNode):
        value: Any = loader.construct_scalar(node)
    elif isinstance(node, SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    elif isinstance(node, MappingNode):
        value = loader.construct_mapping(node, deep=True)
    else:
        raise MigrationSafetyError(
            f"Unsupported CloudFormation YAML node: {type(node).__name__}"
        )

    key = tag_suffix if tag_suffix in {"Ref", "Condition"} else f"Fn::{tag_suffix}"
    return {key: value}


CloudFormationTemplateLoader.add_multi_constructor("!", _construct_cloudformation_tag)


def parse_template_body(template_body: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(template_body, dict):
        template = copy.deepcopy(template_body)
    elif isinstance(template_body, str):
        try:
            template = json.loads(template_body)
        except json.JSONDecodeError:
            try:
                template = yaml.load(template_body, Loader=CloudFormationTemplateLoader)
            except yaml.YAMLError as error:
                raise MigrationSafetyError(
                    "Unable to parse the original stack template"
                ) from error
    else:
        raise MigrationSafetyError(
            "GetTemplate returned an unsupported TemplateBody type"
        )

    if not isinstance(template, dict) or not isinstance(
        template.get("Resources"), dict
    ):
        raise MigrationSafetyError("The original template has no Resources mapping")
    return template


def _json_default(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(
        f"Cannot serialize {type(value).__name__} in CloudFormation template"
    )


def serialize_template(template: dict[str, Any]) -> str:
    body = json.dumps(
        template, default=_json_default, separators=(",", ":"), ensure_ascii=True
    )
    if len(body.encode("utf-8")) > MAX_TEMPLATE_BODY_BYTES:
        raise MigrationSafetyError(
            "The original template exceeds CloudFormation's 51,200-byte TemplateBody limit"
        )
    return body


def _claims_table(template: dict[str, Any]) -> dict[str, Any]:
    resources = template.get("Resources")
    if not isinstance(resources, dict):
        raise MigrationSafetyError("The original template has no Resources mapping")
    resource = resources.get("ClaimsTable")
    if not isinstance(resource, dict) or resource.get("Type") != "AWS::DynamoDB::Table":
        raise MigrationSafetyError(
            "ClaimsTable is missing or is not an AWS::DynamoDB::Table"
        )
    properties = resource.get("Properties")
    if not isinstance(properties, dict):
        raise MigrationSafetyError("ClaimsTable has no Properties mapping")
    return resource


def _venues_table(template: dict[str, Any]) -> dict[str, Any]:
    resources = template.get("Resources")
    if not isinstance(resources, dict):
        raise MigrationSafetyError("The original template has no Resources mapping")
    resource = resources.get("VenuesTable")
    if not isinstance(resource, dict) or resource.get("Type") != "AWS::DynamoDB::Table":
        raise MigrationSafetyError(
            "VenuesTable is missing or is not an AWS::DynamoDB::Table"
        )
    properties = resource.get("Properties")
    if not isinstance(properties, dict):
        raise MigrationSafetyError("VenuesTable has no Properties mapping")
    return resource


def _validate_table_name_parameters(
    stack: dict[str, Any], expected_table_name: str
) -> None:
    parameter_values = {
        item.get("ParameterKey"): item.get("ParameterValue")
        for item in stack.get("Parameters", [])
        if isinstance(item, dict)
    }
    project_name = parameter_values.get("ProjectName")
    environment_name = parameter_values.get("EnvironmentName")
    if not isinstance(project_name, str) or not isinstance(environment_name, str):
        raise MigrationSafetyError(
            "Stack parameters must include ProjectName and EnvironmentName values"
        )
    if f"{project_name}-{environment_name}-claims" != expected_table_name:
        raise MigrationSafetyError(
            "ProjectName and EnvironmentName do not resolve to the expected ClaimsTable name"
        )


def _index_names(properties: dict[str, Any]) -> list[str]:
    indexes = properties.get("GlobalSecondaryIndexes", [])
    if indexes is None:
        return []
    if not isinstance(indexes, list):
        raise MigrationSafetyError("ClaimsTable GlobalSecondaryIndexes is not a list")
    names: list[str] = []
    for index in indexes:
        if not isinstance(index, dict) or not isinstance(index.get("IndexName"), str):
            raise MigrationSafetyError(
                "ClaimsTable contains an unsupported GSI definition"
            )
        names.append(index["IndexName"])
    if len(names) != len(set(names)):
        raise MigrationSafetyError("ClaimsTable contains duplicate GSI names")
    return names


def _required_attribute_types(properties: dict[str, Any]) -> dict[str, str]:
    definitions = properties.get("AttributeDefinitions")
    if not isinstance(definitions, list):
        raise MigrationSafetyError("ClaimsTable AttributeDefinitions is not a list")
    defined_types: dict[str, str] = {}
    for definition in definitions:
        if (
            not isinstance(definition, dict)
            or not isinstance(definition.get("AttributeName"), str)
            or not isinstance(definition.get("AttributeType"), str)
        ):
            raise MigrationSafetyError("ClaimsTable has an invalid AttributeDefinition")
        name = definition["AttributeName"]
        if name in defined_types:
            raise MigrationSafetyError(f"Duplicate AttributeDefinition: {name}")
        defined_types[name] = definition["AttributeType"]

    schemas: list[Any] = [properties.get("KeySchema", [])]
    for index in properties.get("LocalSecondaryIndexes", []) or []:
        schemas.append(index.get("KeySchema", []))
    for index in properties.get("GlobalSecondaryIndexes", []) or []:
        schemas.append(index.get("KeySchema", []))

    required: dict[str, str] = {}
    for schema in schemas:
        if not isinstance(schema, list):
            raise MigrationSafetyError("ClaimsTable has an unsupported key schema")
        for key in schema:
            if not isinstance(key, dict) or not isinstance(
                key.get("AttributeName"), str
            ):
                raise MigrationSafetyError("ClaimsTable has an invalid key attribute")
            name = key["AttributeName"]
            attribute_type = defined_types.get(name)
            if attribute_type is None:
                raise MigrationSafetyError(
                    f"Missing AttributeDefinition for key attribute {name}"
                )
            previous_type = required.setdefault(name, attribute_type)
            if previous_type != attribute_type:
                raise MigrationSafetyError(f"Conflicting key type for {name}")
    return required


def _validate_attribute_definitions(properties: dict[str, Any]) -> list[dict[str, str]]:
    definitions = properties.get("AttributeDefinitions")
    if not isinstance(definitions, list):
        raise MigrationSafetyError("ClaimsTable AttributeDefinitions is not a list")
    current: dict[str, str] = {}
    for definition in definitions:
        if (
            not isinstance(definition, dict)
            or not isinstance(definition.get("AttributeName"), str)
            or not isinstance(definition.get("AttributeType"), str)
        ):
            raise MigrationSafetyError("ClaimsTable has an invalid AttributeDefinition")
        name = definition["AttributeName"]
        if name in current:
            raise MigrationSafetyError(f"Duplicate AttributeDefinition: {name}")
        current[name] = definition["AttributeType"]

    required = _required_attribute_types(properties)
    if current != required:
        raise MigrationSafetyError(
            "ClaimsTable AttributeDefinitions do not exactly match its existing key schemas"
        )
    return definitions


def _normalized_key_schema(schema: list[dict[str, Any]]) -> list[tuple[str, str]]:
    try:
        normalized = sorted((item["AttributeName"], item["KeyType"]) for item in schema)
    except (KeyError, TypeError) as error:
        raise MigrationSafetyError("Invalid DynamoDB key schema") from error
    return normalized


def _normalized_projection(projection: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    if not isinstance(projection, dict):
        raise MigrationSafetyError("Invalid DynamoDB index projection")
    projection_type = projection.get("ProjectionType")
    if not isinstance(projection_type, str):
        raise MigrationSafetyError("Invalid DynamoDB index projection")
    attributes = tuple(sorted(projection.get("NonKeyAttributes", [])))
    return projection_type, attributes


def _index_shapes(indexes: list[dict[str, Any]]) -> dict[str, tuple[Any, Any]]:
    shapes = {}
    for index in indexes:
        if not isinstance(index, dict):
            raise MigrationSafetyError("Invalid DynamoDB index definition")
        name = index.get("IndexName")
        if not isinstance(name, str) or name in shapes:
            raise MigrationSafetyError("Invalid or duplicate DynamoDB index name")
        shapes[name] = (
            _normalized_key_schema(index.get("KeySchema", [])),
            _normalized_projection(index.get("Projection", {"ProjectionType": "ALL"})),
        )
    return shapes


def validate_live_table_matches_template(
    claims_resource: dict[str, Any],
    live_table: dict[str, Any],
    expected_table_name: str,
) -> None:
    if live_table.get("TableName") != expected_table_name:
        raise MigrationSafetyError(
            "DescribeTable returned an unexpected physical table"
        )
    if live_table.get("TableStatus") != "ACTIVE":
        raise MigrationSafetyError(
            f"ClaimsTable is not ACTIVE: {live_table.get('TableStatus')}"
        )

    properties = claims_resource["Properties"]
    if _normalized_key_schema(
        live_table.get("KeySchema", [])
    ) != _normalized_key_schema(properties.get("KeySchema", [])):
        raise MigrationSafetyError(
            "Live ClaimsTable key schema differs from its stack template"
        )

    template_definitions = {
        item["AttributeName"]: item["AttributeType"]
        for item in properties.get("AttributeDefinitions", [])
    }
    live_definitions = {
        item["AttributeName"]: item["AttributeType"]
        for item in live_table.get("AttributeDefinitions", [])
    }
    if live_definitions != template_definitions:
        raise MigrationSafetyError(
            "Live ClaimsTable AttributeDefinitions differ from its stack template"
        )

    expected_gsis = _index_shapes(properties.get("GlobalSecondaryIndexes", []) or [])
    live_gsis = _index_shapes(live_table.get("GlobalSecondaryIndexes", []) or [])
    if live_gsis != expected_gsis:
        raise MigrationSafetyError(
            "Live GSI definitions differ from the original stack template"
        )
    for index in live_table.get("GlobalSecondaryIndexes", []) or []:
        if index.get("IndexStatus") != "ACTIVE":
            raise MigrationSafetyError(
                f"Existing index {index['IndexName']} is not ACTIVE: {index.get('IndexStatus')}"
            )

    expected_lsis = _index_shapes(properties.get("LocalSecondaryIndexes", []) or [])
    live_lsis = _index_shapes(live_table.get("LocalSecondaryIndexes", []) or [])
    if live_lsis != expected_lsis:
        raise MigrationSafetyError(
            "Live LSI definitions differ from the original stack template"
        )


def assert_only_claims_table_changed(
    original: dict[str, Any],
    candidate: dict[str, Any],
) -> None:
    if set(original) != set(candidate):
        raise MigrationSafetyError(
            "The migration changed top-level template properties"
        )
    if any(original[key] != candidate[key] for key in original if key != "Resources"):
        raise MigrationSafetyError(
            "The migration changed non-resource template properties"
        )

    original_resources = original["Resources"]
    candidate_resources = candidate["Resources"]
    if set(original_resources) != set(candidate_resources):
        raise MigrationSafetyError(
            "The migration added or removed a CloudFormation resource"
        )

    for logical_id, original_resource in original_resources.items():
        candidate_resource = candidate_resources[logical_id]
        if logical_id != "ClaimsTable":
            if original_resource != candidate_resource:
                raise MigrationSafetyError(
                    f"The migration changed resource {logical_id}, not just ClaimsTable"
                )
            continue

        original_without_indexes = copy.deepcopy(original_resource)
        candidate_without_indexes = copy.deepcopy(candidate_resource)
        original_properties = original_without_indexes["Properties"]
        candidate_properties = candidate_without_indexes["Properties"]
        for property_name in ("AttributeDefinitions", "GlobalSecondaryIndexes"):
            original_properties.pop(property_name, None)
            candidate_properties.pop(property_name, None)
        if original_without_indexes != candidate_without_indexes:
            raise MigrationSafetyError(
                "The migration changed ClaimsTable properties outside its GSI definitions"
            )


def build_stage_template(
    original: dict[str, Any],
    stage: str,
) -> dict[str, Any]:
    if stage not in STAGE_INDEXES:
        raise MigrationSafetyError(f"Unknown migration stage: {stage}")

    candidate = copy.deepcopy(original)
    resource = _claims_table(candidate)
    properties = resource["Properties"]
    current_names = _index_names(properties)
    expected_current = list(STAGE_PREVIOUS_INDEXES[stage])
    if current_names != expected_current:
        raise MigrationSafetyError(
            f"Stage {stage!r} requires current indexes {expected_current}, "
            f"but the deployed template has {current_names}"
        )
    existing_indexes = properties.get("GlobalSecondaryIndexes", []) or []
    actual_shapes = _index_shapes(existing_indexes)
    expected_shapes = _index_shapes([INDEX_SPECS[name] for name in expected_current])
    if actual_shapes != expected_shapes:
        raise MigrationSafetyError(
            "Existing ClaimsTable GSIs do not match the required definitions"
        )

    definitions = _validate_attribute_definitions(properties)
    target_name = STAGE_INDEXES[stage][-1]
    new_index = copy.deepcopy(INDEX_SPECS[target_name])
    existing_types = {
        item["AttributeName"]: item["AttributeType"] for item in definitions
    }
    for key in new_index["KeySchema"]:
        attribute_name = key["AttributeName"]
        if attribute_name in existing_types:
            raise MigrationSafetyError(
                f"New index key {attribute_name} already exists outside the expected schema"
            )
        definitions.append({"AttributeName": attribute_name, "AttributeType": "S"})

    properties["AttributeDefinitions"] = definitions
    properties["GlobalSecondaryIndexes"] = [
        *(properties.get("GlobalSecondaryIndexes") or []),
        new_index,
    ]
    _validate_attribute_definitions(properties)
    if _index_names(properties) != list(STAGE_INDEXES[stage]):
        raise MigrationSafetyError(
            "The stage did not produce its exact expected GSI set"
        )
    assert_only_claims_table_changed(original, candidate)
    return candidate


def _venue_index_names(properties: dict[str, Any]) -> list[str]:
    indexes = properties.get("GlobalSecondaryIndexes", []) or []
    if not isinstance(indexes, list):
        raise MigrationSafetyError("VenuesTable GlobalSecondaryIndexes is not a list")
    names = [
        index.get("IndexName") if isinstance(index, dict) else None for index in indexes
    ]
    if any(not isinstance(name, str) for name in names) or len(names) != len(
        set(names)
    ):
        raise MigrationSafetyError(
            "VenuesTable contains an invalid or duplicate GSI definition"
        )
    return names


def _venue_attribute_definitions(properties: dict[str, Any]) -> dict[str, str]:
    definitions = properties.get("AttributeDefinitions")
    if not isinstance(definitions, list):
        raise MigrationSafetyError("VenuesTable AttributeDefinitions is not a list")
    result: dict[str, str] = {}
    for definition in definitions:
        if (
            not isinstance(definition, dict)
            or not isinstance(definition.get("AttributeName"), str)
            or not isinstance(definition.get("AttributeType"), str)
        ):
            raise MigrationSafetyError("VenuesTable has an invalid AttributeDefinition")
        name = definition["AttributeName"]
        if name in result:
            raise MigrationSafetyError(
                f"VenuesTable has duplicate AttributeDefinition {name}"
            )
        result[name] = definition["AttributeType"]
    return result


def assert_only_venues_table_changed(
    original: dict[str, Any],
    candidate: dict[str, Any],
) -> None:
    if set(original) != set(candidate) or any(
        original[key] != candidate[key] for key in original if key != "Resources"
    ):
        raise MigrationSafetyError(
            "The venue migration changed non-resource template properties"
        )
    original_resources = original["Resources"]
    candidate_resources = candidate["Resources"]
    if set(original_resources) != set(candidate_resources):
        raise MigrationSafetyError(
            "The venue migration added or removed a CloudFormation resource"
        )
    for logical_id, original_resource in original_resources.items():
        candidate_resource = candidate_resources[logical_id]
        if logical_id != "VenuesTable":
            if original_resource != candidate_resource:
                raise MigrationSafetyError(
                    f"The venue migration changed resource {logical_id}, not just VenuesTable"
                )
            continue

        original_properties = original_resource.get("Properties")
        candidate_properties = candidate_resource.get("Properties")
        if not isinstance(original_properties, dict) or not isinstance(
            candidate_properties, dict
        ):
            raise MigrationSafetyError("VenuesTable Properties must be a mapping")
        if _venue_index_names(original_properties):
            raise MigrationSafetyError(
                "VenuesTable already has an index; refusing to alter its GSI set"
            )
        original_attributes = _venue_attribute_definitions(original_properties)
        if original_attributes != {"PK": "S", "SK": "S"}:
            raise MigrationSafetyError(
                "VenuesTable has unexpected existing key attribute definitions"
            )
        expected_attributes = [
            *copy.deepcopy(original_properties["AttributeDefinitions"]),
            {"AttributeName": "GSI1PK", "AttributeType": "S"},
            {"AttributeName": "GSI1SK", "AttributeType": "S"},
        ]
        if candidate_properties.get("AttributeDefinitions") != expected_attributes:
            raise MigrationSafetyError(
                "Venue migration must add only GSI1PK and GSI1SK definitions"
            )
        if candidate_properties.get("GlobalSecondaryIndexes") != [VENUES_GSI1_SPEC]:
            raise MigrationSafetyError(
                "Venue migration must add exactly the expected GSI1 definition"
            )

        original_without_gsi = copy.deepcopy(original_resource)
        candidate_without_gsi = copy.deepcopy(candidate_resource)
        for resource in (original_without_gsi, candidate_without_gsi):
            properties = resource["Properties"]
            properties.pop("AttributeDefinitions", None)
            properties.pop("GlobalSecondaryIndexes", None)
        if original_without_gsi != candidate_without_gsi:
            raise MigrationSafetyError(
                "The venue migration changed VenuesTable outside its GSI definitions"
            )


def build_venues_gsi_migration_template(
    original: dict[str, Any],
) -> dict[str, Any]:
    venue_resource = _venues_table(original)
    properties = venue_resource["Properties"]
    if _normalized_key_schema(properties.get("KeySchema", [])) != [
        ("PK", "HASH"),
        ("SK", "RANGE"),
    ]:
        raise MigrationSafetyError(
            "VenuesTable must retain its PK/SK base-table key schema"
        )
    if _venue_index_names(properties):
        raise MigrationSafetyError(
            "VenuesTable already has an index; refusing to alter its GSI set"
        )
    if _venue_attribute_definitions(properties) != {"PK": "S", "SK": "S"}:
        raise MigrationSafetyError(
            "VenuesTable has unexpected existing key attribute definitions"
        )

    candidate = copy.deepcopy(original)
    candidate_properties = _venues_table(candidate)["Properties"]
    candidate_properties["AttributeDefinitions"] = [
        *copy.deepcopy(properties["AttributeDefinitions"]),
        {"AttributeName": "GSI1PK", "AttributeType": "S"},
        {"AttributeName": "GSI1SK", "AttributeType": "S"},
    ]
    candidate_properties["GlobalSecondaryIndexes"] = [copy.deepcopy(VENUES_GSI1_SPEC)]
    assert_only_venues_table_changed(original, candidate)
    return candidate


def _expected_venues_table_name(stack: dict[str, Any]) -> str:
    parameters = stack.get("Parameters")
    if not isinstance(parameters, list):
        raise MigrationSafetyError("Stack response has no parameter list")
    values: dict[str, str] = {}
    for parameter in parameters:
        if not isinstance(parameter, dict):
            raise MigrationSafetyError("Stack has an invalid parameter entry")
        key = parameter.get("ParameterKey")
        value = parameter.get("ParameterValue")
        if not isinstance(key, str) or key in values or not isinstance(value, str):
            raise MigrationSafetyError("Stack has invalid or duplicate parameters")
        values[key] = value
    project = values.get("ProjectName")
    environment = values.get("EnvironmentName")
    if not isinstance(project, str) or not isinstance(environment, str):
        raise MigrationSafetyError(
            "Stack parameters must include ProjectName and EnvironmentName values"
        )
    return f"{project}-{environment}-venues"


def _validate_venues_table_name(
    resource: dict[str, Any],
    expected_table_name: str,
) -> None:
    table_name = resource["Properties"].get("TableName")
    expected_sub = {"Fn::Sub": "${ProjectName}-${EnvironmentName}-venues"}
    if table_name not in (expected_table_name, expected_sub):
        raise MigrationSafetyError(
            "Original VenuesTable name does not resolve to the expected physical table"
        )


def validate_live_venues_table_matches_template(
    venue_resource: dict[str, Any],
    live_table: dict[str, Any],
    expected_table_name: str,
) -> None:
    if live_table.get("TableName") != expected_table_name:
        raise MigrationSafetyError(
            "DescribeTable returned an unexpected VenuesTable physical name"
        )
    if live_table.get("TableStatus") != "ACTIVE":
        raise MigrationSafetyError(
            f"VenuesTable is not ACTIVE: {live_table.get('TableStatus')}"
        )
    properties = venue_resource["Properties"]
    if _normalized_key_schema(
        live_table.get("KeySchema", [])
    ) != _normalized_key_schema(properties.get("KeySchema", [])):
        raise MigrationSafetyError(
            "Live VenuesTable key schema differs from its original template"
        )
    template_attributes = _venue_attribute_definitions(properties)
    live_attributes = _venue_attribute_definitions(live_table)
    if live_attributes != template_attributes:
        raise MigrationSafetyError(
            "Live VenuesTable AttributeDefinitions differ from its original template"
        )
    expected_indexes = _index_shapes(properties.get("GlobalSecondaryIndexes", []) or [])
    live_indexes = _index_shapes(live_table.get("GlobalSecondaryIndexes", []) or [])
    if live_indexes != expected_indexes:
        raise MigrationSafetyError(
            "Live VenuesTable indexes differ from its original template"
        )
    for index in live_table.get("GlobalSecondaryIndexes", []) or []:
        if index.get("IndexStatus") != "ACTIVE":
            raise MigrationSafetyError(
                f"Existing VenuesTable index {index['IndexName']} is not ACTIVE"
            )


def _function_policies(template: dict[str, Any]) -> list[Any]:
    function = template.get("Resources", {}).get("FoundlyApiFunction")
    if (
        not isinstance(function, dict)
        or function.get("Type") != "AWS::Serverless::Function"
    ):
        raise MigrationSafetyError(
            "FoundlyApiFunction is not an AWS::Serverless::Function"
        )
    properties = function.get("Properties")
    if not isinstance(properties, dict) or not isinstance(
        properties.get("Policies"), list
    ):
        raise MigrationSafetyError("FoundlyApiFunction has no supported Policies list")
    return properties["Policies"]


def _dynamic_claims_arn_kind(value: Any) -> str | None:
    if not isinstance(value, dict) or len(value) != 1 or "Fn::Sub" not in value:
        return None
    expression = value["Fn::Sub"]
    return next(
        (kind for kind in CLAIMS_ARN_REFERENCES if expression == kind),
        None,
    )


def _contains_dynamic_claims_arn(value: Any) -> bool:
    if isinstance(value, dict):
        if _dynamic_claims_arn_kind(value) is not None:
            return True
        sub = value.get("Fn::Sub")
        if isinstance(sub, str) and "ClaimsTable.Arn" in sub:
            return True
        if (
            isinstance(sub, list)
            and sub
            and isinstance(sub[0], str)
            and "ClaimsTable.Arn" in sub[0]
        ):
            return True
        get_att = value.get("Fn::GetAtt")
        if get_att in ("ClaimsTable.Arn", ["ClaimsTable", "Arn"]):
            return True
        return any(_contains_dynamic_claims_arn(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_dynamic_claims_arn(item) for item in value)
    return False


def _count_claims_arn_references(value: Any) -> dict[str, int]:
    counts = dict.fromkeys(CLAIMS_ARN_REFERENCES, 0)

    def visit(item: Any) -> None:
        kind = _dynamic_claims_arn_kind(item)
        if kind is not None:
            counts[kind] += 1
        elif isinstance(item, dict):
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return counts


def _add_claims_index_arn(value: Any, counts: dict[str, int]) -> Any:
    if isinstance(value, dict):
        transformed = {}
        for key, item in value.items():
            if key == "Resource" and _contains_dynamic_claims_arn(item):
                if not isinstance(item, list):
                    raise MigrationSafetyError(
                        "ClaimsTable ARN must be in a DynamoDB policy Resource list"
                    )
                resource_counts = _count_claims_arn_references(item)
                expected_reference_counts = dict.fromkeys(CLAIMS_ARN_REFERENCES, 0)
                expected_reference_counts["${ClaimsTable.Arn}"] = 1
                if resource_counts != expected_reference_counts:
                    raise MigrationSafetyError(
                        "ClaimsTable Resource list must contain one table ARN and no "
                        "index ARNs"
                    )
                resources = []
                for resource in item:
                    if _dynamic_claims_arn_kind(resource) == "${ClaimsTable.Arn}":
                        counts["table"] += 1
                        resources.append({"Fn::Sub": CLAIMS_TABLE_ARN_SUB})
                    else:
                        resources.append(copy.deepcopy(resource))
                resources.extend(
                    {"Fn::Sub": arn} for arn in CLAIMS_INDEX_ARN_SUBS.values()
                )
                counts["resource_collections"] += 1
                transformed[key] = resources
            else:
                transformed[key] = _add_claims_index_arn(item, counts)
        return transformed
    if isinstance(value, list):
        return [_add_claims_index_arn(item, counts) for item in value]
    return value


def build_dependency_detachment_template(original: dict[str, Any]) -> dict[str, Any]:
    parameters = original.get("Parameters")
    if not isinstance(parameters, dict) or not {
        "ProjectName",
        "EnvironmentName",
    } <= set(parameters):
        raise MigrationSafetyError(
            "Original template must define ProjectName and EnvironmentName parameters"
        )
    claims_table = _claims_table(original)
    if claims_table["Properties"].get("TableName") != {
        "Fn::Sub": "${ProjectName}-${EnvironmentName}-claims"
    }:
        raise MigrationSafetyError(
            "ClaimsTable name must remain ${ProjectName}-${EnvironmentName}-claims"
        )

    original_policies = _function_policies(original)
    original_counts = _count_claims_arn_references(original_policies)
    expected_original_counts = dict.fromkeys(CLAIMS_ARN_REFERENCES, 0)
    expected_original_counts["${ClaimsTable.Arn}"] = 1
    if original_counts != expected_original_counts:
        raise MigrationSafetyError(
            "Expected one dynamic ClaimsTable ARN and no dynamic index ARNs in "
            f"FoundlyApiFunction policies; found {original_counts}"
        )

    counts = {"table": 0, "resource_collections": 0}
    candidate = copy.deepcopy(original)
    function = candidate["Resources"]["FoundlyApiFunction"]
    function["Properties"]["Policies"] = _add_claims_index_arn(
        original_policies, counts
    )
    if counts != {"table": 1, "resource_collections": 1}:
        raise MigrationSafetyError(
            f"Expected to update one ClaimsTable ARN in one policy Resource list; found {counts}"
        )
    validate_claims_arns_detached(candidate)

    original_without_policies = copy.deepcopy(original)
    candidate_without_policies = copy.deepcopy(candidate)
    original_without_policies["Resources"]["FoundlyApiFunction"]["Properties"].pop(
        "Policies"
    )
    candidate_without_policies["Resources"]["FoundlyApiFunction"]["Properties"].pop(
        "Policies"
    )
    if original_without_policies != candidate_without_policies:
        raise MigrationSafetyError(
            "Dependency detachment changed resources or properties outside IAM Policies"
        )
    return candidate


def validate_claims_arns_detached(template: dict[str, Any]) -> None:
    policies = _function_policies(template)
    if _contains_dynamic_claims_arn(policies):
        raise MigrationSafetyError(
            "ClaimsTable ARN dependencies must be detached before GSI migration"
        )
    expressions = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            expression = value.get("Fn::Sub")
            if expression in CLAIMS_ARN_REFERENCES.values():
                expressions.append(expression)
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(policies)
    if sorted(expressions) != sorted(CLAIMS_ARN_REFERENCES.values()):
        raise MigrationSafetyError(
            "FoundlyApiFunction policies do not contain the expected deterministic ClaimsTable ARNs"
        )


def validate_dependency_detachment_changes(changes: list[dict[str, Any]]) -> list[str]:
    allowed_resources = {
        "FoundlyApiFunctionRole": "AWS::IAM::Role",
        "FoundlyApiFunction": "AWS::Lambda::Function",
        "FoundlyHttpApi": "AWS::ApiGatewayV2::Api",
    }
    by_logical_id: dict[str, dict[str, Any]] = {}
    for entry in changes:
        resource_change = (
            entry.get("ResourceChange", {}) if isinstance(entry, dict) else {}
        )
        if not isinstance(resource_change, dict):
            raise MigrationSafetyError(
                "Change set contains an invalid ResourceChange entry"
            )
        logical_id = resource_change.get("LogicalResourceId")
        if logical_id not in allowed_resources:
            raise MigrationSafetyError(
                f"Dependency detachment change set contains unexpected resource {logical_id!r}"
            )
        if logical_id in by_logical_id:
            raise MigrationSafetyError(f"Duplicate resource change for {logical_id}")
        if resource_change.get("ResourceType") != allowed_resources[logical_id]:
            raise MigrationSafetyError(f"Unexpected resource type for {logical_id}")
        if (
            resource_change.get("Action") != "Modify"
            or resource_change.get("Replacement") != "False"
        ):
            raise MigrationSafetyError(
                f"{logical_id} change must be a non-replacing modification"
            )
        by_logical_id[logical_id] = resource_change

    role_change = by_logical_id.get("FoundlyApiFunctionRole")
    if role_change is None:
        raise MigrationSafetyError("Change set does not modify FoundlyApiFunctionRole")
    _validate_dependency_details(
        role_change,
        expected_name="Policies",
        expected_source="DirectModification",
    )

    indirect_updates = []
    for logical_id, expected_name, causing_resource in (
        ("FoundlyApiFunction", "Role", "FoundlyApiFunctionRole.Arn"),
        ("FoundlyHttpApi", "Body", "FoundlyApiFunction.Arn"),
    ):
        change = by_logical_id.get(logical_id)
        if change is not None:
            _validate_dependency_details(
                change,
                expected_name=expected_name,
                expected_source="ResourceAttribute",
                expected_evaluation="Dynamic",
                causing_resource=causing_resource,
            )
            indirect_updates.append(
                f"{logical_id}: {', '.join(_dependency_detail_labels(change))}"
            )
    return indirect_updates


def _validate_dependency_details(
    change: dict[str, Any],
    *,
    expected_name: str,
    expected_source: str,
    expected_evaluation: str | None = None,
    causing_resource: str | None = None,
) -> None:
    details = change.get("Details")
    if not isinstance(details, list) or not details:
        raise MigrationSafetyError(
            f"{change['LogicalResourceId']} has no Details proving the expected dependency update"
        )
    if len(details) != 1:
        raise MigrationSafetyError(
            f"{change['LogicalResourceId']} has unexpected additional change details"
        )
    for detail in details:
        if not isinstance(detail, dict):
            raise MigrationSafetyError(
                f"{change['LogicalResourceId']} contains an invalid change detail"
            )
        target = detail.get("Target", {})
        if not isinstance(target, dict):
            raise MigrationSafetyError(
                f"{change['LogicalResourceId']} contains an invalid change target"
            )
        if (
            target.get("Attribute") != "Properties"
            or target.get("Name") != expected_name
            or target.get("RequiresRecreation") != "Never"
            or (
                expected_evaluation is not None
                and detail.get("Evaluation") != expected_evaluation
            )
            or detail.get("ChangeSource") != expected_source
        ):
            raise MigrationSafetyError(
                f"Unexpected change detail for {change['LogicalResourceId']}: {detail!r}"
            )
        causing_entity = detail.get("CausingEntity", "")
        if causing_resource is not None and (
            not isinstance(causing_entity, str) or causing_entity != causing_resource
        ):
            raise MigrationSafetyError(
                f"{change['LogicalResourceId']} detail is not caused by {causing_resource}"
            )


def _dependency_detail_labels(change: dict[str, Any]) -> list[str]:
    return [
        f"{detail['Target']['Name']} <- {detail.get('CausingEntity', detail['ChangeSource'])}"
        for detail in change["Details"]
    ]


def build_cors_correction_template(original: dict[str, Any]) -> dict[str, Any]:
    if original.get("Transform") != "AWS::Serverless-2016-10-31":
        raise MigrationSafetyError("Original template is not the expected SAM template")
    parameters = original.get("Parameters")
    if not isinstance(parameters, dict):
        raise MigrationSafetyError("Original template has no Parameters mapping")
    web_origin = parameters.get("WebOrigin")
    if not isinstance(web_origin, dict) or web_origin.get("Type") != "String":
        raise MigrationSafetyError(
            "Original template must define WebOrigin as a String"
        )
    additional_origin = parameters.get("AdditionalWebOrigin")
    if additional_origin is not None and (
        not isinstance(additional_origin, dict)
        or additional_origin.get("Type") != "String"
    ):
        raise MigrationSafetyError("AdditionalWebOrigin must be a String parameter")

    resources = original.get("Resources")
    api = resources.get("FoundlyHttpApi") if isinstance(resources, dict) else None
    if not isinstance(api, dict) or api.get("Type") != "AWS::Serverless::HttpApi":
        raise MigrationSafetyError(
            "Original SAM template has no FoundlyHttpApi resource"
        )
    properties = api.get("Properties")
    cors = properties.get("CorsConfiguration") if isinstance(properties, dict) else None
    if not isinstance(cors, dict) or "AllowOrigins" not in cors:
        raise MigrationSafetyError(
            "FoundlyHttpApi has no CorsConfiguration.AllowOrigins"
        )

    function = resources.get("FoundlyApiFunction")
    if (
        not isinstance(function, dict)
        or function.get("Type") != "AWS::Serverless::Function"
    ):
        raise MigrationSafetyError(
            "Original SAM template has no FoundlyApiFunction resource"
        )
    function_properties = function.get("Properties")
    environment = (
        function_properties.get("Environment")
        if isinstance(function_properties, dict)
        else None
    )
    variables = environment.get("Variables") if isinstance(environment, dict) else None
    if not isinstance(variables, dict) or "CORS_ORIGINS" not in variables:
        raise MigrationSafetyError(
            "FoundlyApiFunction must define Environment.Variables.CORS_ORIGINS"
        )

    candidate = copy.deepcopy(original)
    candidate["Parameters"]["WebOrigin"]["Default"] = CORS_WEB_ORIGIN
    if additional_origin is None:
        candidate["Parameters"]["AdditionalWebOrigin"] = {
            "Type": "String",
            "Default": CORS_ADDITIONAL_WEB_ORIGIN,
        }
    else:
        candidate["Parameters"]["AdditionalWebOrigin"]["Default"] = (
            CORS_ADDITIONAL_WEB_ORIGIN
        )
    candidate["Resources"]["FoundlyHttpApi"]["Properties"]["CorsConfiguration"][
        "AllowOrigins"
    ] = copy.deepcopy(CORS_ALLOW_ORIGINS)
    candidate["Resources"]["FoundlyApiFunction"]["Properties"]["Environment"][
        "Variables"
    ]["CORS_ORIGINS"] = copy.deepcopy(CORS_ORIGIN_JOIN)
    assert_only_cors_template_changes(original, candidate)
    return candidate


def assert_only_cors_template_changes(
    original: dict[str, Any],
    candidate: dict[str, Any],
) -> None:
    if set(original) != set(candidate):
        raise MigrationSafetyError(
            "CORS migration changed top-level template properties"
        )
    if any(
        original[key] != candidate[key]
        for key in original
        if key not in {"Parameters", "Resources"}
    ):
        raise MigrationSafetyError(
            "CORS migration changed non-resource template properties"
        )

    original_parameters = original.get("Parameters")
    expected_parameters = copy.deepcopy(original_parameters)
    expected_parameters["WebOrigin"]["Default"] = CORS_WEB_ORIGIN
    if "AdditionalWebOrigin" not in expected_parameters:
        expected_parameters["AdditionalWebOrigin"] = {
            "Type": "String",
            "Default": CORS_ADDITIONAL_WEB_ORIGIN,
        }
    else:
        expected_parameters["AdditionalWebOrigin"]["Default"] = (
            CORS_ADDITIONAL_WEB_ORIGIN
        )
    if candidate.get("Parameters") != expected_parameters:
        raise MigrationSafetyError(
            "CORS migration changed unexpected parameter definitions"
        )

    original_resources = original.get("Resources")
    candidate_resources = candidate.get("Resources")
    if not isinstance(original_resources, dict) or not isinstance(
        candidate_resources, dict
    ):
        raise MigrationSafetyError("CORS migration template has no Resources mapping")
    if set(original_resources) != set(candidate_resources):
        raise MigrationSafetyError(
            "CORS migration added or removed a CloudFormation resource"
        )
    for logical_id, original_resource in original_resources.items():
        candidate_resource = candidate_resources[logical_id]
        if logical_id not in {"FoundlyHttpApi", "FoundlyApiFunction"}:
            if candidate_resource != original_resource:
                raise MigrationSafetyError(
                    f"CORS migration changed unexpected resource {logical_id}"
                )
            continue

        original_without_allowed_change = copy.deepcopy(original_resource)
        candidate_without_allowed_change = copy.deepcopy(candidate_resource)
        if logical_id == "FoundlyHttpApi":
            original_cors = original_without_allowed_change["Properties"][
                "CorsConfiguration"
            ]
            candidate_cors = candidate_without_allowed_change["Properties"][
                "CorsConfiguration"
            ]
            original_cors.pop("AllowOrigins")
            candidate_cors.pop("AllowOrigins")
            if (
                original_without_allowed_change != candidate_without_allowed_change
                or candidate_resource["Properties"]["CorsConfiguration"]["AllowOrigins"]
                != CORS_ALLOW_ORIGINS
            ):
                raise MigrationSafetyError(
                    "CORS migration changed FoundlyHttpApi outside CorsConfiguration.AllowOrigins"
                )
        else:
            original_variables = original_without_allowed_change["Properties"][
                "Environment"
            ]["Variables"]
            candidate_variables = candidate_without_allowed_change["Properties"][
                "Environment"
            ]["Variables"]
            original_variables.pop("CORS_ORIGINS")
            candidate_variables.pop("CORS_ORIGINS")
            if (
                original_without_allowed_change != candidate_without_allowed_change
                or candidate_resource["Properties"]["Environment"]["Variables"][
                    "CORS_ORIGINS"
                ]
                != CORS_ORIGIN_JOIN
            ):
                raise MigrationSafetyError(
                    "CORS migration changed FoundlyApiFunction outside CORS_ORIGINS"
                )


def _processed_resource(
    template: dict[str, Any],
    logical_id: str,
    expected_type: str,
) -> dict[str, Any]:
    resources = template.get("Resources")
    resource = resources.get(logical_id) if isinstance(resources, dict) else None
    if not isinstance(resource, dict) or resource.get("Type") != expected_type:
        raise MigrationSafetyError(
            f"Processed template has no {expected_type} resource {logical_id}"
        )
    return resource


def _canonicalize_processed_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonicalize_processed_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonicalize_processed_value(item) for item in value]
    return value


def _resolve_cors_intrinsic(value: Any, parameter_values: dict[str, str]) -> Any:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        resolved_items = []
        for item in value:
            resolved = _resolve_cors_intrinsic(item, parameter_values)
            resolved_items.extend(
                resolved if isinstance(resolved, list) else [resolved]
            )
        if not all(isinstance(item, str) for item in resolved_items):
            raise MigrationSafetyError("CORS intrinsic resolved to a non-string value")
        return resolved_items
    if not isinstance(value, dict) or len(value) != 1:
        raise MigrationSafetyError("Unsupported processed CORS value")

    intrinsic, argument = next(iter(value.items()))
    if intrinsic == "Ref":
        if argument not in parameter_values:
            raise MigrationSafetyError(
                f"Unresolved CORS parameter reference {argument!r}"
            )
        return parameter_values[argument]
    if intrinsic == "Fn::Join":
        if not isinstance(argument, list) or len(argument) != 2:
            raise MigrationSafetyError("Malformed Fn::Join in processed CORS value")
        delimiter, values = argument
        if not isinstance(delimiter, str) or not isinstance(values, list):
            raise MigrationSafetyError(
                "Malformed Fn::Join arguments in processed CORS value"
            )
        resolved_values = _resolve_cors_intrinsic(values, parameter_values)
        if not isinstance(resolved_values, list):
            raise MigrationSafetyError("Fn::Join values did not resolve to a list")
        return delimiter.join(resolved_values)
    if intrinsic == "Fn::Split":
        if not isinstance(argument, list) or len(argument) != 2:
            raise MigrationSafetyError("Malformed Fn::Split in processed CORS value")
        delimiter, source = argument
        resolved_source = _resolve_cors_intrinsic(source, parameter_values)
        if not isinstance(delimiter, str) or not isinstance(resolved_source, str):
            raise MigrationSafetyError(
                "Malformed Fn::Split arguments in processed CORS value"
            )
        return resolved_source.split(delimiter)
    if intrinsic == "Fn::Sub":
        if not isinstance(argument, str):
            raise MigrationSafetyError(
                "Only string Fn::Sub is supported in processed CORS"
            )

        def substitute(match: re.Match[str]) -> str:
            parameter = match.group(1)
            if parameter not in parameter_values:
                raise MigrationSafetyError(
                    f"Unresolved CORS parameter in Fn::Sub: {parameter!r}"
                )
            return parameter_values[parameter]

        return re.sub(r"\$\{([^}]+)\}", substitute, argument)
    raise MigrationSafetyError(
        f"Unsupported intrinsic in processed CORS value: {intrinsic}"
    )


def _validate_cors_parameter_values(parameter_values: dict[str, str]) -> None:
    expected = {
        "WebOrigin": CORS_WEB_ORIGIN,
        "AdditionalWebOrigin": CORS_ADDITIONAL_WEB_ORIGIN,
    }
    if set(parameter_values) != set(expected):
        raise MigrationSafetyError(
            "CORS parameter values must contain exactly WebOrigin and "
            "AdditionalWebOrigin"
        )
    for parameter_name, origin in parameter_values.items():
        if not isinstance(origin, str) or any(mark in origin for mark in "[]()"):
            raise MigrationSafetyError(
                f"{parameter_name} contains invalid Markdown syntax"
            )
    if parameter_values != expected:
        raise MigrationSafetyError(
            "CORS parameter values are not the approved raw URLs"
        )


def _preview_diagnostic_value(value: Any, *, limit: int = 400) -> str:
    preview = repr(value)
    return preview if len(preview) <= limit else f"{preview[:limit]}...<truncated>"


def _processed_api_body_diagnostic(
    body: Any,
    parsed: dict[str, Any],
    *,
    template_stage: str,
    logical_resource_id: str,
    representation: str,
) -> str:
    extension_exists = OPENAPI_CORS_EXTENSION in parsed
    cors = parsed.get(OPENAPI_CORS_EXTENSION)
    has_origins = isinstance(cors, dict) and "allowOrigins" in cors
    allow_origins = cors.get("allowOrigins") if has_origins else None
    return (
        f"template stage={template_stage!r}, "
        f"LogicalResourceId={logical_resource_id!r}, "
        f"Body Python type={type(body).__name__}, "
        f"parsed representation={representation!r}, "
        f"Body keys={_preview_diagnostic_value(sorted(map(str, parsed.keys())))}, "
        f"CORS extension exists={extension_exists}, "
        f"CORS extension type={type(cors).__name__ if extension_exists else '<missing>'}, "
        f"allowOrigins type={type(allow_origins).__name__ if has_origins else '<missing>'}, "
        f"allowOrigins contents={_preview_diagnostic_value(allow_origins) if has_origins else '<missing>'}"
    )


def parse_processed_api_body(
    body: Any,
    *,
    template_stage: str,
    logical_resource_id: str = "FoundlyHttpApi",
) -> tuple[dict[str, Any], Any]:
    raw_body_type = type(body).__name__
    representation = "mapping" if isinstance(body, dict) else None
    parsed = body
    if isinstance(body, str):
        try:
            parsed = json.loads(body)
            representation = "JSON"
        except json.JSONDecodeError:
            try:
                parsed = yaml.load(body, Loader=CloudFormationTemplateLoader)
                representation = "YAML"
            except yaml.YAMLError as error:
                raise MigrationSafetyError(
                    f"Unable to parse Processed API Body; template stage={template_stage!r}, "
                    f"LogicalResourceId={logical_resource_id!r}, "
                    f"Body Python type={raw_body_type}, Body keys=<unavailable>, "
                    f"CORS extension exists=False, allowOrigins type=<missing>, "
                    f"allowOrigins contents=<missing>"
                ) from error

    if not isinstance(parsed, dict):
        raise MigrationSafetyError(
            f"Processed API Body is not an OpenAPI mapping; template stage={template_stage!r}, "
            f"LogicalResourceId={logical_resource_id!r}, Body Python type={raw_body_type}, "
            f"parsed representation={representation!r}, Body keys=<not a mapping>, "
            f"CORS extension exists=False, allowOrigins type=<missing>, "
            f"allowOrigins contents=<missing>"
        )

    diagnostic = _processed_api_body_diagnostic(
        body,
        parsed,
        template_stage=template_stage,
        logical_resource_id=logical_resource_id,
        representation=representation or "unknown",
    )
    cors = parsed.get(OPENAPI_CORS_EXTENSION)
    if not isinstance(cors, dict) or "allowOrigins" not in cors:
        raise MigrationSafetyError(
            f"Processed API Body has no verifiable OpenAPI CORS allowOrigins value; "
            f"{diagnostic}"
        )
    return parsed, cors["allowOrigins"]


def _openapi_body_with_normalized_cors(
    body: Any,
    *,
    template_stage: str,
    parameter_values: dict[str, str] | None = None,
) -> dict[str, Any]:
    parsed, allow_origins = parse_processed_api_body(
        body,
        template_stage=template_stage,
    )
    normalized = copy.deepcopy(parsed)
    if parameter_values is not None:
        diagnostic = _processed_api_body_diagnostic(
            body,
            parsed,
            template_stage=template_stage,
            logical_resource_id="FoundlyHttpApi",
            representation=(
                "mapping" if isinstance(body, dict) else "JSON/YAML string"
            ),
        )
        if not isinstance(allow_origins, list) or allow_origins != CORS_ALLOW_ORIGINS:
            raise MigrationSafetyError(
                "Processed OpenAPI allowOrigins must be the four literal approved raw URLs; "
                f"{diagnostic}"
            )
        if any(mark in origin for origin in allow_origins for mark in "[]()"):
            raise MigrationSafetyError(
                f"Processed OpenAPI CORS origins contain Markdown syntax; {diagnostic}"
            )
    normalized[OPENAPI_CORS_EXTENSION]["allowOrigins"] = ["<verified-CORS-origins>"]
    return normalized


def validate_processed_cors_transition(
    original: dict[str, Any],
    candidate: dict[str, Any],
    parameter_values: dict[str, str],
) -> None:
    _validate_cors_parameter_values(parameter_values)
    original_resources = original.get("Resources")
    candidate_resources = candidate.get("Resources")
    if (
        not isinstance(original_resources, dict)
        or not isinstance(candidate_resources, dict)
        or set(original_resources) != set(candidate_resources)
    ):
        raise MigrationSafetyError(
            "Processed CORS templates have different resource sets"
        )
    if set(original) != set(candidate):
        raise MigrationSafetyError(
            "Processed CORS templates have different top-level structure"
        )
    for key, original_value in original.items():
        if key == "Resources":
            continue
        if key == "Parameters":
            original_parameters = copy.deepcopy(original.get("Parameters", {}))
            candidate_parameters = copy.deepcopy(candidate.get("Parameters", {}))
            if isinstance(original_parameters, dict) and isinstance(
                candidate_parameters, dict
            ):
                for parameter_name in ("WebOrigin", "AdditionalWebOrigin"):
                    original_parameter = original_parameters.get(parameter_name)
                    candidate_parameter = candidate_parameters.get(parameter_name)
                    if original_parameter is not None and not isinstance(
                        original_parameter, dict
                    ):
                        raise MigrationSafetyError(
                            f"Processed {parameter_name} definition is invalid"
                        )
                    if candidate_parameter is not None and not isinstance(
                        candidate_parameter, dict
                    ):
                        raise MigrationSafetyError(
                            f"Processed {parameter_name} definition is invalid"
                        )
                    if original_parameter is not None and candidate_parameter is None:
                        raise MigrationSafetyError(
                            f"Processed template lost parameter {parameter_name}"
                        )
                    if (
                        original_parameter is not None
                        and candidate_parameter is not None
                    ):
                        if "Default" in original_parameter:
                            candidate_parameter["Default"] = original_parameter[
                                "Default"
                            ]
                        else:
                            candidate_parameter.pop("Default", None)
                if "AdditionalWebOrigin" not in original_parameters:
                    candidate_parameters.pop("AdditionalWebOrigin", None)
            if _canonicalize_processed_value(
                candidate_parameters
            ) != _canonicalize_processed_value(original_parameters):
                raise MigrationSafetyError(
                    "Processed CORS template changed unrelated parameter definitions"
                )
        elif _canonicalize_processed_value(
            original_value
        ) != _canonicalize_processed_value(candidate[key]):
            raise MigrationSafetyError(
                f"Processed CORS template changed unrelated top-level property {key}"
            )

    for logical_id, original_resource in original_resources.items():
        candidate_resource = candidate_resources[logical_id]
        if logical_id == "FoundlyApiFunction":
            original_resource = _processed_resource(
                original, logical_id, "AWS::Lambda::Function"
            )
            candidate_resource = _processed_resource(
                candidate, logical_id, "AWS::Lambda::Function"
            )
            if not isinstance(original_resource, dict) or not isinstance(
                candidate_resource, dict
            ):
                raise MigrationSafetyError("Processed Lambda resource is invalid")
            original_properties = original_resource.get("Properties")
            candidate_properties = candidate_resource.get("Properties")
            if not isinstance(original_properties, dict) or not isinstance(
                candidate_properties, dict
            ):
                raise MigrationSafetyError("Processed Lambda properties are invalid")
            original_environment = original_properties.get("Environment")
            candidate_environment = candidate_properties.get("Environment")
            original_variables = (
                original_environment.get("Variables")
                if isinstance(original_environment, dict)
                else None
            )
            candidate_variables = (
                candidate_environment.get("Variables")
                if isinstance(candidate_environment, dict)
                else None
            )
            if (
                not isinstance(original_variables, dict)
                or not isinstance(candidate_variables, dict)
                or "CORS_ORIGINS" not in original_variables
            ):
                raise MigrationSafetyError(
                    "Processed Lambda has no CORS_ORIGINS environment value"
                )
            if original_variables["CORS_ORIGINS"] != {"Ref": "WebOrigin"}:
                raise MigrationSafetyError(
                    "Original Processed Lambda CORS_ORIGINS is not Ref: WebOrigin"
                )
            processed_cors_origins = candidate_variables.get("CORS_ORIGINS")
            if (
                not isinstance(processed_cors_origins, dict)
                or set(processed_cors_origins) != {"Fn::Join"}
                or _resolve_cors_intrinsic(processed_cors_origins, parameter_values)
                != CORS_ORIGIN_VALUE
            ):
                raise MigrationSafetyError(
                    "Processed Lambda Fn::Join does not resolve to all four approved raw origins"
                )
            original_comparable = copy.deepcopy(original_resource)
            candidate_comparable = copy.deepcopy(candidate_resource)
            original_comparable["Properties"]["Environment"]["Variables"].pop(
                "CORS_ORIGINS"
            )
            candidate_comparable["Properties"]["Environment"]["Variables"].pop(
                "CORS_ORIGINS"
            )
            if _canonicalize_processed_value(
                original_comparable
            ) != _canonicalize_processed_value(candidate_comparable):
                raise MigrationSafetyError(
                    "Processed Lambda changed outside Environment.Variables.CORS_ORIGINS"
                )
        elif logical_id == "FoundlyHttpApi":
            original_api = _processed_resource(
                original, logical_id, "AWS::ApiGatewayV2::Api"
            )
            candidate_api = _processed_resource(
                candidate, logical_id, "AWS::ApiGatewayV2::Api"
            )
            original_properties = original_api.get("Properties")
            candidate_properties = candidate_api.get("Properties")
            if not isinstance(original_properties, dict) or not isinstance(
                candidate_properties, dict
            ):
                raise MigrationSafetyError("Processed API properties are invalid")
            if (
                set(original_properties) != {"Body"}
                or set(candidate_properties) != {"Body"}
                or "CorsConfiguration" in original_properties
                or "CorsConfiguration" in candidate_properties
            ):
                raise MigrationSafetyError(
                    "Processed FoundlyHttpApi must contain only the generated Body property"
                )
            original_comparable = copy.deepcopy(original_api)
            candidate_comparable = copy.deepcopy(candidate_api)
            original_comparable["Properties"]["Body"] = (
                _openapi_body_with_normalized_cors(
                    original_properties.get("Body"),
                    template_stage="Stack Processed",
                )
            )
            candidate_comparable["Properties"]["Body"] = (
                _openapi_body_with_normalized_cors(
                    candidate_properties.get("Body"),
                    template_stage="ChangeSet Processed",
                    parameter_values=parameter_values,
                )
            )
            if _canonicalize_processed_value(
                original_comparable
            ) != _canonicalize_processed_value(candidate_comparable):
                raise MigrationSafetyError(
                    "Processed API changed outside CORS origins; routes, integrations, "
                    "authorizers, and JWT configuration must remain identical"
                )
        elif _canonicalize_processed_value(
            candidate_resource
        ) != _canonicalize_processed_value(original_resource):
            raise MigrationSafetyError(
                f"Processed CORS template changed unrelated resource {logical_id}"
            )


def build_cors_parameter_overrides(stack: dict[str, Any]) -> list[dict[str, Any]]:
    stack_parameters = stack.get("Parameters")
    if not isinstance(stack_parameters, list):
        raise MigrationSafetyError("Stack response has no parameter list")
    parameters = []
    seen = set()
    for parameter in stack_parameters:
        key = parameter.get("ParameterKey") if isinstance(parameter, dict) else None
        if not isinstance(key, str) or key in seen:
            raise MigrationSafetyError("Stack has an invalid or duplicate parameter")
        seen.add(key)
        if key == "WebOrigin":
            parameters.append({"ParameterKey": key, "ParameterValue": CORS_WEB_ORIGIN})
        elif key == "AdditionalWebOrigin":
            parameters.append(
                {"ParameterKey": key, "ParameterValue": CORS_ADDITIONAL_WEB_ORIGIN}
            )
        else:
            parameters.append({"ParameterKey": key, "UsePreviousValue": True})

    if "WebOrigin" not in seen:
        raise MigrationSafetyError("Stack has no existing WebOrigin parameter")
    if "AdditionalWebOrigin" not in seen:
        parameters.append(
            {
                "ParameterKey": "AdditionalWebOrigin",
                "ParameterValue": CORS_ADDITIONAL_WEB_ORIGIN,
            }
        )
    origin_parameter_values = {
        parameter["ParameterKey"]: parameter["ParameterValue"]
        for parameter in parameters
        if parameter.get("ParameterKey") in {"WebOrigin", "AdditionalWebOrigin"}
        and "ParameterValue" in parameter
    }
    _validate_cors_parameter_values(origin_parameter_values)
    return parameters


def _format_cors_change_diagnostic(
    changes: list[dict[str, Any]],
    retrieval: ChangeSetChangePages | None,
) -> str:
    if retrieval is None:
        page_counts = [len(changes)]
        entry_pages = [1] * len(changes)
        call_count = "unknown (direct validation input)"
    else:
        page_counts = retrieval.entries_per_page
        entry_pages = retrieval.entry_pages
        call_count = str(retrieval.describe_change_set_calls)

    signature_locations: dict[str, list[str]] = {}
    entries = []
    for index, entry in enumerate(changes, start=1):
        resource_change = (
            entry.get("ResourceChange", {}) if isinstance(entry, dict) else {}
        )
        if not isinstance(resource_change, dict):
            resource_change = {}
        signature = json.dumps(
            resource_change, sort_keys=True, separators=(",", ":"), default=str
        )
        signature_locations.setdefault(signature, []).append(
            f"entry {index} (page {entry_pages[index - 1]})"
        )
        change_type = (
            entry.get("Type", "<missing>") if isinstance(entry, dict) else "<invalid>"
        )
        entries.append(
            f"entry {index} (page {entry_pages[index - 1]}): "
            f"Change.Type={change_type!r}, "
            f"LogicalResourceId={resource_change.get('LogicalResourceId', '<missing>')!r}, "
            f"ResourceType={resource_change.get('ResourceType', '<missing>')!r}, "
            f"Action={resource_change.get('Action', '<missing>')!r}, "
            f"Replacement={resource_change.get('Replacement', '<missing>')!r}, "
            f"Scope={resource_change.get('Scope', '<missing>')!r}, "
            f"Details={json.dumps(resource_change.get('Details', []), sort_keys=True, default=str)}"
        )
    duplicates = [
        f"signature {hashlib.sha256(signature.encode()).hexdigest()[:12]} at {', '.join(locations)}"
        for signature, locations in signature_locations.items()
        if len(locations) > 1
    ]
    duplicate_summary = f"yes: {'; '.join(duplicates)}" if duplicates else "no"
    return (
        f"found {len(changes)} top-level Changes entries; "
        f"DescribeChangeSet API calls={call_count}; pages retrieved={len(page_counts)}; "
        f"raw Changes entries per page={page_counts}; "
        f"duplicate resource-change signatures={duplicate_summary}. "
        f"Entries: {'; '.join(entries)}"
    )


def validate_cors_resource_changes(
    changes: list[dict[str, Any]] | ChangeSetChangePages,
) -> None:
    retrieval = changes if isinstance(changes, ChangeSetChangePages) else None
    resource_changes = retrieval.resource_changes if retrieval is not None else changes
    if len(resource_changes) != 2:
        raise MigrationSafetyError(
            "Expected exactly two CORS resource changes (FoundlyApiFunction and FoundlyHttpApi); "
            f"{_format_cors_change_diagnostic(resource_changes, retrieval)}"
        )
    changes_by_id: dict[str, dict[str, Any]] = {}
    for entry in resource_changes:
        if not isinstance(entry, dict) or entry.get("Type") != "Resource":
            raise MigrationSafetyError(
                f"CORS change set contains a non-resource change entry: {entry!r}"
            )
        resource_change = (
            entry.get("ResourceChange", {}) if isinstance(entry, dict) else {}
        )
        if not isinstance(resource_change, dict):
            raise MigrationSafetyError(
                "CORS change set contains an invalid ResourceChange entry"
            )
        logical_id = resource_change.get("LogicalResourceId")
        if logical_id not in {"FoundlyApiFunction", "FoundlyHttpApi"}:
            raise MigrationSafetyError(
                f"CORS change set modifies an unrelated resource {logical_id!r}; "
                f"{_format_cors_change_diagnostic(resource_changes, retrieval)}"
            )
        if logical_id in changes_by_id:
            raise MigrationSafetyError(
                f"CORS change set contains duplicate change for {logical_id}; "
                f"{_format_cors_change_diagnostic(resource_changes, retrieval)}"
            )
        expected_type = {
            "FoundlyApiFunction": "AWS::Lambda::Function",
            "FoundlyHttpApi": "AWS::ApiGatewayV2::Api",
        }[logical_id]
        if resource_change.get("ResourceType") != expected_type:
            raise MigrationSafetyError(f"Unexpected resource type for {logical_id}")
        if (
            resource_change.get("Action") != "Modify"
            or resource_change.get("Replacement") != "False"
            or resource_change.get("Scope") != ["Properties"]
        ):
            raise MigrationSafetyError(
                f"{logical_id} must be a non-replacing Properties modification"
            )
        changes_by_id[logical_id] = resource_change

    if set(changes_by_id) != {"FoundlyApiFunction", "FoundlyHttpApi"}:
        raise MigrationSafetyError(
            "CORS change set must contain one change for each expected resource"
        )

    lambda_details = changes_by_id["FoundlyApiFunction"].get("Details")
    if not isinstance(lambda_details, list) or not lambda_details:
        raise MigrationSafetyError(
            "FoundlyApiFunction change has no Environment Details"
        )
    direct_environment_changes = 0
    parameter_causes: set[str] = set()
    for detail in lambda_details:
        target = detail.get("Target", {}) if isinstance(detail, dict) else {}
        if (
            not isinstance(target, dict)
            or target.get("Attribute") != "Properties"
            or target.get("Name") != "Environment"
            or target.get("RequiresRecreation") != "Never"
        ):
            raise MigrationSafetyError(
                f"Unexpected change detail for FoundlyApiFunction: {detail!r}"
            )
        source = detail.get("ChangeSource")
        if source == "DirectModification":
            direct_environment_changes += 1
        elif source == "ParameterReference":
            cause = detail.get("CausingEntity")
            if (
                cause not in {"WebOrigin", "AdditionalWebOrigin"}
                or cause in parameter_causes
            ):
                raise MigrationSafetyError(
                    f"Unexpected parameter dependency for FoundlyApiFunction: {detail!r}"
                )
            parameter_causes.add(cause)
        else:
            raise MigrationSafetyError(
                f"Unexpected change source for FoundlyApiFunction: {detail!r}"
            )
    if direct_environment_changes != 1 or "WebOrigin" not in parameter_causes:
        raise MigrationSafetyError(
            "FoundlyApiFunction Details must show one direct Environment change and "
            "the expected WebOrigin parameter reference"
        )

    api_details = changes_by_id["FoundlyHttpApi"].get("Details")
    if not isinstance(api_details, list) or len(api_details) != 2:
        raise MigrationSafetyError(
            "FoundlyHttpApi must have exactly the expected Body and Lambda ARN Details"
        )
    direct_body_changes = 0
    function_arn_dependencies = 0
    for detail in api_details:
        target = detail.get("Target", {}) if isinstance(detail, dict) else {}
        if (
            not isinstance(target, dict)
            or target.get("Attribute") != "Properties"
            or target.get("Name") != "Body"
            or target.get("RequiresRecreation") != "Never"
        ):
            raise MigrationSafetyError(
                f"Unexpected change detail for FoundlyHttpApi: {detail!r}"
            )
        source = detail.get("ChangeSource")
        if source == "DirectModification":
            direct_body_changes += 1
        elif (
            source == "ResourceAttribute"
            and detail.get("Evaluation") == "Dynamic"
            and detail.get("CausingEntity") == "FoundlyApiFunction.Arn"
        ):
            function_arn_dependencies += 1
        else:
            raise MigrationSafetyError(
                f"Unexpected change detail for FoundlyHttpApi: {detail!r}"
            )
    if direct_body_changes != 1 or function_arn_dependencies != 1:
        raise MigrationSafetyError(
            "FoundlyHttpApi Details must show one direct Body change and the expected "
            "FoundlyApiFunction.Arn dependency"
        )


def validate_resource_changes(
    changes: list[dict[str, Any]],
    expected_table_name: str,
) -> None:
    if len(changes) != 1:
        diagnostics = []
        for index, entry in enumerate(changes, start=1):
            resource_change = (
                entry.get("ResourceChange", {}) if isinstance(entry, dict) else {}
            )
            if not isinstance(resource_change, dict):
                resource_change = {}
            diagnostics.append(
                f"{index}: "
                f"LogicalResourceId={resource_change.get('LogicalResourceId', '<missing>')!r}, "
                f"ResourceType={resource_change.get('ResourceType', '<missing>')!r}, "
                f"Action={resource_change.get('Action', '<missing>')!r}, "
                f"Replacement={resource_change.get('Replacement', '<missing>')!r}, "
                f"Scope={resource_change.get('Scope', '<missing>')!r}"
            )
        raise MigrationSafetyError(
            f"Expected exactly one resource change for ClaimsTable; found {len(changes)}. "
            f"Changes: {'; '.join(diagnostics)}"
        )

    change = changes[0].get("ResourceChange", {})
    if (
        change.get("LogicalResourceId") != "ClaimsTable"
        or change.get("ResourceType") != "AWS::DynamoDB::Table"
        or change.get("PhysicalResourceId") != expected_table_name
    ):
        raise MigrationSafetyError(
            "Change set modifies a resource other than the expected table"
        )
    if change.get("Action") != "Modify":
        raise MigrationSafetyError(
            "Change set contains a resource addition or deletion"
        )
    if change.get("Replacement") != "False":
        raise MigrationSafetyError(
            "ClaimsTable change is not proven to be replacement-free"
        )


def validate_venues_gsi_resource_changes(
    changes: list[dict[str, Any]],
    expected_table_name: str,
) -> None:
    if len(changes) != 1:
        raise MigrationSafetyError(
            "Expected exactly one VenuesTable GSI change; "
            f"found {len(changes)}: {changes!r}"
        )
    entry = changes[0]
    if not isinstance(entry, dict) or entry.get("Type") != "Resource":
        raise MigrationSafetyError(
            f"VenuesTable GSI change set contains a non-resource entry: {entry!r}"
        )
    change = entry.get("ResourceChange")
    if not isinstance(change, dict):
        raise MigrationSafetyError(
            "VenuesTable GSI change set contains an invalid ResourceChange"
        )
    if (
        change.get("LogicalResourceId") != "VenuesTable"
        or change.get("ResourceType") != "AWS::DynamoDB::Table"
        or change.get("PhysicalResourceId") != expected_table_name
    ):
        raise MigrationSafetyError(
            "Change set modifies a resource other than the expected VenuesTable"
        )
    if (
        change.get("Action") != "Modify"
        or change.get("Replacement") != "False"
        or change.get("Scope") != ["Properties"]
    ):
        raise MigrationSafetyError(
            "VenuesTable GSI change must be a non-replacing Properties modification"
        )

    details = change.get("Details")
    if not isinstance(details, list) or not details:
        raise MigrationSafetyError(
            "VenuesTable GSI change has no verifiable property Details"
        )
    modified_properties: set[str] = set()
    for detail in details:
        target = detail.get("Target", {}) if isinstance(detail, dict) else {}
        property_name = target.get("Name") if isinstance(target, dict) else None
        if (
            not isinstance(target, dict)
            or target.get("Attribute") != "Properties"
            or property_name not in {"AttributeDefinitions", "GlobalSecondaryIndexes"}
            or target.get("RequiresRecreation") != "Never"
            or detail.get("Evaluation") != "Static"
            or detail.get("ChangeSource") != "DirectModification"
            or "CausingEntity" in detail
        ):
            raise MigrationSafetyError(
                f"Unexpected VenuesTable change detail: {detail!r}"
            )
        if property_name in modified_properties:
            raise MigrationSafetyError(
                f"Duplicate VenuesTable change detail for {property_name}"
            )
        modified_properties.add(property_name)
    if "GlobalSecondaryIndexes" not in modified_properties:
        raise MigrationSafetyError(
            "VenuesTable Details do not include the expected GSI modification"
        )


def _format_change_set_diagnostics(description: dict[str, Any]) -> str:
    fields = (
        "Status",
        "ExecutionStatus",
        "StatusReason",
        "ChangeSetName",
        "StackName",
        "StackId",
        "Description",
    )
    values = ", ".join(
        f"{field}={description.get(field, '<not provided>')!r}" for field in fields
    )
    return f"ChangeSet diagnostics: {values}"


def _validate_foundly_stack(
    stack: dict[str, Any],
    requested_stack_name: str,
    *,
    require_update_complete: bool = False,
) -> str:
    if requested_stack_name != DEFAULT_STACK_NAME:
        raise MigrationSafetyError(
            f"Venue GSI migration is restricted to {DEFAULT_STACK_NAME}"
        )
    if stack.get("StackName") != DEFAULT_STACK_NAME:
        raise MigrationSafetyError(
            f"Expected stack name {DEFAULT_STACK_NAME}, got {stack.get('StackName')!r}"
        )
    stack_id = stack.get("StackId")
    if not isinstance(stack_id, str) or not stack_id:
        raise MigrationSafetyError("Stack response is missing its StackId")
    stack_status = stack.get("StackStatus")
    if require_update_complete and stack_status != "UPDATE_COMPLETE":
        raise MigrationSafetyError(
            f"Stack {DEFAULT_STACK_NAME} must be UPDATE_COMPLETE; got {stack_status}"
        )
    if not require_update_complete and stack_status not in ACTIVE_STACK_STATUSES:
        raise MigrationSafetyError(
            f"Stack {DEFAULT_STACK_NAME} is not in an allowed status: {stack_status}"
        )
    return stack_id


def _assert_venues_gsi_change_set_identity(
    description: dict[str, Any],
    *,
    stack_name: str,
    stack_id: str,
    expected_change_set_name: str | None = None,
    expected_change_set_id: str | None = None,
) -> None:
    diagnostics = _format_change_set_diagnostics(description)
    change_set_name = description.get("ChangeSetName")
    if (
        not isinstance(change_set_name, str)
        or not change_set_name.startswith(VENUES_GSI_CHANGE_SET_PREFIX)
        or (
            expected_change_set_name is not None
            and change_set_name != expected_change_set_name
        )
    ):
        raise MigrationSafetyError(
            "Change set name does not match the VenuesTable GSI1 migration; "
            f"{diagnostics}"
        )
    if description.get("StackName") != stack_name:
        raise MigrationSafetyError(
            f"Change set does not belong to stack {stack_name}; {diagnostics}"
        )
    if description.get("StackId") != stack_id:
        raise MigrationSafetyError(
            f"Change set StackId does not match stack {stack_name}; {diagnostics}"
        )
    if description.get("Description") != VENUES_GSI_CHANGE_SET_DESCRIPTION:
        raise MigrationSafetyError(
            "Change set description does not match the VenuesTable GSI1 migration; "
            f"{diagnostics}"
        )
    if (
        expected_change_set_id is not None
        and description.get("ChangeSetId") != expected_change_set_id
    ):
        raise MigrationSafetyError(
            f"ChangeSetId does not match the supplied ARN; {diagnostics}"
        )


def _assert_change_set_arn_matches_stack(change_set_id: str, stack_id: str) -> None:
    change_set_parts = change_set_id.split(":", 5)
    stack_parts = stack_id.split(":", 5)
    if (
        len(change_set_parts) != 6
        or len(stack_parts) != 6
        or change_set_parts[:5] != stack_parts[:5]
        or change_set_parts[2] != "cloudformation"
        or len(change_set_parts[5].split("/")) != 3
        or not change_set_parts[5].startswith("changeSet/")
    ):
        raise MigrationSafetyError(
            "Change set ARN does not belong to the foundly-dev CloudFormation stack"
        )


def _assert_available_venues_gsi_change_set(description: dict[str, Any]) -> None:
    if (
        description.get("Status") != "CREATE_COMPLETE"
        or description.get("ExecutionStatus") != "AVAILABLE"
    ):
        raise MigrationSafetyError(
            "Venue GSI change set must be complete and available; "
            f"{_format_change_set_diagnostics(description)}"
        )


class ClaimsGsiMigration:
    def __init__(
        self,
        cloudformation: Any,
        dynamodb: Any,
        *,
        sleep: Any = time.sleep,
        monotonic: Any = time.monotonic,
    ) -> None:
        self._cloudformation = cloudformation
        self._dynamodb = dynamodb
        self._sleep = sleep
        self._monotonic = monotonic

    def prepare_venues_gsi_change_set(
        self,
        *,
        stack_name: str = DEFAULT_STACK_NAME,
        expected_table_name: str = DEFAULT_VENUES_TABLE_NAME,
        wait_timeout_seconds: int = 900,
        poll_seconds: int = 5,
    ) -> str:
        if wait_timeout_seconds <= 0 or poll_seconds <= 0:
            raise MigrationSafetyError(
                "Wait timeout and polling interval must be positive"
            )
        if stack_name != DEFAULT_STACK_NAME:
            raise MigrationSafetyError(
                f"Venue GSI migration is restricted to {DEFAULT_STACK_NAME}"
            )
        stack_response = self._cloudformation.describe_stacks(StackName=stack_name)
        stacks = stack_response.get("Stacks", [])
        if len(stacks) != 1:
            raise MigrationSafetyError(f"Expected one stack result for {stack_name}")
        stack = stacks[0]
        stack_id = _validate_foundly_stack(stack, stack_name)
        if _expected_venues_table_name(stack) != expected_table_name:
            raise MigrationSafetyError(
                "ProjectName and EnvironmentName do not resolve to the expected "
                f"VenuesTable name {expected_table_name!r}"
            )

        resource = self._cloudformation.describe_stack_resource(
            StackName=stack_name,
            LogicalResourceId="VenuesTable",
        ).get("StackResourceDetail", {})
        if resource.get("PhysicalResourceId") != expected_table_name:
            raise MigrationSafetyError(
                "VenuesTable physical name does not match the expected table "
                f"{expected_table_name!r}"
            )

        original_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Original",
        )
        original = parse_template_body(original_response.get("TemplateBody"))
        original_venues = _venues_table(original)
        _validate_venues_table_name(original_venues, expected_table_name)
        live_table = self._dynamodb.describe_table(TableName=expected_table_name)[
            "Table"
        ]
        validate_live_venues_table_matches_template(
            original_venues,
            live_table,
            expected_table_name,
        )
        candidate = build_venues_gsi_migration_template(original)
        body = serialize_template(candidate)

        stack_parameters = stack.get("Parameters")
        if not isinstance(stack_parameters, list):
            raise MigrationSafetyError("Stack response has no parameter list")
        parameters = []
        seen_parameters = set()
        for item in stack_parameters:
            key = item.get("ParameterKey") if isinstance(item, dict) else None
            if not isinstance(key, str) or key in seen_parameters:
                raise MigrationSafetyError(
                    "Stack has invalid or duplicate parameter entries"
                )
            seen_parameters.add(key)
            parameters.append({"ParameterKey": key, "UsePreviousValue": True})

        change_set_name = (
            f"{VENUES_GSI_CHANGE_SET_PREFIX}"
            f"{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-"
            f"{uuid4().hex[:8]}"
        )
        response = self._cloudformation.create_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_name,
            ChangeSetType="UPDATE",
            TemplateBody=body,
            Parameters=parameters,
            Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"],
            Description=VENUES_GSI_CHANGE_SET_DESCRIPTION,
            ClientToken=uuid4().hex,
        )
        change_set_id = response.get("Id")
        if not isinstance(change_set_id, str) or not change_set_id:
            raise MigrationSafetyError("CloudFormation did not return a change set ARN")
        created_stack_id = response.get("StackId")

        try:
            if created_stack_id != stack_id:
                raise MigrationSafetyError(
                    "CreateChangeSet response StackId does not match foundly-dev"
                )
            description, wait_polls = self._wait_for_change_set(
                change_set_id,
                stack_name,
                timeout_seconds=wait_timeout_seconds,
                poll_seconds=poll_seconds,
                require_available=True,
            )
            _assert_venues_gsi_change_set_identity(
                description,
                stack_name=DEFAULT_STACK_NAME,
                stack_id=stack_id,
                expected_change_set_name=change_set_name,
                expected_change_set_id=change_set_id,
            )
            submitted_response = self._cloudformation.get_template(
                ChangeSetName=change_set_id,
                TemplateStage="Original",
            )
            submitted = parse_template_body(submitted_response.get("TemplateBody"))
            if submitted != candidate:
                raise MigrationSafetyError(
                    "Change set template differs from the verified VenuesTable GSI1 template"
                )
            assert_only_venues_table_changed(original, submitted)
            changes = self._all_resource_changes(
                description,
                change_set_id,
                stack_name,
                wait_polls=wait_polls,
            )
            validate_venues_gsi_resource_changes(
                changes.resource_changes,
                expected_table_name,
            )
        except (MigrationSafetyError, TimeoutError, ClientError) as error:
            diagnostics = (
                f"; {_format_change_set_diagnostics(description)}"
                if "description" in locals()
                and "ChangeSet diagnostics:" not in str(error)
                else ""
            )
            try:
                self._cloudformation.delete_change_set(
                    StackName=stack_name,
                    ChangeSetName=change_set_id,
                )
            except ClientError as cleanup_error:
                raise MigrationSafetyError(
                    f"{error}{diagnostics}; unable to delete unverified change set "
                    f"{change_set_id}: {cleanup_error}"
                ) from cleanup_error
            if diagnostics:
                raise MigrationSafetyError(f"{error}{diagnostics}") from error
            raise

        return change_set_id

    def execute_venues_gsi_change_set(
        self,
        change_set_id: str,
        *,
        approved: bool,
        stack_name: str = DEFAULT_STACK_NAME,
        expected_table_name: str = DEFAULT_VENUES_TABLE_NAME,
        wait_timeout_seconds: int = 3600,
        poll_seconds: int = 10,
    ) -> None:
        if approved is not True:
            raise MigrationSafetyError(
                "Explicit --approve-venues-gsi1 approval is required to execute"
            )
        if wait_timeout_seconds <= 0 or poll_seconds <= 0:
            raise MigrationSafetyError(
                "Wait timeout and polling interval must be positive"
            )
        if (
            not isinstance(change_set_id, str)
            or not change_set_id.strip()
            or not change_set_id.startswith("arn:")
        ):
            raise MigrationSafetyError("A CloudFormation change set ARN is required")
        if stack_name != DEFAULT_STACK_NAME:
            raise MigrationSafetyError(
                f"Venue GSI migration is restricted to {DEFAULT_STACK_NAME}"
            )

        stack_response = self._cloudformation.describe_stacks(StackName=stack_name)
        stacks = stack_response.get("Stacks", [])
        if len(stacks) != 1:
            raise MigrationSafetyError(f"Expected one stack result for {stack_name}")
        stack = stacks[0]
        stack_id = _validate_foundly_stack(
            stack,
            stack_name,
            require_update_complete=True,
        )
        if _expected_venues_table_name(stack) != expected_table_name:
            raise MigrationSafetyError(
                "Stack parameters do not resolve to the expected VenuesTable name"
            )
        _assert_change_set_arn_matches_stack(change_set_id, stack_id)

        description = self._cloudformation.describe_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_id,
        )
        _assert_venues_gsi_change_set_identity(
            description,
            stack_name=DEFAULT_STACK_NAME,
            stack_id=stack_id,
            expected_change_set_id=change_set_id,
        )
        _assert_available_venues_gsi_change_set(description)
        diagnostics = _format_change_set_diagnostics(description)

        resource = self._cloudformation.describe_stack_resource(
            StackName=stack_name,
            LogicalResourceId="VenuesTable",
        ).get("StackResourceDetail", {})
        if resource.get("PhysicalResourceId") != expected_table_name:
            raise MigrationSafetyError(
                "VenuesTable physical name does not match the expected table"
            )

        original_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Original",
        )
        original = parse_template_body(original_response.get("TemplateBody"))
        original_venues = _venues_table(original)
        _validate_venues_table_name(original_venues, expected_table_name)
        validate_live_venues_table_matches_template(
            original_venues,
            self._dynamodb.describe_table(TableName=expected_table_name)["Table"],
            expected_table_name,
        )
        candidate = build_venues_gsi_migration_template(original)
        submitted_response = self._cloudformation.get_template(
            ChangeSetName=change_set_id,
            TemplateStage="Original",
        )
        submitted = parse_template_body(submitted_response.get("TemplateBody"))
        if submitted != candidate:
            raise MigrationSafetyError(
                "Change set template is not the verified VenuesTable GSI1-only "
                f"template; {diagnostics}"
            )
        assert_only_venues_table_changed(original, submitted)
        changes = self._all_resource_changes(
            description,
            change_set_id,
            stack_name,
            wait_polls=1,
        )
        try:
            validate_venues_gsi_resource_changes(
                changes.resource_changes,
                expected_table_name,
            )
        except MigrationSafetyError as error:
            raise MigrationSafetyError(f"{error}; {diagnostics}") from error

        self._cloudformation.execute_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_id,
        )
        max_attempts = max(1, (wait_timeout_seconds + poll_seconds - 1) // poll_seconds)
        self._cloudformation.get_waiter("stack_update_complete").wait(
            StackName=stack_name,
            WaiterConfig={"Delay": poll_seconds, "MaxAttempts": max_attempts},
        )
        wait_for_gsi_active(
            self._dynamodb,
            expected_table_name,
            "GSI1",
            timeout_seconds=wait_timeout_seconds,
            poll_seconds=poll_seconds,
            sleep=self._sleep,
            monotonic=self._monotonic,
        )

    def prepare_cors_correction_change_set(
        self,
        *,
        stack_name: str = DEFAULT_STACK_NAME,
        wait_timeout_seconds: int = 900,
        poll_seconds: int = 5,
    ) -> str:
        stack_response = self._cloudformation.describe_stacks(StackName=stack_name)
        stacks = stack_response.get("Stacks", [])
        if len(stacks) != 1:
            raise MigrationSafetyError(f"Expected one stack result for {stack_name}")
        stack = stacks[0]
        if stack.get("StackStatus") not in ACTIVE_STACK_STATUSES:
            raise MigrationSafetyError(
                f"Stack {stack_name} is not stable: {stack.get('StackStatus')}"
            )

        original_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Original",
        )
        original = parse_template_body(original_response.get("TemplateBody"))
        original_processed_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Processed",
        )
        original_processed = parse_template_body(
            original_processed_response.get("TemplateBody")
        )
        candidate = build_cors_correction_template(original)
        body = serialize_template(candidate)
        parameters = build_cors_parameter_overrides(stack)
        origin_parameter_values = {
            parameter["ParameterKey"]: parameter["ParameterValue"]
            for parameter in parameters
            if parameter.get("ParameterKey") in {"WebOrigin", "AdditionalWebOrigin"}
            and "ParameterValue" in parameter
        }
        _validate_cors_parameter_values(origin_parameter_values)
        change_set_name = f"cors-correction-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:8]}"
        response = self._cloudformation.create_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_name,
            ChangeSetType="UPDATE",
            TemplateBody=body,
            Parameters=parameters,
            Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"],
            Description="Correct FoundlyHttpApi CORS origins only",
            ClientToken=uuid4().hex,
        )
        change_set_id = response.get("Id")
        if not isinstance(change_set_id, str) or not change_set_id:
            raise MigrationSafetyError("CloudFormation did not return a change set ARN")

        try:
            description, wait_polls = self._wait_for_change_set(
                change_set_id,
                stack_name,
                timeout_seconds=wait_timeout_seconds,
                poll_seconds=poll_seconds,
            )
            submitted_response = self._cloudformation.get_template(
                ChangeSetName=change_set_id,
                TemplateStage="Original",
            )
            submitted = parse_template_body(submitted_response.get("TemplateBody"))
            if submitted != candidate:
                raise MigrationSafetyError(
                    "Change set template differs from the verified CORS correction template"
                )
            assert_only_cors_template_changes(original, submitted)
            submitted_processed_response = self._cloudformation.get_template(
                ChangeSetName=change_set_id,
                TemplateStage="Processed",
            )
            submitted_processed = parse_template_body(
                submitted_processed_response.get("TemplateBody")
            )
            validate_processed_cors_transition(
                original_processed,
                submitted_processed,
                origin_parameter_values,
            )
            changes = self._all_resource_changes(
                description,
                change_set_id,
                stack_name,
                wait_polls=wait_polls,
            )
            validate_cors_resource_changes(changes)
        except (MigrationSafetyError, TimeoutError, ClientError) as error:
            try:
                self._cloudformation.delete_change_set(
                    StackName=stack_name,
                    ChangeSetName=change_set_id,
                )
            except ClientError as cleanup_error:
                raise MigrationSafetyError(
                    f"{error}; unable to delete unverified change set {change_set_id}: "
                    f"{cleanup_error}"
                ) from cleanup_error
            raise

        return change_set_id

    def prepare_dependency_detachment_change_set(
        self,
        *,
        stack_name: str = DEFAULT_STACK_NAME,
        expected_table_name: str = DEFAULT_TABLE_NAME,
        wait_timeout_seconds: int = 900,
        poll_seconds: int = 5,
    ) -> tuple[str, list[str]]:
        stack_response = self._cloudformation.describe_stacks(StackName=stack_name)
        stacks = stack_response.get("Stacks", [])
        if len(stacks) != 1:
            raise MigrationSafetyError(f"Expected one stack result for {stack_name}")
        stack = stacks[0]
        if stack.get("StackStatus") not in ACTIVE_STACK_STATUSES:
            raise MigrationSafetyError(
                f"Stack {stack_name} is not stable: {stack.get('StackStatus')}"
            )
        _validate_table_name_parameters(stack, expected_table_name)

        resource = self._cloudformation.describe_stack_resource(
            StackName=stack_name,
            LogicalResourceId="ClaimsTable",
        ).get("StackResourceDetail", {})
        if resource.get("PhysicalResourceId") != expected_table_name:
            raise MigrationSafetyError(
                "ClaimsTable physical name does not match the expected table "
                f"{expected_table_name!r}"
            )

        original_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Original",
        )
        original = parse_template_body(original_response.get("TemplateBody"))
        candidate = build_dependency_detachment_template(original)
        body = serialize_template(candidate)
        parameters = [
            {"ParameterKey": item["ParameterKey"], "UsePreviousValue": True}
            for item in stack.get("Parameters", [])
        ]
        change_set_name = (
            f"claims-dependency-detachment-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-"
            f"{uuid4().hex[:8]}"
        )
        response = self._cloudformation.create_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_name,
            ChangeSetType="UPDATE",
            TemplateBody=body,
            Parameters=parameters,
            Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"],
            Description="Detach ClaimsTable ARN references from the Lambda IAM policy",
            ClientToken=uuid4().hex,
        )
        change_set_id = response.get("Id")
        if not isinstance(change_set_id, str) or not change_set_id:
            raise MigrationSafetyError("CloudFormation did not return a change set ARN")

        try:
            description, wait_polls = self._wait_for_change_set(
                change_set_id,
                stack_name,
                timeout_seconds=wait_timeout_seconds,
                poll_seconds=poll_seconds,
            )
            submitted_response = self._cloudformation.get_template(
                ChangeSetName=change_set_id,
                TemplateStage="Original",
            )
            submitted = parse_template_body(submitted_response.get("TemplateBody"))
            if submitted != candidate:
                raise MigrationSafetyError(
                    "Change set template differs from the verified IAM-only detachment template"
                )
            changes = self._all_resource_changes(
                description,
                change_set_id,
                stack_name,
                wait_polls=wait_polls,
            )
            indirect_updates = validate_dependency_detachment_changes(
                changes.resource_changes
            )
        except (MigrationSafetyError, TimeoutError, ClientError) as error:
            try:
                self._cloudformation.delete_change_set(
                    StackName=stack_name,
                    ChangeSetName=change_set_id,
                )
            except ClientError as cleanup_error:
                raise MigrationSafetyError(
                    f"{error}; unable to delete unverified change set {change_set_id}: "
                    f"{cleanup_error}"
                ) from cleanup_error
            raise

        return change_set_id, indirect_updates

    def prepare_change_set(
        self,
        stage: str,
        *,
        stack_name: str = DEFAULT_STACK_NAME,
        expected_table_name: str = DEFAULT_TABLE_NAME,
        wait_timeout_seconds: int = 900,
        poll_seconds: int = 5,
    ) -> str:
        stack_response = self._cloudformation.describe_stacks(StackName=stack_name)
        stacks = stack_response.get("Stacks", [])
        if len(stacks) != 1:
            raise MigrationSafetyError(f"Expected one stack result for {stack_name}")
        stack = stacks[0]
        if stack.get("StackStatus") not in ACTIVE_STACK_STATUSES:
            raise MigrationSafetyError(
                f"Stack {stack_name} is not stable: {stack.get('StackStatus')}"
            )
        _validate_table_name_parameters(stack, expected_table_name)

        resource = self._cloudformation.describe_stack_resource(
            StackName=stack_name,
            LogicalResourceId="ClaimsTable",
        ).get("StackResourceDetail", {})
        if resource.get("PhysicalResourceId") != expected_table_name:
            raise MigrationSafetyError(
                "ClaimsTable physical name does not match the expected table "
                f"{expected_table_name!r}"
            )

        original_response = self._cloudformation.get_template(
            StackName=stack_name,
            TemplateStage="Original",
        )
        original = parse_template_body(original_response.get("TemplateBody"))
        validate_claims_arns_detached(original)
        original_claims = _claims_table(original)
        live_table = self._dynamodb.describe_table(TableName=expected_table_name)[
            "Table"
        ]
        validate_live_table_matches_template(
            original_claims,
            live_table,
            expected_table_name,
        )
        declared_table_name = original_claims["Properties"].get("TableName")
        if (
            isinstance(declared_table_name, str)
            and declared_table_name != expected_table_name
        ):
            raise MigrationSafetyError(
                "Original template ClaimsTable name does not match the expected table"
            )
        candidate = build_stage_template(original, stage)
        body = serialize_template(candidate)

        parameters = [
            {"ParameterKey": item["ParameterKey"], "UsePreviousValue": True}
            for item in stack.get("Parameters", [])
        ]
        change_set_name = f"claims-gsi-{stage}-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:8]}"
        response = self._cloudformation.create_change_set(
            StackName=stack_name,
            ChangeSetName=change_set_name,
            ChangeSetType="UPDATE",
            TemplateBody=body,
            Parameters=parameters,
            Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"],
            Description=f"Add {STAGE_INDEXES[stage][-1]} only to ClaimsTable",
            ClientToken=uuid4().hex,
        )
        change_set_id = response.get("Id")
        if not isinstance(change_set_id, str) or not change_set_id:
            raise MigrationSafetyError("CloudFormation did not return a change set ARN")

        try:
            description, wait_polls = self._wait_for_change_set(
                change_set_id,
                stack_name,
                timeout_seconds=wait_timeout_seconds,
                poll_seconds=poll_seconds,
            )
            submitted_response = self._cloudformation.get_template(
                ChangeSetName=change_set_id,
                TemplateStage="Original",
            )
            submitted = parse_template_body(submitted_response.get("TemplateBody"))
            if submitted != candidate:
                raise MigrationSafetyError(
                    "Change set template differs from the verified ClaimsTable-only template"
                )
            assert_only_claims_table_changed(original, submitted)
            submitted_names = _index_names(_claims_table(submitted)["Properties"])
            if submitted_names != list(STAGE_INDEXES[stage]):
                raise MigrationSafetyError(
                    f"Change set does not add exactly {STAGE_INDEXES[stage][-1]}"
                )
            changes = self._all_resource_changes(
                description,
                change_set_id,
                stack_name,
                wait_polls=wait_polls,
            )
            validate_resource_changes(changes.resource_changes, expected_table_name)
        except (MigrationSafetyError, TimeoutError, ClientError) as error:
            try:
                self._cloudformation.delete_change_set(
                    StackName=stack_name,
                    ChangeSetName=change_set_id,
                )
            except ClientError as cleanup_error:
                raise MigrationSafetyError(
                    f"{error}; unable to delete unverified change set {change_set_id}: "
                    f"{cleanup_error}"
                ) from cleanup_error
            raise

        return change_set_id

    def _wait_for_change_set(
        self,
        change_set_id: str,
        stack_name: str,
        *,
        timeout_seconds: int,
        poll_seconds: int,
        require_available: bool = False,
    ) -> tuple[dict[str, Any], int]:
        deadline = self._monotonic() + timeout_seconds
        api_calls = 0
        description: dict[str, Any] = {}
        while True:
            description = self._cloudformation.describe_change_set(
                StackName=stack_name,
                ChangeSetName=change_set_id,
            )
            api_calls += 1
            status = description.get("Status")
            if status == "CREATE_COMPLETE":
                if require_available:
                    _assert_available_venues_gsi_change_set(description)
                return description, api_calls
            if status == "FAILED":
                raise MigrationSafetyError(
                    f"CloudFormation could not create the change set: "
                    f"{description.get('StatusReason', 'no reason supplied')}; "
                    f"{_format_change_set_diagnostics(description)}"
                )
            if self._monotonic() >= deadline:
                raise TimeoutError(
                    "Timed out waiting for CloudFormation change set creation; "
                    f"{_format_change_set_diagnostics(description)}"
                )
            self._sleep(poll_seconds)

    def _all_resource_changes(
        self,
        first_page: dict[str, Any],
        change_set_id: str,
        stack_name: str,
        *,
        wait_polls: int,
    ) -> ChangeSetChangePages:
        first_changes = first_page.get("Changes", [])
        if not isinstance(first_changes, list):
            raise MigrationSafetyError(
                "DescribeChangeSet first page has invalid Changes"
            )
        changes = list(first_changes)
        entries_per_page = [len(first_changes)]
        entry_pages = [1] * len(first_changes)
        next_token = first_page.get("NextToken")
        requested_tokens = set()
        pagination_calls = 0
        while next_token:
            if next_token in requested_tokens:
                retrieval = ChangeSetChangePages(
                    changes,
                    entries_per_page,
                    entry_pages,
                    wait_polls,
                    pagination_calls,
                )
                raise MigrationSafetyError(
                    "DescribeChangeSet pagination repeated a NextToken; "
                    f"{_format_cors_change_diagnostic(changes, retrieval)}"
                )
            requested_tokens.add(next_token)
            page = self._cloudformation.describe_change_set(
                StackName=stack_name,
                ChangeSetName=change_set_id,
                NextToken=next_token,
            )
            pagination_calls += 1
            page_changes = page.get("Changes", [])
            if not isinstance(page_changes, list):
                raise MigrationSafetyError(
                    f"DescribeChangeSet page {len(entries_per_page) + 1} has invalid Changes"
                )
            changes.extend(page_changes)
            entries_per_page.append(len(page_changes))
            entry_pages.extend([len(entries_per_page)] * len(page_changes))
            next_token = page.get("NextToken")
        return ChangeSetChangePages(
            changes,
            entries_per_page,
            entry_pages,
            wait_polls,
            pagination_calls,
        )


def wait_for_gsi_active(
    dynamodb: Any,
    table_name: str,
    index_name: str,
    *,
    timeout_seconds: int = 3600,
    poll_seconds: int = 10,
    sleep: Any = time.sleep,
    monotonic: Any = time.monotonic,
) -> None:
    deadline = monotonic() + timeout_seconds
    while True:
        table = dynamodb.describe_table(TableName=table_name)["Table"]
        indexes = {
            index["IndexName"]: index
            for index in table.get("GlobalSecondaryIndexes", [])
        }
        index = indexes.get(index_name)
        if index and index.get("IndexStatus") == "ACTIVE":
            return
        if index and index.get("IndexStatus") == "DELETING":
            raise MigrationSafetyError(f"{index_name} is being deleted")
        if monotonic() >= deadline:
            status = index.get("IndexStatus", "not present") if index else "not present"
            raise TimeoutError(
                f"{index_name} did not become ACTIVE; final status: {status}"
            )
        sleep(poll_seconds)


def _parse_args(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser(
        "prepare",
        help="Create and validate an UPDATE change set without executing it",
    )
    prepare.add_argument("--stage", choices=STAGE_INDEXES, required=True)
    prepare.add_argument("--stack-name", default=DEFAULT_STACK_NAME)
    prepare.add_argument("--region", default=DEFAULT_REGION)
    prepare.add_argument("--table-name", default=DEFAULT_TABLE_NAME)

    cors = commands.add_parser(
        "prepare-cors-correction",
        help="Create and validate a FoundlyHttpApi CORS-only UPDATE change set",
    )
    cors.add_argument("--stack-name", default=DEFAULT_STACK_NAME)
    cors.add_argument("--region", default=DEFAULT_REGION)

    detach = commands.add_parser(
        "prepare-dependency-detachment",
        help="Create and validate the ClaimsTable ARN dependency change set",
    )
    detach.add_argument("--stack-name", default=DEFAULT_STACK_NAME)
    detach.add_argument("--region", default=DEFAULT_REGION)
    detach.add_argument("--table-name", default=DEFAULT_TABLE_NAME)

    venues_prepare = commands.add_parser(
        "prepare-venues-gsi",
        help="Create and validate a VenuesTable GSI1-only UPDATE change set",
    )
    venues_prepare.add_argument("--stack-name", default=DEFAULT_STACK_NAME)
    venues_prepare.add_argument("--region", default=DEFAULT_REGION)
    venues_prepare.add_argument("--table-name", default=DEFAULT_VENUES_TABLE_NAME)

    venues_execute = commands.add_parser(
        "execute-venues-gsi",
        help="Execute a reviewed VenuesTable GSI1 change set after explicit approval",
    )
    venues_execute.add_argument("--stack-name", default=DEFAULT_STACK_NAME)
    venues_execute.add_argument("--region", default=DEFAULT_REGION)
    venues_execute.add_argument("--table-name", default=DEFAULT_VENUES_TABLE_NAME)
    venues_execute.add_argument("--change-set-arn", required=True)
    venues_execute.add_argument(
        "--approve-venues-gsi1",
        action="store_true",
        help="Confirm explicit approval to execute this GSI1-only change set",
    )
    venues_execute.add_argument("--timeout-seconds", type=int, default=3600)
    venues_execute.add_argument("--poll-seconds", type=int, default=10)

    verify = commands.add_parser("wait-active", help="Wait for a GSI to become ACTIVE")
    target = verify.add_mutually_exclusive_group(required=True)
    target.add_argument("--stage", choices=STAGE_INDEXES)
    target.add_argument("--index-name", choices=("GSI1",))
    verify.add_argument("--region", default=DEFAULT_REGION)
    verify.add_argument("--table-name")
    verify.add_argument("--timeout-seconds", type=int, default=3600)
    verify.add_argument("--poll-seconds", type=int, default=10)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    args = _parse_args(arguments)
    session = boto3.Session(region_name=args.region)
    try:
        if args.command in {
            "prepare",
            "prepare-dependency-detachment",
            "prepare-cors-correction",
            "prepare-venues-gsi",
            "execute-venues-gsi",
        }:
            migration = ClaimsGsiMigration(
                session.client("cloudformation"),
                session.client("dynamodb"),
            )
            if args.command == "prepare-cors-correction":
                print(
                    migration.prepare_cors_correction_change_set(
                        stack_name=args.stack_name
                    )
                )
            elif args.command == "prepare-venues-gsi":
                print(
                    migration.prepare_venues_gsi_change_set(
                        stack_name=args.stack_name,
                        expected_table_name=args.table_name,
                    )
                )
            elif args.command == "execute-venues-gsi":
                migration.execute_venues_gsi_change_set(
                    args.change_set_arn,
                    approved=args.approve_venues_gsi1,
                    stack_name=args.stack_name,
                    expected_table_name=args.table_name,
                    wait_timeout_seconds=args.timeout_seconds,
                    poll_seconds=args.poll_seconds,
                )
                print(f"GSI1 is ACTIVE on {args.table_name}")
            elif args.command == "prepare-dependency-detachment":
                change_set_arn, indirect_updates = (
                    migration.prepare_dependency_detachment_change_set(
                        stack_name=args.stack_name,
                        expected_table_name=args.table_name,
                    )
                )
                print(change_set_arn)
                print("Direct update: FoundlyApiFunctionRole Policies")
                if indirect_updates:
                    print("Expected indirect dependency updates:")
                    for update in indirect_updates:
                        print(f"- {update}")
                else:
                    print("Expected indirect dependency updates: none")
            else:
                change_set_arn = migration.prepare_change_set(
                    args.stage,
                    stack_name=args.stack_name,
                    expected_table_name=args.table_name,
                )
                print(change_set_arn)
        else:
            if args.stage is not None:
                index_name = STAGE_INDEXES[args.stage][-1]
                default_table_name = DEFAULT_TABLE_NAME
            elif args.index_name is not None:
                index_name = args.index_name
                default_table_name = DEFAULT_VENUES_TABLE_NAME
            else:
                raise MigrationSafetyError(
                    "wait-active requires a migration stage or GSI index name"
                )
            table_name = args.table_name or default_table_name
            wait_for_gsi_active(
                session.client("dynamodb"),
                table_name,
                index_name,
                timeout_seconds=args.timeout_seconds,
                poll_seconds=args.poll_seconds,
            )
            print(f"{index_name} is ACTIVE on {table_name}")
    except (MigrationSafetyError, ClientError, TimeoutError, WaiterError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
