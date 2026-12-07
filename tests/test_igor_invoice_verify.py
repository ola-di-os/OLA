import hashlib
import json

import pytest

from app import business_runtime, nina_execution
from app.database import SessionLocal
from app.igor import IgorVerifier
from app.models import EvidenceRecord
from app.hashchain import canonical_json
from app.invoice_contract import MODEL_PROFILE_SHA256
from test_invoice_runtime import _prepare, _extraction, _fake_model
from test_invoice_document_upload import _build_pdf


def _invoice_execution(
    monkeypatch, tmp_path, output=None, pdf_content=None, model_overrides=None
):
    tenant_id, requester_id, task, context, manifest = _prepare(
        monkeypatch, tmp_path, pdf_content=pdf_content
    )
    extracted = _extraction() if output is None else output
    monkeypatch.setattr(
        business_runtime,
        "_invoke_llm",
        lambda agent, prompt, model_context: _fake_model(
            extracted, **(model_overrides or {})
        ),
        raising=False,
    )
    result = business_runtime.run_invoice_verify(
        tenant_id, requester_id, task, context
    )
    with SessionLocal() as db:
        rows = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).order_by(EvidenceRecord.seq.asc()).all()
    records = [{
        "id": row.id,
        "tenant_id": row.tenant_id,
        "seq": row.seq,
        "prev_hash": row.prev_hash,
        "record_hash": row.record_hash,
        "record_type": row.record_type,
        "payload_json": row.payload_json,
    } for row in rows]
    document = json.loads(task)["document"]
    expected_context = {
        "tenant_id": tenant_id,
        "order_id": context["order_id"],
        "execution_job_id": context["execution_job_id"],
        "request_hash": context["request_hash"],
        "requester_id": requester_id,
        "task_hash": context["task_hash"],
        "service_id": "invoice.verify",
        "service_version": "1.0.0",
        "document_id": document["document_id"],
        "document_sha256": document["sha256"],
        "document_storage_version": manifest["storage_version"],
        "model_profile_sha256": MODEL_PROFILE_SHA256,
    }
    return tenant_id, task, context, manifest, result, records, expected_context


def _verify(
    task, result, records, context, run_id,
    expected_provider="openai",
    expected_model="ci-invoice-model-2026-12",
):
    return IgorVerifier().verify_records(
        records,
        "a" * 40,
        task,
        result,
        expected_provider=expected_provider,
        expected_model=expected_model,
        expected_run_id=run_id,
        expected_context=context,
    )


def test_igor_verifies_final_invoice_result_against_pdf_and_paid_order_context(
    monkeypatch, tmp_path
):
    _tenant, task, _context, _manifest, result, records, expected = _invoice_execution(
        monkeypatch, tmp_path
    )

    verification = _verify(task, result["final_result"], records, expected, result["run_id"])

    assert verification.status == "VERIFIED", verification
    assert verification.checks["business_result_digest"] is True
    assert verification.checks["service_context"] is True
    assert verification.checks["invoice_business_result"] is True


@pytest.mark.parametrize("field", [
    "order_id",
    "execution_job_id",
    "request_hash",
    "requester_id",
    "service_id",
    "service_version",
    "document_id",
    "document_sha256",
    "document_storage_version",
    "model_profile_sha256",
    "tenant_id",
])
def test_igor_blocks_mismatched_invoice_execution_context(monkeypatch, tmp_path, field):
    _tenant, task, _context, _manifest, result, records, expected = _invoice_execution(
        monkeypatch, tmp_path
    )
    changed = dict(expected)
    changed[field] = "f" * 64 if "sha256" in field or field == "request_hash" else "wrong-context-value"

    verification = _verify(task, result["final_result"], records, changed, result["run_id"])

    assert verification.status == "BLOCK", verification


