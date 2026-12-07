import json
import pytest
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from invoice_spike_fixtures import generate_invoice_fixtures
from invoice_spike import (
    ModelCallBudgetExceeded,
    _limited_model_invoker,
    run_spike,
)


def test_synthetic_invoice_fixture_set_contains_24_text_layer_pdfs_and_expectations(
    tmp_path,
):
    fixture_root = ROOT / "tests" / "fixtures" / "invoices"
    cases = generate_invoice_fixtures(fixture_root)

    assert len(cases) == 24
    pdfs = sorted((fixture_root / "pdf").glob("*.pdf"))
    expected = sorted((fixture_root / "expected").glob("*.json"))
    assert len(pdfs) == 24
    assert len(expected) == 24
    for pdf_path in pdfs:
        reader = PdfReader(str(pdf_path), strict=True)
        assert len(reader.pages) == 1
        assert len((reader.pages[0].extract_text() or "").strip()) >= 40
        expected_path = fixture_root / "expected" / (pdf_path.stem + ".json")
        payload = json.loads(expected_path.read_text(encoding="utf-8"))
        assert payload["case_id"] == pdf_path.stem
        assert payload["expected_status"] in {"CONSISTENT", "DISCREPANCY", "UNRESOLVED"}


def test_mock_spike_runs_each_pdf_through_encrypted_store_business_runtime_and_igor(
    monkeypatch, tmp_path,
):
    from app import main as main_module

    uploaded_documents = []
    original_store = main_module.store_invoice_pdf

    def _record_http_upload(tenant_id, owner_id, content):
        uploaded_documents.append((tenant_id, owner_id, len(content)))
        return original_store(tenant_id, owner_id, content)

    monkeypatch.setattr(main_module, "store_invoice_pdf", _record_http_upload)
    fixture_root = ROOT / "tests" / "fixtures" / "invoices"
    result = run_spike(
        mode="mock",
        fixtures_root=ROOT / "tests" / "fixtures" / "invoices",
        work_dir=tmp_path / "work",
        output_dir=ROOT / "reports" / "invoice-spike",
        write_example_report=True,
    )

    assert len(uploaded_documents) == 24
    assert result["total_invoices"] == 24
    assert result["processed_invoices"] == 24
    assert result["run_mode"] == "FIXTURE_MOCK"
    assert result["provider"] == "fixture"
    assert result["model_call_count"] == 0
    assert result["json_retry_count"] == 0
    assert result["average_invoice_seconds"] >= 0
    assert result["max_invoice_seconds"] >= result["average_invoice_seconds"]
    assert result["fully_correct_invoices"] == 24
    assert result["invoices_with_errors"] == 0
    assert result["expected_intentional_errors"] >= 8
    assert result["intentional_errors_detected"] == result["expected_intentional_errors"]
    assert result["false_alarms"] == 0
    assert result["missed_intentional_errors"] == 0
    assert result["igor_verified"] == 24
    assert result["igor_blocked_or_failed"] == 0
    assert result["model_evidence"] == "FIXTURE_MOCK_NOT_MODEL_QUALITY_EVIDENCE"
    assert result["raw_invoice_content_included"] is False
    assert result["raw_invoice_content_written_to_evidence"] is False
    assert result["field_mismatches"] == {}
    assert result["detected_errors_by_field"] == {
        "currency": 1,
        "date": 1,
        "gross_amount": 2,
        "invoice_number": 5,
        "net_amount": 1,
        "supplier_name": 1,
        "vat_amount": 2,
        "vat_rate_percent": 2,
    }
    assert result["systematic_field_patterns_at_3_or_more"] == []
    assert (ROOT / "reports" / "invoice-spike" / "invoice-spike-mock.json").is_file()
    assert (
        ROOT / "docs" / "invoice-pilot" / "examples"
        / "synthetic-customer-report.json"
    ).is_file()
    assert len(list((fixture_root / "pdf").glob("*.pdf"))) == 24
    assert len(list((fixture_root / "expected").glob("*.json"))) == 24


def test_mock_spike_supports_single_invoice_case_selection(monkeypatch, tmp_path):
    from app import main as main_module

    uploaded_documents = []
    original_store = main_module.store_invoice_pdf

    def _record_http_upload(tenant_id, owner_id, content):
        uploaded_documents.append((tenant_id, owner_id, len(content)))
        return original_store(tenant_id, owner_id, content)

    monkeypatch.setattr(main_module, "store_invoice_pdf", _record_http_upload)
    result = run_spike(
        mode="mock",
        fixtures_root=ROOT / "tests" / "fixtures" / "invoices",
        work_dir=tmp_path / "single-work",
        output_dir=tmp_path / "single-report",
        write_example_report=False,
        case_id="invoice-003",
    )

    assert len(uploaded_documents) == 1
    assert result["total_invoices"] == 1
    assert result["selected_case_ids"] == ["invoice-003"]
    assert result["fully_correct_invoices"] == 1
    assert result["igor_verified"] == 1
    assert result["igor_blocked_or_failed"] == 0
    assert result["model_evidence"] == "FIXTURE_MOCK_NOT_MODEL_QUALITY_EVIDENCE"



def test_model_call_budget_blocks_before_exceeding_limit():
    state = {"count": 0}
    invoked = []

    def _provider_call(value):
        invoked.append(value)
        return value

    bounded = _limited_model_invoker(_provider_call, state, 1)
    assert bounded("first") == "first"
    with pytest.raises(ModelCallBudgetExceeded, match="next inference request was not sent"):
        bounded("second")

    assert state["count"] == 1
    assert invoked == ["first"]
