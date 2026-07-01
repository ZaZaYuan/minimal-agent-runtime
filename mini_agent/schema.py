"""A deliberately small JSON Schema validator for tool arguments.

The runtime supports the subset needed by the built-in tools: type,
properties, required, additionalProperties, enum, items, numeric bounds and
string length. Keeping this in the project avoids outsourcing the core tool
contract to an Agent framework or a third-party package.
"""

from __future__ import annotations

from typing import Any

from .errors import SchemaValidationError


def validate_json_schema(
    value: Any, schema: dict[str, Any], path: str = "$"
) -> None:
    expected_type = schema.get("type")
    if expected_type is not None:
        _validate_type(value, expected_type, path)

    if "enum" in schema and value not in schema["enum"]:
        raise SchemaValidationError(
            f"{path} must be one of {schema['enum']!r}; got {value!r}"
        )

    if expected_type == "object":
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                raise SchemaValidationError(f"{path}.{key} is required")

        if schema.get("additionalProperties", True) is False:
            extras = set(value) - set(properties)
            if extras:
                raise SchemaValidationError(
                    f"{path} contains unknown fields: {sorted(extras)!r}"
                )

        for key, child in value.items():
            if key in properties:
                validate_json_schema(child, properties[key], f"{path}.{key}")

    elif expected_type == "array":
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if min_items is not None and len(value) < min_items:
            raise SchemaValidationError(
                f"{path} must contain at least {min_items} items"
            )
        if max_items is not None and len(value) > max_items:
            raise SchemaValidationError(
                f"{path} must contain at most {max_items} items"
            )
        item_schema = schema.get("items")
        if item_schema:
            for index, item in enumerate(value):
                validate_json_schema(item, item_schema, f"{path}[{index}]")

    elif expected_type == "string":
        min_length = schema.get("minLength")
        max_length = schema.get("maxLength")
        if min_length is not None and len(value) < min_length:
            raise SchemaValidationError(
                f"{path} must be at least {min_length} characters"
            )
        if max_length is not None and len(value) > max_length:
            raise SchemaValidationError(
                f"{path} must be at most {max_length} characters"
            )

    elif expected_type in {"number", "integer"}:
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            raise SchemaValidationError(f"{path} must be >= {minimum}")
        if maximum is not None and value > maximum:
            raise SchemaValidationError(f"{path} must be <= {maximum}")


def _validate_type(value: Any, expected_type: str, path: str) -> None:
    type_checks = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "number": lambda item: (
            isinstance(item, (int, float)) and not isinstance(item, bool)
        ),
        "integer": lambda item: (
            isinstance(item, int) and not isinstance(item, bool)
        ),
        "boolean": lambda item: isinstance(item, bool),
        "null": lambda item: item is None,
    }
    check = type_checks.get(expected_type)
    if check is None:
        raise SchemaValidationError(
            f"{path} uses unsupported schema type {expected_type!r}"
        )
    if not check(value):
        raise SchemaValidationError(
            f"{path} must be {expected_type}; got {type(value).__name__}"
        )

