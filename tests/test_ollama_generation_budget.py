"""Bounded live Ollama generation must remain a REAL model invocation."""
from unittest.mock import Mock, patch
import httpx
import pytest
from app.agent_runtime import _invoke_llm

_BASE_ENV = {
    "OLA_LLM_PROVIDER": "ollama",
    "OLA_LLM_MODE": "required",
    "OLA_LLM_MODEL": "qwen2.5:0.5b-instruct",
    "OLA_LLM_TIMEOUT": "60",
}

def _fake_response():
    response = Mock()
    response.json.return_value = {"message": {"content": "real response"}, "id": "call-42"}
    return response

def test_bounded_generation_is_forwarded_to_real_ollama_transport():
    env = {**_BASE_ENV, "OLA_OLLAMA_NUM_PREDICT": "96"}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", return_value=_fake_response()) as post:
        result = _invoke_llm("codeact", "Calculate 17 * 23", {})
    assert post.call_count == 1
    args, kwargs = post.call_args
    assert args[0] == "http://127.0.0.1:11434/api/chat"
    assert kwargs["json"]["options"] == {"temperature": 0, "num_predict": 96}
    assert kwargs["json"]["stream"] is False
    assert result["provider"] == "ollama"
    assert result["invocation_type"] == "real_llm"
    assert result["response_id"] == "call-42"
    import hashlib
    assert result["response_digest"] == hashlib.sha256(b"real response").hexdigest()

def test_configured_provider_timeout_is_respected():
    env = {**_BASE_ENV, "OLA_LLM_TIMEOUT": "60"}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", return_value=_fake_response()) as post:
        _invoke_llm("react", "test", {})
    assert post.call_args.kwargs["timeout"] == 60.0


def test_unconfigured_budget_preserves_existing_behavior():
    with patch.dict("os.environ", _BASE_ENV, clear=True), patch("httpx.post", return_value=_fake_response()) as post:
        _invoke_llm("react", "test", {})
    assert post.call_args.kwargs["json"]["options"] == {"temperature": 0}

@pytest.mark.parametrize("budget", ["", "0", "-1", "513", "10.5", " 96", "true", "inf", "NaN"])
def test_invalid_budgets_block_before_network(budget):
    env = {**_BASE_ENV, "OLA_OLLAMA_NUM_PREDICT": budget}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match="OLA_OLLAMA_NUM_PREDICT"):
            _invoke_llm("agentic_rag", "test", {})
    post.assert_not_called()

@pytest.mark.parametrize("timeout", ["", "0", "-1", "nan", "inf", "not-a-number"])
def test_invalid_provider_timeout_blocks_before_network(timeout):
    env = {**_BASE_ENV, "OLA_LLM_TIMEOUT": timeout}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match="OLA_LLM_TIMEOUT"):
            _invoke_llm("react", "test", {})
    post.assert_not_called()


def test_provider_timeout_fails_closed_without_deterministic_fallback():
    env = {**_BASE_ENV, "OLA_OLLAMA_NUM_PREDICT": "96"}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", side_effect=httpx.ReadTimeout("provider slow")) as post:
        with pytest.raises(httpx.ReadTimeout):
            _invoke_llm("codeact", "test", {})
    post.assert_called_once()

def test_ollama_worker_forwards_native_structured_response_schema():
    from app.workflow_contracts import NINA_WORKER_RESPONSE_SCHEMA
    env = {
        **_BASE_ENV,
        "OLA_OLLAMA_NUM_PREDICT": "64",
    }
    context = {"response_schema": NINA_WORKER_RESPONSE_SCHEMA}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", return_value=_fake_response()) as post:
        result = _invoke_llm("tls_worker", "Assess certificate", context)
    assert post.call_count == 1
    assert post.call_args.kwargs["json"]["format"] == NINA_WORKER_RESPONSE_SCHEMA
    assert post.call_args.kwargs["json"]["options"]["num_predict"] >= 256
    assert result["invocation_type"] == "real_llm"


