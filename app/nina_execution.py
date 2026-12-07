"""Shared NINA execution service for public and paid-order entry points."""
import hashlib
import json
import uuid

from sqlalchemy import select

from .database import SessionLocal, append_evidence_atomic
from .hashchain import canonical_json
from .invoice_contract import parse_invoice_intent
from .models import EvidenceRecord
from .nina import NinaOrchestrator, NinaTask
from .runtime_provenance import runtime_source_commit
from .igor import IgorVerifier
from .replay import build_replay, verify_replay
from .human_gate import ReviewDecision
from .nina_igor import NinaIgorChain
from .decision_report import build_decision_report


def append_record(
    tenant_id, record_type, payload, *, deduplicate=False, record_id=None,
):
    return append_evidence_atomic(
        tenant_id, record_type, payload,
        deduplicate=deduplicate, record_id=record_id,
    )


def run_nina_task(tenant_id, requester_id, task_text, requested_tools, *, execution_context=None):
    if not isinstance(task_text, str) or not task_text.strip():
        raise ValueError("task is required")
    if not isinstance(requested_tools, list):
        raise ValueError("requested_tools must be a list")
    execution_context = dict(execution_context or {})
    nina_task = NinaTask.create(tenant_id, task_text, requested_tools)
    nina = NinaOrchestrator()
    plan = nina.plan(nina_task)
    if plan.status != "ALLOW":
        return {
            "task_id": nina_task.task_id,
            "nina": {"status": plan.status, "reason": plan.reason},
            "igor": {"status": "UNKNOWN", "reason": "execution did not start"},
            "provenance": {"status": "NOT_CREATED"},
            "replay": [],
            "replay_verification": {"status": "UNKNOWN", "reason": "execution did not start"},
            "human_gate": {"status": "BLOCK", "reason": "NINA blocked execution"},
            "status": "BLOCK",
        }

    invoice_service = requested_tools == ["invoice.verify"]
    invoice_intent = parse_invoice_intent(task_text) if invoice_service else None
    runtime = nina.execute(
        nina_task,
        requester_id=requester_id if invoice_service else None,
        execution_context=execution_context if invoice_service else None,
    )
    if invoice_service and (
        runtime.get("status") != "VERIFIED"
        or not isinstance(runtime.get("runtime"), dict)
    ):
        return {
            "task_id": nina_task.task_id,
            "nina": {"status": runtime.get("status", "BLOCK"), "reason": runtime.get("reason", "service runtime blocked")},
            "igor": {"status": "UNKNOWN", "reason": "business execution did not start"},
            "provenance": {"status": "NOT_CREATED"},
            "replay": [],
            "replay_verification": {"status": "UNKNOWN", "reason": "business execution did not start"},
            "human_gate": {"status": "BLOCK", "reason": "NINA blocked the paid invoice service"},
            "status": "BLOCK",
        }
    run_id = runtime["runtime"]["run_id"]
    execution = runtime["runtime"].get("execution", [])
    runtime_commit = runtime_source_commit()
    provider = execution[0].get("provider") if execution else None
    model = execution[0].get("model") if execution else None
    invocation_type = execution[0].get("invocation_type") if execution else None
    response_ids = [item.get("response_id") for item in execution if item.get("response_id")]
    business_result_sha256 = None
    service_context = {}
    if invoice_service:
        business_result = runtime["runtime"].get("business_result")
        supplied_digest = runtime["runtime"].get("business_result_sha256")
        if not isinstance(business_result, dict):
            raise RuntimeError("invoice runtime did not return a structured business_result")
        computed_digest = hashlib.sha256(
            canonical_json(business_result).encode("utf-8")
        ).hexdigest()
        if supplied_digest != computed_digest:
            raise RuntimeError("invoice business_result digest does not match the returned result")
        business_result_sha256 = computed_digest
        service_context = {
            "service_id": invoice_intent["service_id"],
            "service_version": invoice_intent["service_version"],
            "document_id": invoice_intent["document"]["document_id"],
            "document_sha256": invoice_intent["document"]["sha256"],
            "document_storage_version": runtime["runtime"]["business_result"]["document"]["storage_version"],
            "model_profile_sha256": invoice_intent["model_profile"]["sha256"],
        }
    append_record(
        tenant_id,
        "provenance.runtime",
        {
            "run_id": run_id,
            "commit": runtime_commit or "UNKNOWN",
            "task": task_text,
            "result": None if invoice_service else runtime["runtime"].get("final_result"),
            "business_result_sha256": business_result_sha256,
            "provider": provider,
            "model": model,
            "invocation_type": invocation_type,
            "llm_invocations": len(execution),
            "response_ids": response_ids,
            "requester_id": requester_id,
            **execution_context,
            **service_context,
        },
    )

    with SessionLocal() as db:
        rows = db.scalars(
            select(EvidenceRecord)
            .where(EvidenceRecord.tenant_id == tenant_id)
            .order_by(EvidenceRecord.seq.asc())
        ).all()

    record_dicts = [
        {
            "id": row.id,
            "tenant_id": row.tenant_id,
            "seq": row.seq,
            "prev_hash": row.prev_hash,
            "record_hash": row.record_hash,
            "record_type": row.record_type,
            "payload_json": row.payload_json,
        }
        for row in rows
    ]
    run_record_dicts = []
    for record in record_dicts:
        try:
            payload = json.loads(record["payload_json"])
        except json.JSONDecodeError:
            continue
        if payload.get("run_id") == run_id:
            run_record_dicts.append(record)

    expected_provider = provider if invocation_type == "real_llm" else None
    expected_model = model if invocation_type == "real_llm" else None
    invoice_business_result = (
        runtime["runtime"].get("final_result") if invoice_service else None
    )
    expected_result = (
        invoice_business_result
        if invoice_service else execution[0].get("tool_output", "") if execution else ""
    )
    expected_context = None
    if invoice_service:
        expected_context = {
            "tenant_id": tenant_id,
            "order_id": execution_context.get("order_id"),
            "execution_job_id": execution_context.get("execution_job_id"),
            "request_hash": execution_context.get("request_hash"),
            "task_hash": hashlib.sha256(task_text.encode("utf-8")).hexdigest(),
            "requester_id": requester_id,
            **service_context,
        }
    igor = IgorVerifier().verify_records(
        record_dicts,
        runtime_commit,
        task_text,
        expected_result,
        expected_provider=expected_provider,
        expected_model=expected_model,
        expected_run_id=run_id,
        expected_context=expected_context,
    )
    replay = build_replay(record_dicts)
    replay_verification = verify_replay(
        record_dicts,
        expected_run_id=run_id,
        expected_tenant_id=tenant_id,
        expected_record_count=len(record_dicts),
        expected_tip_hash=record_dicts[-1]["record_hash"] if record_dicts else None,
    )

    review = ReviewDecision(
        False,
        "pending-human-approval",
        "human approval required before promotion",
    )
    terminal = NinaIgorChain.finalize(runtime.get("status", "UNKNOWN"), igor.status, review)
    nina_summary = {
        "status": runtime.get("status", "UNKNOWN"),
        "decision": plan.reason,
        "provider": provider,
        "model": model,
        "invocation_type": invocation_type,
        "llm_invocations": len(execution),
    }
    igor_summary = {"status": igor.status, "reason": igor.reason, "checks": igor.checks}
    provenance = {
        "status": "VERIFIED" if (
            runtime.get("status") == "VERIFIED"
            and runtime_commit
            and provider
            and model
            and invocation_type
            and (not invoice_service or invocation_type == "real_llm")
            and (
                invocation_type != "real_llm"
                or len(response_ids) == len(execution)
            )
        ) else "BLOCK",
        "commit": runtime_commit or "UNKNOWN",
        "provider": provider,
        "model": model,
        "invocation_type": invocation_type,
        "llm_invocations": len(execution),
        "response_ids": response_ids,
    }
    report_business_result = None
    report_business_result_sha256 = None
    if invoice_service and igor.status == "VERIFIED":
        # The exact same object reference was supplied to IGOR as expected_result.
        if runtime["runtime"].get("business_result") is not invoice_business_result:
            raise RuntimeError("invoice report result is not the exact object checked by IGOR")
        report_digest = hashlib.sha256(
            canonical_json(invoice_business_result).encode("utf-8")
        ).hexdigest()
        if report_digest != business_result_sha256:
            raise RuntimeError("invoice report result digest changed after IGOR verification")
        report_business_result = invoice_business_result
        report_business_result_sha256 = report_digest

    # Reserve the candidate row UUID before sealing the report. The UUID is
    # not part of the V4 record-hash material; the candidate payload then binds
    # the completed report digest. This avoids a digest cycle without changing
    # the evidence schema, authenticated payload format, or Human Gate.
    candidate_record_id = str(uuid.uuid4()) if invoice_service else None
    report_evidence_ids = [record["id"] for record in run_record_dicts]
    if candidate_record_id is not None:
        report_evidence_ids.append(candidate_record_id)

    report = build_decision_report(
        task_id=nina_task.task_id,
        run_id=run_id,
        task=task_text,
        nina=nina_summary,
        igor=igor_summary,
        replay={"status": replay_verification["status"], "events": replay, "verification": replay_verification},
        human_gate=terminal,
        evidence_ids=report_evidence_ids,
        human_approved=review.approved,
        human_actor=review.actor,
        human_reason=review.reason,
        business_result=report_business_result,
        business_result_sha256=report_business_result_sha256,
    )

    replay_integrity_status = (
        "VERIFIED"
        if replay_verification["status"] == "VERIFIED"
        else replay_verification["status"]
    )
    status_fields = {
        "RUNTIME": nina_summary["status"],
        "EVIDENCE": provenance["status"],
        "REPLAY_INTEGRITY": replay_integrity_status,
        "POLICY": report["policy"]["status"],
        "HUMAN_GATE": "REVIEW",
    }
    execution_allowed_status = NinaIgorChain.derive_status(status_fields)
    status_fields["EXECUTION_ALLOWED"] = execution_allowed_status
    derived_status = execution_allowed_status
    candidate_record = append_record(
        tenant_id,
        "decision.candidate",
        {
            "run_id": run_id,
            "requester_id": requester_id,
            "status_fields": status_fields,
            "candidate_status": derived_status,
            "decision_report_sha256": report["report_sha256"],
            "source_commit": runtime_commit or "UNKNOWN",
            **execution_context,
        },
        record_id=candidate_record_id,
    )
    if candidate_record_id is not None and candidate_record["id"] != candidate_record_id:
        raise RuntimeError("decision candidate evidence id differs from the preallocated report reference")
    tip_hash = candidate_record["record_hash"]

    return {
        "task_id": nina_task.task_id,
        "run_id": run_id,
        "tip_hash": tip_hash,
        "nina": nina_summary,
        "igor": igor_summary,
        "provenance": provenance,
        "replay": replay,
        "replay_verification": replay_verification,
        "human_gate": terminal,
        "policy": report["policy"],
        "status_fields": status_fields,
        "decision_report": report,
        "business_result_sha256": business_result_sha256,
        "service_id": invoice_intent["service_id"] if invoice_service else None,
        "service_version": invoice_intent["service_version"] if invoice_service else None,
        "status": derived_status,
    }
