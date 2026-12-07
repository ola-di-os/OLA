import json
import uuid

import pytest

from app.hashchain import canonical_json
from app.invoice_contract import (
    CONTRACT_ID,
    MODEL_PROFILE,
    MODEL_PROFILE_SHA256,
    SERVICE_ID,
    SERVICE_VERSION,
    InvoiceContractError,
    build_invoice_intent,
    parse_invoice_intent,
)


def valid_intent():
    return {
        "contract": CONTRACT_ID,
        "service_id": SERVICE_ID,
        "service_version": SERVICE_VERSION,
        "document": {
            "document_id": str(uuid.uuid4()),
            "sha256": "a" * 64,
        },
        "model_profile": {
            "id": MODEL_PROFILE["id"],
            "version": MODEL_PROFILE["version"],
            "sha256": MODEL_PROFILE_SHA256,
        },
    }


def test_build_and_parse_canonical_invoice_service_intent():
    document_id = str(uuid.uuid4())
    task = build_invoice_intent(document_id, "b" * 64)
    parsed = parse_invoice_intent(task)

    assert parsed["service_id"] == "invoice.verify"
    assert parsed["service_version"] == "1.0.0"
    assert parsed["document"] == {"document_id": document_id, "sha256": "b" * 64}
    assert parsed["model_profile"]["sha256"] == MODEL_PROFILE_SHA256


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contract", "ola.service-intent.v2"),
        ("service_id", "safe_expression"),
        ("service_version", "9.9.9"),
    ],
)
def test_rejects_unknown_service_contract_and_dispatch_target(field, value):
    intent = valid_intent()
    intent[field] = value
    with pytest.raises(InvoiceContractError):
        parse_invoice_intent(canonical_json(intent))


@pytest.mark.parametrize(
    "document",
    [
        {"document_id": "not-a-uuid", "sha256": "a" * 64},
        {"document_id": str(uuid.uuid4()).upper(), "sha256": "a" * 64},
        {"document_id": str(uuid.uuid4()), "sha256": "A" * 64},
        {"document_id": str(uuid.uuid4()), "sha256": "short"},
        {"document_id": str(uuid.uuid4()), "sha256": "a" * 64, "object_ref": "/etc/passwd"},
    ],
)
def test_rejects_invalid_or_client_controlled_document_reference(document):
    intent = valid_intent()
    intent["document"] = document
    with pytest.raises(InvoiceContractError):
        parse_invoice_intent(canonical_json(intent))


def test_rejects_changed_model_profile_digest():
    intent = valid_intent()
    intent["model_profile"]["sha256"] = "c" * 64
    with pytest.raises(InvoiceContractError, match="Model A profile"):
        parse_invoice_intent(canonical_json(intent))


def test_rejects_extra_fields_duplicate_json_and_noncanonical_encoding():
    task = build_invoice_intent(str(uuid.uuid4()), "d" * 64)
    with pytest.raises(InvoiceContractError, match="canonical JSON"):
        parse_invoice_intent(json.dumps(json.loads(task), indent=2))
    with pytest.raises(InvoiceContractError):
        parse_invoice_intent(task[:-1] + ', "service_id": "safe_expression"}')
    intent = valid_intent()
    intent["client_object_ref"] = "file:///etc/passwd"
    with pytest.raises(InvoiceContractError, match="invalid shape"):
        parse_invoice_intent(canonical_json(intent))


@pytest.mark.parametrize("task", ["", "calculate 2 + 2", "INVOICE_JSON:{\"invoice_id\":\"A\"}", "not json"])
def test_rejects_legacy_arbitrary_paid_tasks(task):
    with pytest.raises(InvoiceContractError):
        parse_invoice_intent(task)