@pytest.mark.parametrize("budget", ["", "0", "-1", "4097", "1.5", " 512", "nan"])
def test_openai_max_output_tokens_must_be_bounded_integer(budget):
    env = {
        "OLA_LLM_PROVIDER": "openai",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "gpt-test",
        "OPENAI_API_KEY": "test-key-not-real",
        "OLA_LLM_MAX_OUTPUT_TOKENS": budget,
    }
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match="OLA_LLM_MAX_OUTPUT_TOKENS"):
            _invoke_llm("tls_worker", "Assess certificate", {})
    post.assert_not_called()


def test_openai_worker_uses_responses_json_schema_format():
    from app.workflow_contracts import NINA_WORKER_RESPONSE_SCHEMA
    response = Mock()
    response.json.return_value = {"id": "openai-response-1", "output_text": '{"decision":"PASS","findings":[],"unknowns":[],"recommendations":[]}'}
    env = {
        "OLA_LLM_PROVIDER": "openai",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "gpt-test",
        "OPENAI_API_KEY": "test-key-not-real",
        "OLA_LLM_MAX_OUTPUT_TOKENS": "768",
        "OLA_LLM_TIMEOUT": "77",
    }
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", return_value=response) as post:
        result = _invoke_llm(
            "tls_worker", "Assess certificate",
            {"response_schema": NINA_WORKER_RESPONSE_SCHEMA},
        )
    payload = post.call_args.kwargs["json"]
    assert post.call_args.args[0] == "https://api.openai.com/v1/responses"
    assert payload["max_output_tokens"] == 768
    assert payload["store"] is False
    assert payload["text"]["format"] == {
        "type": "json_schema",
        "name": "nina_worker_response",
        "strict": True,
        "schema": NINA_WORKER_RESPONSE_SCHEMA,
    }
    assert post.call_args.kwargs["timeout"] == 77.0
    assert result["response_id"] == "openai-response-1"


def test_openai_worker_uses_provider_adapter_module():
    import app.llm_providers as providers
    assert callable(providers.invoke_openai)
    assert callable(providers.invoke_ollama)


def test_openai_and_ollama_are_registered_as_distinct_provider_adapters():
    from app.model_router import PROVIDER_ADAPTERS
    assert PROVIDER_ADAPTERS["openai"].__module__ == "app.llm_providers"
    assert PROVIDER_ADAPTERS["ollama"].__module__ == "app.llm_providers"
    assert PROVIDER_ADAPTERS["openai"] is not PROVIDER_ADAPTERS["ollama"]


def test_openai_planner_uses_the_same_nina_dag_schema_as_ollama():
    from app.workflow_contracts import build_nina_plan_schema

    schema = build_nina_plan_schema(["llm_agent"], independent_only=True)
    response = Mock()
    response.json.return_value = {
        "id": "openai-planner-response-1",
        "output_text": (
            '{"nodes":[{"id":"tls","tool":"llm_agent","task":"assess TLS","needs":[]},'
            '{"id":"backup","tool":"llm_agent","task":"assess backups","needs":[]}]}'
        ),
    }
    env = {
        "OLA_LLM_PROVIDER": "openai",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "gpt-test",
        "OPENAI_API_KEY": "test-key-not-real",
        "OLA_LLM_MAX_OUTPUT_TOKENS": "768",
        "OLA_LLM_TIMEOUT": "77",
    }
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", return_value=response) as post:
        result = _invoke_llm(
            "nina_dag_planner",
            "Assess TLS and backups",
            {
                "allowed_tools": ["llm_agent"],
                "independent_only": True,
                "response_schema": schema,
            },
        )
    payload = post.call_args.kwargs["json"]
    assert post.call_args.args[0] == "https://api.openai.com/v1/responses"
    assert payload["text"]["format"] == {
        "type": "json_schema",
        "name": "nina_dag_plan",
        "strict": True,
        "schema": schema,
    }
    assert payload["max_output_tokens"] == 768
    assert payload["store"] is False
    assert result["response_id"] == "openai-planner-response-1"