def test_igor_blocks_tampered_business_result_even_with_same_execution_evidence(
    monkeypatch, tmp_path
):
    _tenant, task, _context, _manifest, result, records, expected = _invoice_execution(
        monkeypatch, tmp_path
    )
    changed = json.loads(canonical_json(result["final_result"]))
    changed["invoice"]["gross_amount"] = "999.00"

    verification = _verify(task, changed, records, expected, result["run_id"])

    assert verification.status == "BLOCK", verification


def test_igor_reopens_original_pdf_and_blocks_after_ciphertext_tampering(
    monkeypatch, tmp_path
):
    tenant_id, task, _context, manifest, result, records, expected = _invoice_execution(
        monkeypatch, tmp_path
    )
    ciphertext_path = (
        tmp_path / tenant_id / (manifest["document_id"] + ".pdf.enc")
    )
    ciphertext = bytearray(ciphertext_path.read_bytes())
    ciphertext[-1] ^= 0x01
    ciphertext_path.write_bytes(ciphertext)

    verification = _verify(task, result["final_result"], records, expected, result["run_id"])

    assert verification.status == "BLOCK", verification


def test_nina_execution_passes_final_business_result_and_context_to_igor(
    monkeypatch, tmp_path
):
    tenant_id, requester_id, task, context, _manifest = _prepare(
        monkeypatch, tmp_path
    )
    output = _extraction()
    monkeypatch.setattr(
        business_runtime,
        "_invoke_llm",
        lambda agent, prompt, model_context: _fake_model(output),
        raising=False,
    )
    verified_result_objects = []
    original_verify_records = IgorVerifier.verify_records

    def _capture_igor_result(self, records, expected_commit, expected_task,
                             expected_result, *args, **kwargs):
        if kwargs.get("expected_context") is not None:
            verified_result_objects.append(expected_result)
        return original_verify_records(
            self, records, expected_commit, expected_task, expected_result,
            *args, **kwargs,
        )

    monkeypatch.setattr(IgorVerifier, "verify_records", _capture_igor_result)

    result = nina_execution.run_nina_task(
        tenant_id,
        requester_id,
        task,
        ["invoice.verify"],
        execution_context=context,
    )

    assert result["igor"]["status"] == "VERIFIED", result["igor"]
    assert result["provenance"]["status"] == "VERIFIED"
    assert result["business_result_sha256"]
    assert len(verified_result_objects) == 1
    assert result["decision_report"]["business_result"] is verified_result_objects[0]
    assert (
        canonical_json(result["decision_report"]["business_result"]).encode("utf-8")
        == canonical_json(verified_result_objects[0]).encode("utf-8")
    )
    assert (
        result["decision_report"]["business_result_sha256"]
        == result["business_result_sha256"]
    )

    with SessionLocal() as db:
        records = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).order_by(EvidenceRecord.seq.asc()).all()
    provenance = [
        json.loads(record.payload_json)
        for record in records
        if record.record_type == "provenance.runtime"
    ]
    assert len(provenance) == 1
    assert provenance[0]["result"] is None
    assert provenance[0]["business_result_sha256"] == result["business_result_sha256"]
    assert provenance[0]["order_id"] == context["order_id"]
    assert provenance[0]["execution_job_id"] == context["execution_job_id"]
    assert "Example GmbH" not in records[-2].payload_json
    assert "1000.00" not in records[-2].payload_json

    candidate_records = [
        record for record in records if record.record_type == "decision.candidate"
    ]
    assert len(candidate_records) == 1
    candidate_payload = json.loads(candidate_records[0].payload_json)
    assert candidate_records[0].id in result["decision_report"]["evidence_ids"]
    assert candidate_payload["decision_report_sha256"] == (
        result["decision_report"]["report_sha256"]
    )



def test_igor_classifies_missing_currency_as_unresolved_not_discrepancy(
    monkeypatch, tmp_path
):
    output = _extraction()
    output["currency"] = None
    output["source_refs"] = [
        reference for reference in output["source_refs"]
        if reference["field"] != "currency"
    ]
    result_data = _invoice_execution(monkeypatch, tmp_path, output=output)
    _tenant, task, _context, _manifest, result, records, expected = result_data

    assert result["business_result"]["verification_status"] == "UNRESOLVED"
    verification = _verify(
        task, result["final_result"], records, expected, result["run_id"]
    )
    assert verification.status == "VERIFIED", verification
    assert verification.checks["invoice_business_result"] is True


