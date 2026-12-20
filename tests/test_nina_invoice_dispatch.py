import json
import uuid

from app.hashchain import canonical_json
from app.invoice_contract import build_invoice_intent
from app.nina import NinaOrchestrator, NinaTask


def test_nina_dispatches_invoice_verify_to_existing_business_runtime(monkeypatch):
    from app import business_runtime

    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    task = build_invoice_intent(str(uuid.uuid4()), "e" * 64)
    task_hash = __import__("hashlib").sha256(task.encode("utf-8")).hexdigest()
    context = {
        "order_id": str(uuid.uuid4()),
        "execution_job_id": str(uuid.uuid4()),
        "request_hash": task_hash,
        "requester_id": requester_id,
        "task_hash": task_hash,
    }
    sentinel = {
        "run_id": str(uuid.uuid4()),
        "status": "BLOCK",
        "execution": [],
        "final_result": None,
    }
    calls = []

    def fake_invoice_verify(received_tenant, received_requester, received_task, received_context):
        calls.append((received_tenant, received_requester, received_task, received_context))
        return sentinel

    monkeypatch.setattr(business_runtime, "run_invoice_verify", fake_invoice_verify)
    nina = NinaOrchestrator()
    nina_task = NinaTask.create(tenant_id, task, ["invoice.verify"])
    result = nina.execute(
        nina_task,
        requester_id=requester_id,
        execution_context=context,
    )

    assert result["status"] == "BLOCK"
    assert result["runtime"] is sentinel
    assert calls == [(tenant_id, requester_id, task, context)]


def test_nina_blocks_mixed_invoice_tools_before_business_runtime(monkeypatch):
    from app import business_runtime

    calls = []
    monkeypatch.setattr(
        business_runtime,
        "run_invoice_verify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    task = build_invoice_intent(str(uuid.uuid4()), "f" * 64)
    nina_task = NinaTask.create(tenant_id, task, ["invoice.verify", "safe_expression"])
    result = NinaOrchestrator().execute(
        nina_task,
        requester_id=requester_id,
        execution_context={
            "order_id": str(uuid.uuid4()),
            "execution_job_id": str(uuid.uuid4()),
            "request_hash": "0" * 64,
            "requester_id": requester_id,
            "task_hash": "0" * 64,
        },
    )

    assert result["status"] == "BLOCK"
    assert calls == []


def test_nina_blocks_noncanonical_invoice_intent_before_business_runtime(monkeypatch):
    from app import business_runtime

    calls = []
    monkeypatch.setattr(
        business_runtime,
        "run_invoice_verify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    task = build_invoice_intent(str(uuid.uuid4()), "9" * 64)
    noncanonical_task = json.dumps(json.loads(task), indent=2)
    nina_task = NinaTask.create(tenant_id, noncanonical_task, ["invoice.verify"])
    result = NinaOrchestrator().execute(
        nina_task,
        requester_id=requester_id,
        execution_context={
            "order_id": str(uuid.uuid4()),
            "execution_job_id": str(uuid.uuid4()),
            "request_hash": "0" * 64,
            "requester_id": requester_id,
            "task_hash": "0" * 64,
        },
    )

    assert result["status"] == "BLOCK"
    assert calls == []


def test_public_nina_run_cannot_invoke_paid_invoice_service_without_checkout_context(monkeypatch):
    import pytest
    from app import business_runtime, main

    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    task = build_invoice_intent(str(uuid.uuid4()), "a" * 64)
    monkeypatch.setattr(
        main,
        "identity_from_key",
        lambda *_args, **_kwargs: (tenant_id, requester_id),
    )

    def unexpected_invoice_execution(*_args, **_kwargs):
        pytest.fail("public /nina-run reached paid invoice execution without checkout context")

    monkeypatch.setattr(business_runtime, "run_invoice_verify", unexpected_invoice_execution)
    result = main.create_nina_run(
        {"task": task, "requested_tools": ["invoice.verify"]},
        "tenant-api-key",
    )

    assert result["status"] == "BLOCK"
    assert result["nina"]["status"] == "BLOCK"
