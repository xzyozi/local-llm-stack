"""JSON Schema to GBNF converter and lightweight validator (ADR-007)."""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any

from local_llm_stack.errors import ConfigurationError

_COMMON_RULES = """ws ::= [ \\t\\n\\r]*
string ::= "\\"" ([^"\\\\\\x7F\\x00-\\x1F] | "\\\\" (["\\\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\\""
number ::= ("-"? ([0-9] | [1-9] [0-9]*)) ("." [0-9]+)? ([eE] [-+]? [0-9]+)?
integer ::= ("-"? ([0-9] | [1-9] [0-9]*))
boolean ::= "true" | "false"
null ::= "null"
value ::= object | array | string | number | boolean | null
object ::= "{" ws (string ws ":" ws value ("," ws string ws ":" ws value)*)? "}" ws
array ::= "[" ws (value ("," ws value)*)? "]" ws
"""


def _build_rule(schema: Mapping[str, Any], name: str, rules: list[str]) -> str:
    if "enum" in schema:
        enum_vals = schema["enum"]
        if not isinstance(enum_vals, list) or not enum_vals:
            raise ConfigurationError("Schema 'enum' must be a non-empty list.", param="response_format")
        alts = []
        for item in enum_vals:
            literal = json.dumps(item, ensure_ascii=False).replace("\\", "\\\\").replace('"', '\\"')
            alts.append(f'"{literal}"')
        rules.append(f"{name} ::= " + " | ".join(alts))
        return name

    schema_type = schema.get("type")
    if schema_type == "string":
        return "string"
    if schema_type == "integer":
        return "integer"
    if schema_type == "number":
        return "number"
    if schema_type == "boolean":
        return "boolean"
    if schema_type == "null":
        return "null"
    if schema_type == "array":
        items = schema.get("items")
        item_rule = _build_rule(items, f"{name}-item", rules) if isinstance(items, Mapping) else "value"
        rules.append(f'{name} ::= "[" ws ({item_rule} (ws "," ws {item_rule})*)? ws "]"')
        return name
    if schema_type == "object":
        props = schema.get("properties")
        if not isinstance(props, Mapping) or not props:
            return "object"
        required = set(schema.get("required", ()))
        parts: list[str] = []
        ordered_keys = [k for k in props.keys() if k in required] + [k for k in props.keys() if k not in required]
        for idx, key in enumerate(ordered_keys):
            prop_schema = props[key]
            if not isinstance(prop_schema, Mapping):
                raise ConfigurationError(f"Property schema for '{key}' must be an object.", param="response_format")
            val_rule = _build_rule(prop_schema, f"{name}-p{idx}", rules)
            key_tok = f'"\\"{key}\\""'
            prefix = '"," ws ' if idx > 0 else ""
            if key in required:
                parts.append(f'{prefix}{key_tok} ws ":" ws {val_rule}')
            else:
                parts.append(f'({prefix}{key_tok} ws ":" ws {val_rule})?')
        rules.append(f'{name} ::= "{{" ws ' + " ws ".join(parts) + ' ws "}"')
        return name

    raise ConfigurationError(
        f"Unsupported JSON Schema type '{schema_type}' for GBNF conversion.",
        param="response_format",
    )


def json_schema_to_gbnf(schema: Mapping[str, Any]) -> str:
    """Convert a JSON Schema subset into llama.cpp GBNF grammar text."""
    rules: list[str] = []
    root_expr = _build_rule(schema, "root-body", rules)
    return "\n".join([f"root ::= ws {root_expr} ws", *rules, _COMMON_RULES.rstrip()]) + "\n"


def _matches_schema(value: Any, schema: Mapping[str, Any]) -> bool:
    if "enum" in schema:
        return value in schema["enum"]

    schema_type = schema.get("type")
    if schema_type == "null":
        return value is None
    if schema_type == "boolean":
        return isinstance(value, bool)
    if schema_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if schema_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if schema_type == "string":
        return isinstance(value, str)
    if schema_type == "array":
        if not isinstance(value, list):
            return False
        items = schema.get("items")
        if isinstance(items, Mapping):
            return all(_matches_schema(item, items) for item in value)
        return True
    if schema_type == "object":
        if not isinstance(value, dict):
            return False
        required = schema.get("required", ())
        for key in required:
            if key not in value:
                return False
        props = schema.get("properties")
        if isinstance(props, Mapping):
            for key, prop_schema in props.items():
                if key in value and isinstance(prop_schema, Mapping):
                    if not _matches_schema(value[key], prop_schema):
                        return False
        return True
    return False


def validate_json_against_schema(text: str, schema: Mapping[str, Any]) -> bool:
    """Validate that model output text is valid JSON matching the schema subset."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return False
    return _matches_schema(parsed, schema)
