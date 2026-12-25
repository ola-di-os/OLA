"""Strict structured response contract shared by all NINA worker providers."""
from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class NinaFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
    fact: str = Field(min_length=1, max_length=2000)
    risk: str = Field(min_length=1, max_length=2000)


WorkerText = Annotated[str, Field(min_length=1, max_length=2000)]


class NinaWorkerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Literal["PASS", "CONDITIONAL", "FAIL", "UNKNOWN"]
    findings: list[NinaFinding] = Field(min_length=1, max_length=32)
    unknowns: list[WorkerText] = Field(min_length=1, max_length=32)
    recommendations: list[WorkerText] = Field(min_length=1, max_length=32)


# Keep the wire contract in the portable JSON Schema subset shared by OpenAI
# Responses and Ollama. Pydantic independently enforces the same fields/types
# after the provider response is received; no $ref/$defs expansion is required.
NINA_WORKER_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["PASS", "CONDITIONAL", "FAIL", "UNKNOWN"],
        },
        "findings": {
            "type": "array",
            "minItems": 1,
            "maxItems": 32,
            "items": {
                "type": "object",
                "properties": {
                    "severity": {
                        "type": "string",
                        "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"],
                    },
                    "fact": {"type": "string", "minLength": 1, "maxLength": 2000},
                    "risk": {"type": "string", "minLength": 1, "maxLength": 2000},
                },
                "required": ["severity", "fact", "risk"],
                "additionalProperties": False,
            },
        },
        "unknowns": {
            "type": "array",
            "minItems": 1,
            "maxItems": 32,
            "items": {"type": "string", "minLength": 1, "maxLength": 2000},
        },
        "recommendations": {
            "type": "array",
            "minItems": 1,
            "maxItems": 32,
            "items": {"type": "string", "minLength": 1, "maxLength": 2000},
        },
    },
    "required": ["decision", "findings", "unknowns", "recommendations"],
    "additionalProperties": False,
}
NINA_WORKER_RESPONSE_SCHEMA_ID = "ola.nina-worker-response/v1"


def validate_nina_worker_response(value: str | dict) -> dict:
    """Parse and strictly validate one model response; never repair malformed JSON."""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            raise ValueError("NINA worker response is not strict JSON") from None
    else:
        parsed = value
    if not isinstance(parsed, dict):
        raise ValueError("NINA worker response must be a JSON object")
    try:
        model = NinaWorkerResponse.model_validate(parsed, strict=True)
    except ValidationError:
        raise ValueError("NINA worker response does not satisfy ola.nina-worker-response/v1") from None
    return model.model_dump(mode="json")
