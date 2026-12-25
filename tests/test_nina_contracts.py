import pytest

from app.nina_contracts import (
    NINA_WORKER_RESPONSE_SCHEMA,
    NINA_WORKER_RESPONSE_SCHEMA_ID,
    validate_nina_worker_response,
)


def valid_response():
    return {
        "decision": "CONDITIONAL",
        "findings": [{
            "severity": "HIGH",
            "fact": "The last restore test occurred 120 days ago.",
            "risk": "The available evidence does not demonstrate current recoverability.",
        }],
        "unknowns": ["Full-system restore duration is not measured."],
        "recommendations": ["Perform and measure a full-system restore test."],
    }


def test_worker_response_schema_is_strict_and_versioned():
    assert NINA_WORKER_RESPONSE_SCHEMA_ID == "ola.nina-worker-response/v1"
    assert NINA_WORKER_RESPONSE_SCHEMA["type"] == "object"
    assert set(NINA_WORKER_RESPONSE_SCHEMA["required"]) == {
        "decision", "findings", "unknowns", "recommendations"
    }
    assert NINA_WORKER_RESPONSE_SCHEMA["additionalProperties"] is False
    assert NINA_WORKER_RESPONSE_SCHEMA["properties"]["findings"]["minItems"] == 1
    assert NINA_WORKER_RESPONSE_SCHEMA["properties"]["unknowns"]["minItems"] == 1
    assert NINA_WORKER_RESPONSE_SCHEMA["properties"]["recommendations"]["minItems"] == 1
    assert "$defs" not in NINA_WORKER_RESPONSE_SCHEMA
    assert "$ref" not in str(NINA_WORKER_RESPONSE_SCHEMA)


def test_worker_response_accepts_valid_strict_json():
    result = validate_nina_worker_response(valid_response())
    assert result["decision"] == "CONDITIONAL"
    assert result["findings"][0]["severity"] == "HIGH"


@pytest.mark.parametrize("mutate", [
    lambda x: x.update({"untrusted_extra": "not allowed"}),
    lambda x: x.update({"decision": "MAYBE"}),
    lambda x: x.update({"findings": [{"severity": "UNKNOWN", "fact": "x", "risk": "y"}]}),
    lambda x: x.update({"unknowns": "should be an array"}),
])
def test_worker_response_rejects_invalid_structure(mutate):
    value = valid_response()
    mutate(value)
    with pytest.raises(ValueError, match="does not satisfy"):
        validate_nina_worker_response(value)


def test_worker_response_rejects_non_json_text_without_repair():
    with pytest.raises(ValueError, match="strict JSON"):
        validate_nina_worker_response("not json")


def test_worker_response_rejects_empty_sections_and_oversized_text():
    import copy

    for key in ("findings", "unknowns", "recommendations"):
        value = valid_response()
        value[key] = []
        with pytest.raises(ValueError, match="does not satisfy"):
            validate_nina_worker_response(value)

    value = valid_response()
    value["recommendations"][0] = "x" * 2001
    with pytest.raises(ValueError, match="does not satisfy"):
        validate_nina_worker_response(value)
