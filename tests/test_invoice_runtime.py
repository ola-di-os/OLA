import hashlib
import json
import uuid

import pytest

from app import business_runtime
from app.database import SessionLocal
from app.document_store import store_invoice_pdf
from app.hashchain import canonical_json
from app.invoice_contract import (
    MODEL_PROFILE_SHA256,
    build_invoice_intent,
)
from app.models import EvidenceRecord, Tenant
from test_invoice_document_upload import _build_pdf, _document_keyring


def _extraction():
    return {
        "invoice_number": "TEST-INV-001",
        "supplier_name": "Example GmbH",
        "invoice_date": None,
        "currency": "EUR",
        "net_amount": "1000.00",
        "vat_rate_percent": "21",
        "vat_amount": "210.00",
        "gross_amount": "1210.00",
        "line_items": [{
            "description": "Consulting",
            "net_amount": "1000.00",
            "vat_amount": "210.00",
            "gross_amount": "1210.00",
        }],
        "unresolved_items": [],
        "source_refs": [
            {"field": "invoice_number", "page": 1, "quote": "Invoice Number: TEST-INV-001"},
            {"field": "supplier_name", "page": 1, "quote": "Supplier: Example GmbH"},
            {"field": "currency", "page": 1, "quote": "Currency: EUR"},
            {"field": "net_amount", "page": 1, "quote": "Net Amount: 1000.00"},
            {"field": "vat_rate_percent", "page": 1, "quote": "VAT Rate: 21"},
            {"field": "vat_amount", "page": 1, "quote": "VAT Amount: 210.00"},
            {"field": "gross_amount", "page": 1, "quote": "Gross Amount: 1210.00"},
            {"field": "line_item_1", "page": 1, "quote": "Line Item: Consulting 1000.00 210.00 1210.00"},
        ],
    }


def _prepare(monkeypatch, tmp_path, pdf_content=None):
    monkeypatch.setenv("OLA_DOCUMENT_STORE_PATH", str(tmp_path))
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", _document_keyring())
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", "doc-test-1")
    monkeypatch.setenv("OLA_RUNTIME_COMMIT", "a" * 40)

    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    execution_job_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="invoice-runtime-contract-test"))
        db.commit()

    manifest = store_invoice_pdf(
        tenant_id, requester_id,
        _build_pdf() if pdf_content is None else pdf_content,
    )
    task = build_invoice_intent(manifest["document_id"], manifest["sha256"])
    context = {
        "order_id": order_id,
        "execution_job_id": execution_job_id,
        "request_hash": hashlib.sha256(task.encode("utf-8")).hexdigest(),
        "task_hash": hashlib.sha256(task.encode("utf-8")).hexdigest(),
        "requester_id": requester_id,
    }
    return tenant_id, requester_id, task, context, manifest


def _fake_model(output, **overrides):
    result = {
        "provider": "openai",
        "model": "ci-invoice-model-2026-12",
        "invocation_type": "real_llm",
        "response_id": "resp_invoice_runtime_contract_001",
        "prompt_digest": "b" * 64,
        "output": json.dumps(output, sort_keys=True, separators=(",", ":")),
    }
    result.update(overrides)
    return result


def test_invoice_verify_returns_sealed_business_result_from_original_pdf(monkeypatch, tmp_path):
    tenant_id, requester_id, task, context, manifest = _prepare(monkeypatch, tmp_path)
    output = _extraction()
    monkeypatch.setattr(
        business_runtime,
        "_invoke_llm",
        lambda agent, prompt, model_context: _fake_model(output),
        raising=False,
    )

    result = business_runtime.run_invoice_verify(
        tenant_id, requester_id, task, context
    )

    business = result["business_result"]
    assert result["status"] == "VERIFIED"
    assert result["final_result"] == business
    assert business["schema"] == "ola.invoice-business-result.v1"
    assert business["service_id"] == "invoice.verify"
    assert business["service_version"] == "1.0.0"
    assert business["verification_status"] == "CONSISTENT"
    assert business["calculations"]["expected_vat_amount"] == "210.00"
    assert business["calculations"]["expected_gross_amount"] == "1210.00"
    assert business["payment_action"] == "NONE"
    assert business["model"]["invocation_type"] == "real_llm"
    assert business["model"]["response_id"] == "resp_invoice_runtime_contract_001"
    assert business["model"]["profile_sha256"] == MODEL_PROFILE_SHA256
    assert business["document"]["sha256"] == manifest["sha256"]
    assert result["business_result_sha256"] == hashlib.sha256(
        canonical_json(business).encode("utf-8")
    ).hexdigest()

    with SessionLocal() as db:
        records = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).all()
    assert len(records) == 1
    evidence = json.loads(records[0].payload_json)
    assert evidence["business_result_sha256"] == result["business_result_sha256"]
    assert evidence["service_id"] == "invoice.verify"
    assert evidence["order_id"] == context["order_id"]
    assert evidence["execution_job_id"] == context["execution_job_id"]
    assert "Example GmbH" not in records[0].payload_json
    assert "1000.00" not in records[0].payload_json
    assert "TEST-INV-001" not in records[0].payload_json


@pytest.mark.parametrize(
    "model_overrides",
    [
        {"invocation_type": "local_deterministic_model"},
        {"response_id": None},
        {"response_id": ""},
        {"provider": None},
        {"model": ""},
    ],
)
def test_invoice_verify_fails_closed_when_model_provenance_is_not_real(
    monkeypatch, tmp_path, model_overrides
):
    tenant_id, requester_id, task, context, _manifest = _prepare(monkeypatch, tmp_path)
    output = _extraction()
    monkeypatch.setattr(
        business_runtime,
        "_invoke_llm",
        lambda agent, prompt, model_context: _fake_model(
            output, **model_overrides
        ),
        raising=False,
    )

    with pytest.raises(RuntimeError, match="real Model A"):
        business_runtime.run_invoice_verify(
            tenant_id, requester_id, task, context
        )

    with SessionLocal() as db:
        records = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).all()
    assert records == []


def test_invoice_verify_fails_closed_when_model_adapter_has_no_real_provider(
    monkeypatch, tmp_path
):
    tenant_id, requester_id, task, context, _manifest = _prepare(monkeypatch, tmp_path)
    monkeypatch.setattr(
        business_runtime, "_invoke_llm", lambda *args, **kwargs: None,
        raising=False,
    )

    with pytest.raises(RuntimeError, match="real Model A"):
        business_runtime.run_invoice_verify(
            tenant_id, requester_id, task, context
        )

    with SessionLocal() as db:
        records = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).all()
    assert records == []


def test_invoice_verify_marks_math_discrepancy_without_approving_payment(
    monkeypatch, tmp_path
):
    tenant_id, requester_id, task, context, _manifest = _prepare(monkeypatch, tmp_path)
    output = _extraction()
    output["vat_amount"] = "211.00"
    output["gross_amount"] = "1211.00"
    monkeypatch.setattr(
        business_runtime,
        "_invoke_llm",
        lambda agent, prompt, model_context: _fake_model(output),
        raising=False,
    )

    result = business_runtime.run_invoice_verify(
        tenant_id, requester_id, task, context
    )

    assert result["business_result"]["verification_status"] == "DISCREPANCY"
    assert result["business_result"]["payment_action"] == "NONE"
    assert "reported VAT amount differs from independent recomputation" in (
        result["business_result"]["inconsistencies"]
    )
