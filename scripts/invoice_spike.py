#!/usr/bin/env python3
"""Run the synthetic invoice corpus through the encrypted document store, Model A adapter and IGOR."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import uuid
import ipaddress
from time import perf_counter
from urllib.parse import urlsplit
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from invoice_spike_fixtures import generate_invoice_fixtures
FIELD_MAP = {
    "invoice_number": "invoice_number",
    "supplier": "supplier_name",
    "currency": "currency",
    "net": "net_amount",
    "vat_rate": "vat_rate_percent",
    "vat": "vat_amount",
    "gross": "gross_amount",
}
ERROR_FIELD_MAP = {
    "duplicate_number": ("invoice_number",),
    "future_invoice_date": ("date",),
    "wrong_vat_amount": ("vat_amount",),
    "wrong_gross_amount": ("gross_amount",),
    "missing_invoice_number": ("invoice_number",),
    "missing_supplier": ("supplier_name",),
    "inconsistent_currency": ("currency",),
    "line_items_do_not_sum": ("net_amount", "vat_amount", "gross_amount"),
    "multiple_vat_rates": ("vat_rate_percent",),
    "missing_vat_rate": ("vat_rate_percent",),
}


class ModelCallBudgetExceeded(RuntimeError):
    """Raised before an inference request would exceed the configured budget."""


def _limited_model_invoker(invoke, state, limit):
    def _invoke(*args, **kwargs):
        if state["count"] >= limit:
            raise ModelCallBudgetExceeded(
                f"model call budget reached ({limit}); next inference request was not sent"
            )
        state["count"] += 1
        return invoke(*args, **kwargs)
    return _invoke


def _source_commit():
    existing = os.getenv("OLA_RUNTIME_COMMIT", "").strip()
    if len(existing) == 40 and all(char in "0123456789abcdef" for char in existing):
        return existing
    try:
        value = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        if len(value) == 40 and all(char in "0123456789abcdef" for char in value):
            return value
    except (OSError, subprocess.SubprocessError):
        pass
    return "a" * 40  # explicit test-only fallback; never a production source attestation


def _configure_document_store(mode: str, work_dir: Path):
    os.environ["OLA_DOCUMENT_STORE_PATH"] = str(work_dir / "documents")
    if mode == "mock":
        key = secrets.token_bytes(32)
        encoded = base64.urlsafe_b64encode(key).rstrip(b"=").decode("ascii")
        os.environ["OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON"] = json.dumps(
            {"invoice-spike-ephemeral": encoded}, separators=(",", ":")
        )
        os.environ["OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID"] = "invoice-spike-ephemeral"
    else:
        required = (
            "OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON",
            "OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID",
        )
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise RuntimeError(
                "real mode needs document encryption configuration: " + ", ".join(missing)
            )


def _validate_real_provider(model_name=None):
    provider = os.getenv("OLA_LLM_PROVIDER", "openai").strip().lower()
    selected_model = model_name or os.getenv("OLA_LLM_MODEL") or os.getenv("OLLAMA_MODEL")
    if os.getenv("OLA_LLM_MODE", "").strip().lower() != "required":
        raise RuntimeError("real mode requires OLA_LLM_MODE=required")
    if provider == "openai":
        missing = []
        if not os.getenv("OPENAI_API_KEY"):
            missing.append("OPENAI_API_KEY")
        if not selected_model:
            missing.append("OLA_LLM_MODEL")
        if missing:
            raise RuntimeError("real OpenAI mode is not configured: " + ", ".join(missing))
    elif provider == "ollama":
        if not selected_model:
            raise RuntimeError("real Ollama mode needs --model, OLA_LLM_MODEL or OLLAMA_MODEL")
    else:
        raise RuntimeError("unsupported OLA_LLM_PROVIDER for invoice spike")


def _ollama_model_metadata(model_name):
    from app.agent_runtime import _validate_ollama_base_url
    import httpx

    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    base_url = _validate_ollama_base_url(base_url)
    parsed = urlsplit(base_url)
    host = (parsed.hostname or "").rstrip(".").lower()
    try:
        local_host = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local_host = host == "localhost"
    lowered_model = str(model_name or "").lower()
    if "cloud" in lowered_model:
        endpoint_scope = "remote_cloud_model"
    elif local_host:
        endpoint_scope = "local_endpoint"
    else:
        endpoint_scope = "remote_endpoint"

    metadata = {
        "provider": "ollama",
        "name": model_name,
        "endpoint_scope": endpoint_scope,
        "source_text_leaves_machine": endpoint_scope != "local_endpoint",
        "parameter_size": None,
        "parameter_count": None,
        "model_size_bytes": None,
        "quantization_level": None,
        "context_length": None,
        "metadata_status": "UNAVAILABLE",
        "metadata_error_code": None,
    }
    try:
        show_response = httpx.post(
            base_url + "/api/show",
            json={"model": model_name},
            headers={"Content-Type": "application/json"},
            timeout=20.0,
            follow_redirects=False,
            trust_env=False,
        )
        show_response.raise_for_status()
        show = show_response.json()
        details = show.get("details") if isinstance(show, dict) else {}
        model_info = show.get("model_info") if isinstance(show, dict) else {}
        if isinstance(details, dict):
            metadata["parameter_size"] = details.get("parameter_size")
            metadata["quantization_level"] = details.get("quantization_level")
        if isinstance(model_info, dict):
            metadata["parameter_count"] = model_info.get("general.parameter_count")
            context_values = [
                value for key, value in model_info.items()
                if str(key).endswith(".context_length") and isinstance(value, int)
            ]
            if context_values:
                metadata["context_length"] = max(context_values)

        tags_response = httpx.get(
            base_url + "/api/tags",
            timeout=20.0,
            follow_redirects=False,
            trust_env=False,
        )
        tags_response.raise_for_status()
        tags = tags_response.json()
        models = tags.get("models", []) if isinstance(tags, dict) else []
        for item in models:
            if not isinstance(item, dict):
                continue
            if item.get("name") == model_name or item.get("model") == model_name:
                size = item.get("size")
                if isinstance(size, int) and not isinstance(size, bool):
                    metadata["model_size_bytes"] = size
                break
        if any(metadata.get(key) is not None for key in (
            "parameter_size", "parameter_count", "model_size_bytes"
        )):
            metadata["metadata_status"] = "AVAILABLE"
        else:
            metadata["metadata_error_code"] = "MODEL_METADATA_FIELDS_MISSING"
    except Exception as exc:
        metadata["metadata_error_code"] = type(exc).__name__
    return metadata


def _records_for_tenant(tenant_id):
    from app.database import SessionLocal
    from app.models import EvidenceRecord
    with SessionLocal() as db:
        rows = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).order_by(EvidenceRecord.seq.asc()).all()
    return [{
        "id": row.id,
        "tenant_id": row.tenant_id,
        "seq": row.seq,
        "prev_hash": row.prev_hash,
        "record_hash": row.record_hash,
        "record_type": row.record_type,
        "payload_json": row.payload_json,
    } for row in rows]


def _same_value(actual, expected):
    return actual == expected


def run_spike(
    *,
    mode: str = "mock",
    fixtures_root: Path | None = None,
    work_dir: Path | None = None,
    output_dir: Path | None = None,
    write_example_report: bool = True,
    case_id: str | None = None,
    model_name: str | None = None,
    max_model_calls: int | None = None,
):
    if mode not in {"mock", "real"}:
        raise ValueError("mode must be mock or real")
    if model_name is not None and mode != "real":
        raise ValueError("--model can only be used with --mode real")
    if mode == "real":
        _validate_real_provider(model_name)

    fixtures_root = Path(fixtures_root or ROOT / "tests" / "fixtures" / "invoices")
    cases = generate_invoice_fixtures(fixtures_root)
    if case_id is not None:
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("case_id must be a non-empty invoice fixture ID")
        selected_cases = [case for case in cases if case.get("case_id") == case_id]
        if len(selected_cases) != 1:
            raise ValueError("case_id must match exactly one generated invoice fixture")
        cases = selected_cases
    if max_model_calls is not None:
        if isinstance(max_model_calls, bool) or not isinstance(max_model_calls, int) or max_model_calls < 1:
            raise ValueError("max_model_calls must be a positive integer")
    effective_model_call_limit = max_model_calls if max_model_calls is not None else len(cases)

    owns_temp = work_dir is None
    temp_context = tempfile.TemporaryDirectory(prefix="ola_invoice_spike_") if owns_temp else None
    if owns_temp:
        work_dir = Path(temp_context.name)
    else:
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)

    original_env = dict(os.environ)
    original_invoke = None
    try:
        if mode == "real" and model_name:
            os.environ["OLA_LLM_MODEL"] = model_name
        # A standalone CLI run gets its own SQLite database. In pytest, the
        # conftest has already bound the modules to its isolated test database.
        if "app.database" not in sys.modules:
            os.environ.pop("OLA_DATABASE_URL", None)
            os.environ.pop("DATABASE_URL", None)
            os.environ["OLA_EG_DB_PATH"] = str(work_dir / "spike.sqlite3")
        _configure_document_store(mode, work_dir)
        os.environ["OLA_REQUIRE_BUILD_INFO"] = "0"
        os.environ["OLA_RUNTIME_COMMIT"] = _source_commit()
        if mode == "mock":
            os.environ["OLA_INVOICE_SPIKE_MOCK"] = "1"
        else:
            os.environ.pop("OLA_INVOICE_SPIKE_MOCK", None)

        # The spike deliberately refuses production/PostgreSQL targets. It creates
        # only a synthetic tenant and local Evidence records; no checkout/payment runs.
        from fastapi.testclient import TestClient
        from app.api_key_hashing import api_key_fingerprint
        from app.database import Base, SessionLocal, engine
        from app.igor import IgorVerifier
        from app.main import app
        from app.invoice_contract import MODEL_PROFILE_SHA256
        from app.models import ApiKey, EvidenceRecord, Tenant
        from app.runtime_provenance import runtime_source_commit

        # A temporary API identity exercises the same authenticated /documents
        # upload route used by a requester. The pepper and key exist only for
        # this isolated synthetic SQLite run and are restored in finally.
        os.environ["OLA_API_KEY_PEPPER"] = secrets.token_urlsafe(32)
        raw_api_key = "invoice-spike-" + secrets.token_urlsafe(32)
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            if db.bind.dialect.name != "sqlite":
                raise RuntimeError(
                    "invoice spike is restricted to an isolated SQLite test database"
                )
            tenant_id = str(uuid.uuid4())
            requester_id = str(uuid.uuid4())
            db.add(Tenant(id=tenant_id, name="synthetic-invoice-spike-" + tenant_id))
            db.add(ApiKey(
                id=requester_id,
                tenant_id=tenant_id,
                key_hash=api_key_fingerprint(raw_api_key),
                role="tenant",
            ))
            db.commit()
        document_upload_client = TestClient(app)

        prepared = []
        output_by_document_hash = {}
        for case in cases:
            case_id = case["case_id"]
            pdf_path = fixtures_root / "pdf" / f"{case_id}.pdf"
            expected_path = fixtures_root / "expected" / f"{case_id}.json"
            source_pdf = pdf_path.read_bytes()
            expected = json.loads(expected_path.read_text(encoding="utf-8"))
            upload_response = document_upload_client.post(
                "/documents",
                headers={
                    "X-API-Key": raw_api_key,
                    "Content-Type": "application/pdf",
                },
                content=source_pdf,
            )
            if upload_response.status_code != 201:
                raise RuntimeError(
                    "synthetic PDF was rejected by the authenticated /documents upload route: "
                    + str(upload_response.status_code)
                )
            upload_payload = upload_response.json()
            manifest = upload_payload["document"]
            task = upload_payload["checkout_task"]
            task_hash = hashlib.sha256(task.encode("utf-8")).hexdigest()
            context = {
                "order_id": str(uuid.uuid4()),
                "execution_job_id": str(uuid.uuid4()),
                "request_hash": task_hash,
                "task_hash": task_hash,
                "requester_id": requester_id,
            }
            output_by_document_hash[manifest["sha256"]] = expected["model_output"]
            prepared.append((case_id, expected, manifest, task, context))

        from app import business_runtime

        original_invoke = business_runtime._invoke_llm
        model_call_state = {"count": 0}
        provider_name = (
            os.getenv("OLA_LLM_PROVIDER", "openai").strip().lower()
            if mode == "real" else "fixture"
        )
        configured_model = (
            os.getenv("OLA_LLM_MODEL") or os.getenv("OLLAMA_MODEL")
            if mode == "real" else "synthetic-fixture-v1"
        )
        model_metadata = {
            "provider": provider_name,
            "name": configured_model,
            "endpoint_scope": "external_provider" if provider_name == "openai" else None,
            "source_text_leaves_machine": mode == "real" and provider_name == "openai",
            "parameter_size": None,
            "parameter_count": None,
            "model_size_bytes": None,
            "quantization_level": None,
            "context_length": None,
            "metadata_status": "NOT_APPLICABLE",
            "metadata_error_code": None,
        }
        if mode == "real" and provider_name == "ollama":
            model_metadata = _ollama_model_metadata(configured_model)
        if mode == "real":
            business_runtime._invoke_llm = _limited_model_invoker(
                original_invoke, model_call_state, effective_model_call_limit
            )
        if mode == "mock":
            def _fixture_model(agent, prompt, model_context):
                source_hash = model_context.get("source_document_sha256")
                fixture = output_by_document_hash.get(source_hash)
                if fixture is None:
                    raise RuntimeError("synthetic model fixture is missing for source PDF")
                output = json.dumps(
                    fixture, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                )
                return {
                    "provider": "fixture",
                    "model": "synthetic-fixture-v1",
                    "invocation_type": "test_mock",
                    "response_id": "fixture:" + source_hash,
                    "response_id_kind": "fixture_fingerprint",
                    "prompt_digest": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                    "output": output,
                }
            business_runtime._invoke_llm = _fixture_model

        results = []
        field_mismatches = Counter()
        detected_errors_by_field = Counter()
        field_error_cases = {}
        intentional_detected = 0
        false_alarms = 0
        missed_errors = 0
        sample_report = None
        igor_verified = 0
        igor_blocked = 0

        model_call_limit_reached = False
        for case_id, expected, manifest, task, context in prepared:
            runtime_result = None
            business = None
            igor_status = "NOT_RUN"
            observed_status = "BLOCKED"
            actual_fields = {}
            source_reference_count = 0
            source_reference_error_count = 0
            source_citation_status = "NOT_AVAILABLE"
            report_built = False
            case_start = perf_counter()
            case_calls_before = model_call_state["count"]
            case_json_retry_count = 0
            budget_error = False
            try:
                from app.business_runtime import run_invoice_verify
                runtime_result = run_invoice_verify(
                    tenant_id, requester_id, task, context
                )
                case_json_retry_count = runtime_result.get("json_retry_count", 0)
                business = runtime_result["business_result"]
                observed_status = business["verification_status"]
                source_refs = business.get("source_refs", [])
                source_reference_count = len(source_refs) if isinstance(source_refs, list) else 0
                source_error_prefixes = (
                    "source_refs is malformed",
                    "malformed source reference",
                    "invalid source reference",
                    "source quote not found",
                    "source-backed value is missing",
                    "source quote does not support",
                    "no verified source citation:",
                )
                source_reference_error_count = sum(
                    1
                    for item in business.get("unresolved_items", [])
                    if isinstance(item, str) and item.startswith(source_error_prefixes)
                )
                required_source_fields = {
                    "invoice_number", "supplier_name", "currency", "net_amount",
                    "vat_rate_percent", "vat_amount", "gross_amount",
                }
                cited_source_fields = {
                    item.get("field")
                    for item in source_refs
                    if isinstance(item, dict) and isinstance(item.get("field"), str)
                } if isinstance(source_refs, list) else set()
                source_citation_status = (
                    "VERIFIED"
                    if required_source_fields.issubset(cited_source_fields)
                    and source_reference_error_count == 0
                    else "INCOMPLETE"
                )
                actual_fields = {
                    "invoice_number": business["invoice"]["invoice_number"],
                    "supplier_name": business["invoice"]["supplier_name"],
                    "currency": business["invoice"]["currency"],
                    "net_amount": business["invoice"]["net_amount"],
                    "vat_rate_percent": business["invoice"]["vat_rate_percent"],
                    "vat_amount": business["invoice"]["vat_amount"],
                    "gross_amount": business["invoice"]["gross_amount"],
                }

                document_ref = json.loads(task)["document"]
                expected_context = {
                    "tenant_id": tenant_id,
                    "order_id": context["order_id"],
                    "execution_job_id": context["execution_job_id"],
                    "request_hash": context["request_hash"],
                    "task_hash": context["task_hash"],
                    "requester_id": requester_id,
                    "service_id": "invoice.verify",
                    "service_version": "1.0.0",
                    "document_id": document_ref["document_id"],
                    "document_sha256": document_ref["sha256"],
                    "document_storage_version": manifest["storage_version"],
                    "model_profile_sha256": MODEL_PROFILE_SHA256,
                }
                execution = runtime_result["execution"][0]
                verification = IgorVerifier().verify_records(
                    _records_for_tenant(tenant_id),
                    runtime_source_commit(),
                    task,
                    runtime_result["final_result"],
                    expected_provider=execution["provider"],
                    expected_model=execution["model"],
                    expected_run_id=runtime_result["run_id"],
                    expected_context=expected_context,
                )
                igor_status = verification.status
                if igor_status == "VERIFIED":
                    igor_verified += 1
                    from app.decision_report import build_decision_report
                    report = build_decision_report(
                        task_id="spike-" + case_id,
                        run_id=runtime_result["run_id"],
                        task=task,
                        nina={
                            "status": "VERIFIED",
                            "provider": execution["provider"],
                            "model": execution["model"],
                            "invocation_type": execution["invocation_type"],
                        },
                        igor={
                            "status": verification.status,
                            "reason": verification.reason,
                            "checks": verification.checks,
                        },
                        replay={"status": "UNKNOWN"},
                        human_gate={"status": "REVIEW_REQUIRED"},
                        evidence_ids=runtime_result["evidence_ids"],
                        human_approved=False,
                        human_actor="",
                        human_reason="Synthetic spike does not approve or release reports.",
                        business_result=runtime_result["final_result"],
                        business_result_sha256=runtime_result["business_result_sha256"],
                    )
                    report_built = (
                        report["business_result"] is runtime_result["final_result"]
                        and report["business_result_sha256"]
                        == runtime_result["business_result_sha256"]
                    )
                    if case_id == "invoice-003":
                        sample_report = report
                else:
                    igor_blocked += 1
            except ModelCallBudgetExceeded:
                budget_error = True
                model_call_limit_reached = True
                igor_status = "MODEL_CALL_BUDGET_EXCEEDED"
            except Exception as exc:
                case_json_retry_count = getattr(exc, "json_retry_count", 0)
                igor_status = "ERROR:" + type(exc).__name__

            case_elapsed = round(perf_counter() - case_start, 6)
            case_model_calls = model_call_state["count"] - case_calls_before
            expected_fields = expected["expected_fields"]
            mismatch = []
            if not budget_error:
                for field, expected_key in FIELD_MAP.items():
                    target = expected_fields.get(expected_key)
                    actual = actual_fields.get(expected_key)
                    if not _same_value(actual, target):
                        mismatch.append(field)
                        field_mismatches[field] += 1
            field_error_cases[case_id] = mismatch

            expected_status = expected["expected_status"]
            correctly_classified = observed_status == expected_status
            fully_correct = (
                runtime_result is not None
                and igor_status == "VERIFIED"
                and correctly_classified
                and not mismatch
                and report_built
            )
            # A hard-cap stop means no model result exists for this invoice.
            # Exclude it from extraction-quality counters instead of calling it
            # a false alarm or a missed anomaly.
            if not budget_error:
                if expected["intentional_error"]:
                    if observed_status in {"DISCREPANCY", "UNRESOLVED"} and igor_status == "VERIFIED":
                        intentional_detected += 1
                        for field in ERROR_FIELD_MAP.get(expected.get("error_kind"), ()):
                            detected_errors_by_field[field] += 1
                    if observed_status == "CONSISTENT":
                        missed_errors += 1
                elif expected_status == "CONSISTENT" and observed_status != "CONSISTENT":
                    false_alarms += 1

            results.append({
                "case_id": case_id,
                "expected_status": expected_status,
                "observed_status": observed_status,
                "igor_status": igor_status,
                "source_citation_status": source_citation_status,
                "source_reference_count": source_reference_count,
                "source_reference_error_count": source_reference_error_count,
                "field_mismatches": mismatch,
                "report_contains_igor_result": report_built,
                "fully_correct": fully_correct,
                "intentional_error": bool(expected["intentional_error"]),
                "error_kind": expected.get("error_kind"),
                "elapsed_seconds": case_elapsed,
                "model_calls": case_model_calls,
                "json_retry_count": case_json_retry_count,
                "runtime_completed": runtime_result is not None,
                "budget_blocked": budget_error,
            })
            if budget_error:
                break

        if original_invoke is not None:
            business_runtime._invoke_llm = original_invoke

        total = len(prepared)
        attempted = len(results)
        processed = sum(1 for item in results if item["runtime_completed"])
        correct = sum(1 for item in results if item["fully_correct"])
        erroneous = processed - correct
        systematic = [
            {"field": field, "count": count}
            for field, count in sorted(field_mismatches.items())
            if count >= 3
        ]
        invoice_elapsed_values = [item["elapsed_seconds"] for item in results]
        summary = {
            "schema": "ola.invoice-spike-report.v1",
            "status": "BLOCKED_MODEL_CALL_LIMIT" if model_call_limit_reached else "COMPLETED",
            "mode": mode,
            "run_mode": "FIXTURE_MOCK" if mode == "mock" else "REAL_PROVIDER",
            "provider": provider_name,
            "model": model_metadata,
            "model_call_limit": effective_model_call_limit if mode == "real" else None,
            "model_call_count": model_call_state["count"],
            "source_text_leaves_machine": model_metadata.get("source_text_leaves_machine"),
            "json_retry_count": sum(item["json_retry_count"] for item in results),
            "invoice_timing_scope": (
                "business_runtime + IGOR + decision_report construction; excludes PDF upload and model metadata lookup"
            ),
            "invoice_timing_seconds": [
                {"case_id": item["case_id"], "seconds": item["elapsed_seconds"]}
                for item in results
            ],
            "average_invoice_seconds": (
                round(sum(invoice_elapsed_values) / len(invoice_elapsed_values), 6)
                if invoice_elapsed_values else None
            ),
            "max_invoice_seconds": (
                round(max(invoice_elapsed_values), 6)
                if invoice_elapsed_values else None
            ),
            "attempted_invoices": attempted,
            "processed_invoices": processed,
            "invoices_not_processed": total - processed,
            "model_evidence": (
                "FIXTURE_MOCK_NOT_MODEL_QUALITY_EVIDENCE"
                if mode == "mock" else "REAL_PROVIDER_INVOCATION"
            ),
            "execution_scope": (
                "encrypted PDF intake -> business_runtime -> independent IGOR -> decision_report payload"
            ),
            "not_executed": [
                "Stripe checkout and payment",
                "paid-order worker and Human Gate",
                "signed customer report review/release/delivery",
                "PostgreSQL-specific execution path",
            ],
            "total_invoices": total,
            "selected_case_ids": [case["case_id"] for case in cases],
            "fully_correct_invoices": correct,
            "invoices_with_errors": erroneous,
            "expected_intentional_errors": sum(1 for case in cases if case["expected"]["intentional_error"]),
            "intentional_errors_detected": intentional_detected,
            "false_alarms": false_alarms,
            "missed_intentional_errors": missed_errors,
            "igor_verified": igor_verified,
            "igor_blocked_or_failed": igor_blocked,
            "field_mismatches": dict(sorted(field_mismatches.items())),
            "detected_errors_by_field": dict(sorted(detected_errors_by_field.items())),
            "systematic_field_patterns_at_3_or_more": systematic,
            "case_results": results,
            "raw_invoice_content_included": False,
            "raw_invoice_content_written_to_evidence": False,
            "source_commit": runtime_source_commit(),
        }

        output_dir = Path(output_dir or ROOT / "reports" / "invoice-spike")
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / f"invoice-spike-{mode}.json"
        report_path.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if sample_report is not None and write_example_report:
            example_dir = ROOT / "docs" / "invoice-pilot" / "examples"
            example_dir.mkdir(parents=True, exist_ok=True)
            (example_dir / "synthetic-customer-report.json").write_text(
                json.dumps(sample_report, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
                encoding="utf-8",
            )
        return summary
    finally:
        if original_invoke is not None:
            from app import business_runtime
            business_runtime._invoke_llm = original_invoke
        os.environ.clear()
        os.environ.update(original_env)
        if temp_context is not None:
            temp_context.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "real"), default="mock")
    parser.add_argument(
        "--model",
        default=None,
        help="override OLA_LLM_MODEL for this run; intended for comparing local Ollama models",
    )
    parser.add_argument(
        "--max-model-calls",
        type=int,
        default=None,
        help="hard cap on inference requests; defaults to the number of selected invoices",
    )
    parser.add_argument(
        "--case-id",
        default=None,
        help="run exactly one generated invoice fixture instead of the full 24-case set",
    )
    parser.add_argument(
        "--fixtures-dir",
        type=Path,
        default=ROOT / "tests" / "fixtures" / "invoices",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="keep encrypted working files here; defaults to a temporary directory",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "reports" / "invoice-spike",
    )
    args = parser.parse_args()
    try:
        result = run_spike(
            mode=args.mode,
            fixtures_root=args.fixtures_dir,
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            case_id=args.case_id,
            model_name=args.model,
            max_model_calls=args.max_model_calls,
        )
    except Exception as exc:
        print(json.dumps({
            "mode": args.mode,
            "status": "BLOCKED",
            "reason_code": type(exc).__name__,
            "detail": str(exc),
        }, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    if result.get("status") != "COMPLETED":
        return 2
    return 0 if (
        result["fully_correct_invoices"] == result["total_invoices"]
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
