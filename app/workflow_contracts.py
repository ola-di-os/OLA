"""Shared structural contract for NINA worker responses.

This module defines shape only. Scenario-specific semantic acceptance remains
an independent verifier responsibility and is never inferred from JSON validity.
"""
import json


MAX_WORKER_RESPONSE_BYTES = 8192
MAX_WORKER_FINDINGS = 20
MAX_WORKER_TEXT_ITEMS = 20
MAX_WORKER_FIELD_CHARS = 1000

NINA_WORKER_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["PASS", "CONDITIONAL", "FAIL", "UNKNOWN"],
        },
        "findings": {
            "type": "array",
            "maxItems": MAX_WORKER_FINDINGS,
            "items": {
                "type": "object",
                "properties": {
                    "severity": {
                        "type": "string",
                        "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
                    },
                    "fact": {"type": "string", "minLength": 1, "maxLength": MAX_WORKER_FIELD_CHARS},
                    "risk": {"type": "string", "minLength": 1, "maxLength": MAX_WORKER_FIELD_CHARS},
                },
                "required": ["severity", "fact", "risk"],
                "additionalProperties": False,
            },
        },
        "unknowns": {
            "type": "array",
            "maxItems": MAX_WORKER_TEXT_ITEMS,
            "items": {"type": "string", "minLength": 1, "maxLength": MAX_WORKER_FIELD_CHARS},
        },
        "recommendations": {
            "type": "array",
            "maxItems": MAX_WORKER_TEXT_ITEMS,
            "items": {"type": "string", "minLength": 1, "maxLength": MAX_WORKER_FIELD_CHARS},
        },
    },
    "required": ["decision", "findings", "unknowns", "recommendations"],
    "additionalProperties": False,
}


def build_nina_plan_schema(allowed_tools, *, independent_only=False):
    """Build the same strict DAG schema for every configured LLM provider."""
    if not isinstance(allowed_tools, (list, tuple)) or not allowed_tools:
        raise ValueError("allowed_tools must be a non-empty sequence")
    tools = list(allowed_tools)
    if any(not isinstance(tool, str) or not tool.strip() for tool in tools):
        raise ValueError("allowed_tools must contain unique non-empty strings")
    if len(tools) != len(set(tools)):
        raise ValueError("allowed_tools must contain unique non-empty strings")
    if not isinstance(independent_only, bool):
        raise ValueError("independent_only must be boolean")

    nodes = {
        "type": "array",
        "minItems": 2 if independent_only else 1,
        "maxItems": 4 if independent_only else 16,
        "items": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "string",
                    "pattern": "^[a-zA-Z][a-zA-Z0-9_-]{0,39}$",
                },
                "tool": {"type": "string", "enum": tools},
                "task": {"type": "string", "minLength": 1, "maxLength": 1000},
                "needs": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "pattern": "^[a-zA-Z][a-zA-Z0-9_-]{0,39}$",
                    },
                },
            },
            "required": ["id", "tool", "task", "needs"],
            "additionalProperties": False,
        },
    }
    if independent_only:
        nodes["items"]["properties"]["needs"]["maxItems"] = 0

    return {
        "type": "object",
        "properties": {"nodes": nodes},
        "required": ["nodes"],
        "additionalProperties": False,
    }


def _object_without_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError("non-finite JSON number")


def strict_json_loads(raw_output):
    if not isinstance(raw_output, str):
        raise ValueError("JSON source must be text")
    return json.loads(
        raw_output,
        object_pairs_hook=_object_without_duplicate_keys,
        parse_constant=_reject_json_constant,
    )


def _bounded_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    if len(value) > MAX_WORKER_FIELD_CHARS:
        raise ValueError(f"{field} exceeds the worker response limit")
    return value


def validate_worker_output(raw_output):
    """Parse and enforce the fixed worker shape; never repair malformed output."""
    if isinstance(raw_output, str):
        try:
            encoded = raw_output.encode("utf-8")
        except UnicodeError:
            raise ValueError("worker response is not valid UTF-8") from None
        if len(encoded) > MAX_WORKER_RESPONSE_BYTES:
            raise ValueError("worker response exceeds the byte limit")
        try:
            parsed = strict_json_loads(raw_output)
        except (json.JSONDecodeError, TypeError):
            raise ValueError("worker response is not strict JSON") from None
    elif isinstance(raw_output, dict):
        parsed = raw_output
        encoded = json.dumps(
            parsed, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        if len(encoded) > MAX_WORKER_RESPONSE_BYTES:
            raise ValueError("worker response exceeds the byte limit")
    else:
        raise ValueError("worker response must be JSON text or an object")

    required = {"decision", "findings", "unknowns", "recommendations"}
    if not isinstance(parsed, dict) or set(parsed) != required:
        raise ValueError("worker response fields do not match the contract")
    if (not isinstance(parsed["decision"], str)
            or parsed["decision"] not in {"PASS", "CONDITIONAL", "FAIL", "UNKNOWN"}):
        raise ValueError("worker decision is outside the contract")

    findings = parsed["findings"]
    if not isinstance(findings, list) or len(findings) > MAX_WORKER_FINDINGS:
        raise ValueError("worker findings are outside the contract")
    for finding in findings:
        if not isinstance(finding, dict) or set(finding) != {"severity", "fact", "risk"}:
            raise ValueError("worker finding fields do not match the contract")
        if (not isinstance(finding["severity"], str)
                or finding["severity"] not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}):
            raise ValueError("worker finding severity is outside the contract")
        _bounded_text(finding["fact"], "finding.fact")
        _bounded_text(finding["risk"], "finding.risk")

    for field in ("unknowns", "recommendations"):
        values = parsed[field]
        if not isinstance(values, list) or len(values) > MAX_WORKER_TEXT_ITEMS:
            raise ValueError(f"worker {field} are outside the contract")
        for value in values:
            _bounded_text(value, field)

    return parsed
