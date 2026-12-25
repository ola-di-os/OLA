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
    response.json.return_value = {
        "message": {"content": "real response"},
        "id": "call-42",
        "created_at": "2026-12-07T08:00:00Z",
        "total_duration": 123456789,
        "prompt_eval_count": 321,
        "eval_count": 45,
    }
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
    assert result["response_id"].startswith("ollama:derived:")
    assert result["response_id_kind"] == "derived_response_fingerprint"
    assert result["created_at"] == "2026-12-07T08:00:00Z"

def test_unconfigured_budget_uses_bounded_default_context_and_generation():
    with patch.dict("os.environ", _BASE_ENV, clear=True), patch("httpx.post", return_value=_fake_response()) as post:
        _invoke_llm("react", "test", {})
    assert post.call_args.kwargs["json"]["options"] == {
        "temperature": 0,
        "num_ctx": 4096,
        "num_predict": 512,
    }

@pytest.mark.parametrize("budget", ["", "0", "-1", "513", "10.5", " 96", "true", "inf", "NaN"])
def test_invalid_budgets_block_before_network(budget):
    env = {**_BASE_ENV, "OLA_OLLAMA_NUM_PREDICT": budget}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match="OLA_OLLAMA_NUM_PREDICT"):
            _invoke_llm("agentic_rag", "test", {})
    post.assert_not_called()

def test_provider_timeout_fails_closed_without_deterministic_fallback():
    env = {**_BASE_ENV, "OLA_OLLAMA_NUM_PREDICT": "96"}
    with patch.dict("os.environ", env, clear=True), patch("httpx.post", side_effect=httpx.ReadTimeout("provider slow")) as post:
        with pytest.raises(httpx.ReadTimeout):
            _invoke_llm("codeact", "test", {})
    post.assert_called_once()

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



def test_invoice_ollama_uses_bounded_context_structured_schema_and_safe_timeout():
    env = {
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "qwen3.5:4b",
    }
    context = {
        "service_id": "invoice.verify",
        "service_version": "1.0.0",
    }
    with patch.dict("os.environ", env, clear=True), patch(
        "httpx.post", return_value=_fake_response()
    ) as post:
        result = _invoke_llm("codeact", "synthetic invoice prompt", context)

    request = post.call_args.kwargs
    assert isinstance(request["timeout"], httpx.Timeout)
    assert request["timeout"].connect == 5.0
    assert request["timeout"].read == 180.0
    assert request["timeout"].write == 10.0
    assert request["timeout"].pool == 5.0
    assert request["json"]["options"] == {
        "temperature": 0,
        "num_ctx": 4096,
        "num_predict": 1024,
    }
    schema = request["json"]["format"]
    assert schema["type"] == "object"
    assert set(schema["required"]) == {
        "invoice_number", "supplier_name", "invoice_date", "currency",
        "net_amount", "vat_rate_percent", "vat_amount", "gross_amount",
        "line_items", "unresolved_items", "source_refs",
    }
    assert schema["additionalProperties"] is False
    assert result["response_id_kind"] == "derived_response_fingerprint"
    assert result["model"] == "qwen3.5:4b"


def test_invoice_ollama_rejects_missing_created_at_instead_of_faking_provider_id():
    response = Mock()
    response.json.return_value = {"message": {"content": "{ }"}}
    env = {
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "qwen3.5:4b",
    }
    with patch.dict("os.environ", env, clear=True), patch(
        "httpx.post", return_value=response
    ):
        with pytest.raises(RuntimeError, match="omitted created_at"):
            _invoke_llm(
                "codeact",
                "synthetic invoice prompt",
                {"service_id": "invoice.verify"},
            )


@pytest.mark.parametrize(
    "message",
    [
        None,
        {},
        {"content": None},
        {"content": ""},
        {"content": "   "},
    ],
)
def test_invoice_ollama_rejects_missing_or_empty_answer_content(message):
    response = Mock()
    response.json.return_value = {"message": message}
    env = {
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "qwen3.5:4b",
    }
    with patch.dict("os.environ", env, clear=True), patch(
        "httpx.post", return_value=response
    ):
        with pytest.raises(RuntimeError, match="no message content"):
            _invoke_llm(
                "codeact",
                "synthetic invoice prompt",
                {"service_id": "invoice.verify"},
            )



@pytest.mark.parametrize(
    ("name", "value", "expected_error"),
    [
        ("OLA_OLLAMA_NUM_CTX", "1024", "OLA_OLLAMA_NUM_CTX"),
        ("OLA_OLLAMA_NUM_CTX", "invalid", "OLA_OLLAMA_NUM_CTX"),
        ("OLA_OLLAMA_NUM_PREDICT", "64", "OLA_OLLAMA_NUM_PREDICT"),
        ("OLA_OLLAMA_NUM_PREDICT", "2049", "OLA_OLLAMA_NUM_PREDICT"),
    ],
)
def test_invoice_ollama_rejects_unsafe_context_or_output_budget(
    name, value, expected_error
):
    env = {
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODE": "required",
        "OLA_LLM_MODEL": "qwen3.5:4b",
        name: value,
    }
    with patch.dict("os.environ", env, clear=True), patch("httpx.post") as post:
        with pytest.raises(ValueError, match=expected_error):
            _invoke_llm(
                "codeact",
                "synthetic invoice prompt",
                {"service_id": "invoice.verify"},
            )
    post.assert_not_called()
