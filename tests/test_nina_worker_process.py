import os
import uuid

import httpx
import pytest

from app.nina_workflow import run_nina_workflow, model_plan
from app.workflow_engine import WorkflowPlanError, validate_plan, _digest
from app.worker_process import _safe_excerpt
from app.agent_runtime import _invoke_llm


def test_ollama_read_timeout_honors_configured_120_seconds(monkeypatch):
    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_MODEL", "qwen2.5:0.5b-instruct")
    monkeypatch.setenv("OLA_LLM_TIMEOUT", "120")
    monkeypatch.delenv("OLA_OLLAMA_NUM_PREDICT", raising=False)

    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "message": {"content": "answer"},
                "id": "ollama-timeout-test",
                "created_at": "2026-12-25T18:00:00Z",
            }

    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or Response(),
    )

    result = _invoke_llm("analyst", "Analyse the supplied evidence.", {})

    assert result["invocation_type"] == "real_llm"
    timeout = calls[0][1]["timeout"]
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.connect == 5.0
    assert timeout.read == 120.0
    assert timeout.write == 10.0
    assert timeout.pool == 5.0


def test_openai_read_timeout_honors_configured_120_seconds(monkeypatch):
    monkeypatch.setenv("OLA_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_MODEL", "gpt-test-model")
    monkeypatch.setenv("OLA_LLM_TIMEOUT", "120")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "response-timeout-test", "output_text": "answer"}

    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or Response(),
    )

    result = _invoke_llm("analyst", "Analyse the supplied evidence.", {})

    assert result["invocation_type"] == "real_llm"
    timeout = calls[0][1]["timeout"]
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.connect == 5.0
    assert timeout.read == 120.0
    assert timeout.write == 10.0
    assert timeout.pool == 5.0


def test_invalid_llm_timeout_is_rejected_before_provider_call(monkeypatch):
    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_MODEL", "qwen2.5:0.5b-instruct")
    monkeypatch.setenv("OLA_LLM_TIMEOUT", "901")
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "message": {"content": "answer"},
                "id": "ollama-invalid-timeout",
                "created_at": "2026-12-25T18:00:00Z",
            }

    monkeypatch.setattr(
        httpx, "post",
        lambda *args, **kwargs: calls.append(args) or Response(),
    )

    with pytest.raises(ValueError, match="OLA_LLM_TIMEOUT"):
        _invoke_llm("analyst", "Analyse the supplied evidence.", {})

    assert calls == []


def test_six_default_nina_workers_have_six_distinct_child_processes(monkeypatch):
    monkeypatch.delenv("OLA_REQUIRE_BUILD_INFO", raising=False)
    monkeypatch.setenv("OLA_RUNTIME_COMMIT", "a" * 40)

    nodes = validate_plan({"nodes": [
        {"id": f"worker_{index}", "tool": "safe_expression",
         "task": f"calculate {index} + 1", "needs": []}
        for index in range(6)
    ]}, allowed_tools={"safe_expression"})

    writes = []

    def append(tenant_id, record_type, payload):
        writes.append((record_type, payload))
        return {"id": str(len(writes))}

    result = run_nina_workflow(
        tenant_id="six-process-" + str(uuid.uuid4()),
        requester_id="six-process-test",
        goal="Execute six independent worker processes.",
        allowed_tools=["safe_expression"],
        append=append,
        planner=lambda goal, tools: (
            nodes, {"provider": "fixture", "model": "fixture", "response_id": "plan-6"}
        ),
    )

    completed = [payload for kind, payload in writes if kind == "task.completed"]
    worker_pids = [event.get("worker_pid") for event in completed]

    assert result["status"] == "COMPLETED_UNVERIFIED"
    assert len(completed) == 6
    assert len(set(worker_pids)) == 6
    assert all(isinstance(pid, int) and pid > 0 for pid in worker_pids)
    assert all(event.get("worker_parent_pid") == os.getpid() for event in completed)
    assert all(event.get("execution_boundary") == "subprocess" for event in completed)
    assert all(event.get("exit_code") == 0 for event in completed)

    planned = [
        payload for kind, payload in writes
        if kind == "workflow.planned"
    ]
    started = [
        payload for kind, payload in writes
        if kind == "task.started"
    ]
    assert len(planned) == 1
    mission_context = planned[0]["worker_context"]
    assert mission_context["mission_node_count"] == 6
    assert len(mission_context["mission_plan"]) == 6
    assert planned[0]["worker_context_digest"] == _digest(mission_context)
    assert len(started) == 6
    for start_event, completed_event in zip(started, completed):
        assert start_event["worker_context_digest"]
        assert start_event["worker_context_digest"] == completed_event["worker_context_digest"]