def test_planner_refuses_to_call_provider_without_shared_response_schema():
    env = {
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "qwen2.5:3b",
    }
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match="provider-neutral JSON response schema"):
            _invoke_llm(
                "nina_dag_planner",
                "Assess TLS and backups",
                {"allowed_tools": ["llm_agent"]},
            )
    post.assert_not_called()


def test_model_router_dispatches_explicit_provider_without_fallback(monkeypatch):
    from app import model_router

    calls = []

    def fake_openai(**kwargs):
        calls.append(("openai", kwargs))
        return {"provider": "openai", "response_id": "openai-1"}

    monkeypatch.setitem(model_router.PROVIDER_ADAPTERS, "openai", fake_openai)
    result = model_router.route_llm_request(
        "openai",
        agent="worker",
        task="analyse",
        context={},
        prompt="{}",
        system_message="system",
        timeout_seconds=30,
        max_output_tokens=512,
    )
    assert result["provider"] == "openai"
    assert calls[0][0] == "openai"
    assert calls[0][1]["prompt"] == "{}"


def test_model_router_rejects_unknown_provider_without_fallback():
    from app.model_router import route_llm_request

    with pytest.raises(RuntimeError, match="unsupported provider"):
        route_llm_request(
            "unknown-provider",
            agent="worker",
            task="analyse",
            context={},
            prompt="{}",
            system_message="system",
            timeout_seconds=30,
            max_output_tokens=512,
        )


def test_reused_nina_igor_workflow_sets_bounded_real_ollama_and_preserves_failure_proofs():
    # This reusable job is called by the 12h automation; fixing only
    # ollama-real-runtime.yml does not change that scheduled path.
    from pathlib import Path
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "nina-igor-ollama.yml"
    ).read_text(encoding="utf-8")
    assert 'OLA_LLM_PROVIDER: ollama' in workflow
    assert 'OLA_LLM_MODE: required' in workflow
    assert 'OLA_OLLAMA_NUM_PREDICT: "96"' in workflow
    assert '-e OLA_OLLAMA_NUM_PREDICT="$OLA_OLLAMA_NUM_PREDICT"' in workflow
    assert '      - name: Capture Ollama failure diagnostics\\n        if: failure()' .replace('\\n', '\n') in workflow
    assert '      - name: Upload Ollama failure evidence\\n        if: failure()' .replace('\\n', '\n') in workflow
    for name in (
        "nina-igor-runtime-failure.log",
        "ollama-service-failure.log",
        "ollama-processes-failure.json",
    ):
        assert name in workflow
    assert 'assert body["human_gate"]["status"]=="BLOCK", body' in workflow


def test_real_ollama_acceptance_requires_six_semantic_workers_and_fresh_igor():
    from pathlib import Path
    script = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "verify_nina_parallel_ollama.py"
    ).read_text(encoding="utf-8")
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "nina-parallel-dag.yml"
    ).read_text(encoding="utf-8")
    for node in (
        "tls_certificate_expiry", "tls_protocol_posture",
        "tls_missing_evidence", "backup_failure_domain",
        "backup_restore_test", "backup_rpo_rto",
    ):
        assert node in script
    assert "required_worker_count=6" in script
    assert "require_all_processes_overlap=True" in script
    assert "verify_dag_records_fresh" in script
    assert "semantic_check(node_id, parsed)" in script
    assert 'OLA_LLM_MODEL: qwen2.5:3b' in workflow
    assert "OLA_LLM_MAX_CONCURRENT_REQUESTS: '2'" in workflow
    assert "OLA_NINA_WORKER_TIMEOUT: '420'" in workflow
    assert "nina-six-process-proof.json" in workflow
    assert "nina-six-process-evidence.json" in workflow