def test_igor_verifies_a_source_supported_invoice_discrepancy(
    monkeypatch, tmp_path
):
    output = _extraction()
    output["vat_amount"] = "211.00"
    output["gross_amount"] = "1211.00"
    output["line_items"][0]["vat_amount"] = "211.00"
    output["line_items"][0]["gross_amount"] = "1211.00"
    for reference in output["source_refs"]:
        if reference["field"] == "vat_amount":
            reference["quote"] = "VAT Amount: 211.00"
        elif reference["field"] == "gross_amount":
            reference["quote"] = "Gross Amount: 1211.00"
        elif reference["field"] == "line_item_1":
            reference["quote"] = "Line Item: Consulting 1000.00 211.00 1211.00"

    result_data = _invoice_execution(
        monkeypatch,
        tmp_path,
        output=output,
        pdf_content=_build_pdf(vat_amount="211.00", gross_amount="1211.00"),
    )
    _tenant, task, _context, _manifest, result, records, expected = result_data

    verification = _verify(
        task, result["final_result"], records, expected, result["run_id"]
    )

    assert result["business_result"]["verification_status"] == "DISCREPANCY"
    assert verification.status == "VERIFIED", verification
    assert verification.checks["invoice_business_result"] is True


def test_igor_blocks_model_extraction_that_conflicts_with_original_pdf(
    monkeypatch, tmp_path
):
    output = _extraction()
    output["vat_amount"] = "211.00"
    output["gross_amount"] = "1211.00"
    result_data = _invoice_execution(monkeypatch, tmp_path, output=output)
    _tenant, task, _context, _manifest, result, records, expected = result_data

    verification = _verify(
        task, result["final_result"], records, expected, result["run_id"]
    )

    assert result["business_result"]["verification_status"] == "DISCREPANCY"
    assert verification.status == "BLOCK", verification
    assert verification.checks["invoice_business_result"] is False



def test_igor_accepts_ollama_derived_response_fingerprint_as_derived_not_provider_id(
    monkeypatch, tmp_path
):
    ollama_id = "ollama:derived:" + hashlib.sha256(
        b"model-created-at-and-response-content"
    ).hexdigest()
    overrides = {
        "provider": "ollama",
        "model": "qwen3.5:4b",
        "response_id": ollama_id,
        "response_id_kind": "derived_response_fingerprint",
    }
    _tenant, task, _context, _manifest, result, records, expected = _invoice_execution(
        monkeypatch, tmp_path, model_overrides=overrides
    )

    verification = _verify(
        task,
        result["final_result"],
        records,
        expected,
        result["run_id"],
        expected_provider="ollama",
        expected_model="qwen3.5:4b",
    )

    assert result["business_result"]["model"]["response_id"] == ollama_id
    assert result["business_result"]["model"]["response_id_kind"] == (
        "derived_response_fingerprint"
    )
    assert verification.status == "VERIFIED", verification


def test_igor_rejects_mislabeled_ollama_fingerprint_as_provider_assigned_id(
    monkeypatch, tmp_path
):
    overrides = {
        "provider": "ollama",
        "model": "qwen3.5:4b",
        "response_id": "ollama:derived:" + "a" * 64,
        "response_id_kind": "derived_response_fingerprint",
    }
    _tenant, _task, _context, _manifest, result, _records, expected = _invoice_execution(
        monkeypatch, tmp_path, model_overrides=overrides
    )
    changed = json.loads(canonical_json(result["final_result"]))
    changed["model"]["response_id_kind"] = "provider_response_id"

    with pytest.raises(ValueError, match="real Model A provenance is incomplete"):
        IgorVerifier()._verify_invoice_business_result(changed, expected)