def test_failed_worker_persists_bounded_diagnostics_instead_of_generic_error(monkeypatch):
    monkeypatch.delenv("OLA_REQUIRE_BUILD_INFO", raising=False)
    monkeypatch.setenv("OLA_RUNTIME_COMMIT", "b" * 40)
    monkeypatch.setenv("OLA_LLM_PROVIDER", "unsupported-provider")
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_MODEL", "not-used")
    monkeypatch.setenv("OLA_LLM_TIMEOUT", "5")

    nodes = validate_plan({"nodes": [
        {"id": "provider_failure", "tool": "llm_agent",
         "task": "Return one JSON assessment.", "needs": []}
    ]}, allowed_tools={"llm_agent"})

    writes = []

    def append(tenant_id, record_type, payload):
        writes.append((record_type, payload))
        return {"id": str(len(writes))}

    result = run_nina_workflow(
        tenant_id="diagnostic-" + str(uuid.uuid4()),
        requester_id="diagnostic-test",
        goal="Preserve the actual provider failure cause.",
        allowed_tools=["llm_agent"],
        append=append,
        planner=lambda goal, tools: (
            nodes, {"provider": "fixture", "model": "fixture", "response_id": "plan-error"}
        ),
    )

    failed = [payload for kind, payload in writes if kind == "task.failed"]

    assert result["status"] == "BLOCK"
    assert len(failed) == 1
    assert failed[0]["error_code"] == "PROVIDER_UNSUPPORTED"
    assert failed[0]["error_stage"] == "provider_configuration"
    assert isinstance(failed[0]["worker_pid"], int)
    assert failed[0]["worker_parent_pid"] == os.getpid()
    assert failed[0]["stderr_sha256"]
    assert len(failed[0].get("stderr_excerpt", "")) <= 2048


def test_worker_stderr_redacts_provider_secrets_and_sensitive_mission_context():
    import json

    api_key = "sk-test-secret-value-1234567890"
    bearer = "eyJhbGciOiJIUzI1NiJ9.secret.payload"
    prompt = "Customer incident INC-78431: private payment gateway credentials"
    tenant_id = "tenant-private-123456789"
    context = {
        "node": {"task": prompt},
        "workflow_context": {
            "workflow_goal": "Investigate confidential settlement incidents.",
            "tenant_id": tenant_id,
        },
    }
    env = {
        "OPENAI_API_KEY": api_key,
        "OLA_WORKER_REDACTED_CONTEXT_JSON": json.dumps(context),
    }
    stderr = (
        f"Authorization: Bearer {bearer}; key={api_key}; task={prompt}; tenant={tenant_id}"
    ).encode()
    excerpt = _safe_excerpt(stderr, env)

    assert api_key not in excerpt
    assert bearer not in excerpt
    assert prompt not in excerpt
    assert tenant_id not in excerpt
    assert "[REDACTED]" in excerpt


def test_bearer_redaction_handles_whitespace_and_header_case():
    env = {}
    excerpt = _safe_excerpt(
        b"authorization:   Bearer abcdefghijklmnopqrstuvwxyz.123456",
        env,
    )
    assert "abcdefghijklmnopqrstuvwxyz" not in excerpt
    assert "[REDACTED]" in excerpt
