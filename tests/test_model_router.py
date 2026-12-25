import json

import httpx
import pytest

from app.model_router import resolve_model_route
from app.agent_runtime import _invoke_llm


def test_global_ollama_route_preserves_existing_environment_contract():
    route = resolve_model_route("analyst", environ={
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODEL": "qwen2.5:3b",
        "OLA_LLM_TIMEOUT": "120",
        "OLA_OLLAMA_NUM_PREDICT": "192",
    })
    assert route.provider == "ollama"
    assert route.model == "qwen2.5:3b"
    assert route.timeout_seconds == 120
    assert route.num_predict == 192
    assert route.route_id == "ollama:qwen2.5:3b:analyst"
    assert len(route.route_config_digest) == 64


def test_per_agent_route_overrides_global_provider_without_fallback():
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "security_reviewer": {
                "provider": "openai",
                "model": "gpt-review-model",
                "timeout_seconds": 180,
                "max_output_tokens": 1024,
            }
        },
    }
    route = resolve_model_route("security_reviewer", environ={
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODEL": "qwen-default",
        "OLA_MODEL_ROUTES_JSON": json.dumps(config),
    })
    assert route.provider == "openai"
    assert route.model == "gpt-review-model"
    assert route.timeout_seconds == 180
    assert route.route_config_digest


def test_invalid_route_config_fails_closed():
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "reviewer": {"provider": "unknown-provider", "model": "model-x"}
        },
    }
    with pytest.raises(ValueError, match="unsupported model provider"):
        resolve_model_route("reviewer", environ={
            "OLA_MODEL_ROUTES_JSON": json.dumps(config),
        })


def test_route_rejects_unrecognized_fields_and_oversized_context():
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {"analyst": {"provider": "ollama", "model": "qwen", "base_url": "http://evil"}},
    }
    with pytest.raises(ValueError, match="unsupported fields"):
        resolve_model_route("analyst", environ={"OLA_MODEL_ROUTES_JSON": json.dumps(config)})

    with pytest.raises(ValueError, match="16 KiB"):
        resolve_model_route("analyst", environ={"OLA_MODEL_ROUTES_JSON": " " * 16385})


def test_agent_route_is_used_by_real_provider_adapter(monkeypatch):
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "security_reviewer": {
                "provider": "openai",
                "model": "gpt-review-model",
                "timeout_seconds": 120,
            }
        },
    }
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLA_LLM_MODEL", "qwen-default")
    monkeypatch.setenv("OLA_MODEL_ROUTES_JSON", json.dumps(config))
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "openai-routed-response", "output_text": "routed"}

    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or Response(),
    )
    result = _invoke_llm("security_reviewer", "Review the evidence.", {})

    assert calls[0][0] == "https://api.openai.com/v1/responses"
    assert calls[0][1]["json"]["model"] == "gpt-review-model"
    assert calls[0][1]["timeout"].read == 120
    assert calls[0][1]["json"]["max_output_tokens"] == 1024
    assert result["provider"] == "openai"
    assert result["model"] == "gpt-review-model"
    assert result["route_id"] == "openai:gpt-review-model:security_reviewer"
    assert len(result["route_config_digest"]) == 64


def test_openai_and_ollama_receive_strict_response_schema(monkeypatch):
    schema = {
        "type": "object",
        "properties": {"decision": {"type": "string", "enum": ["PASS", "FAIL"]}},
        "required": ["decision"],
        "additionalProperties": False,
    }
    calls = []

    class OpenAIResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "schema-openai", "output_text": '{"decision":"PASS"}'}

    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OLA_LLM_MODEL", "gpt-schema-test")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    monkeypatch.delenv("OLA_MODEL_ROUTES_JSON", raising=False)
    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or OpenAIResponse(),
    )
    _invoke_llm("analyst", "Assess the control.", {"response_schema": schema})
    assert calls[-1][1]["json"]["max_output_tokens"] == 512
    assert calls[-1][1]["json"]["text"]["format"] == {
        "type": "json_schema",
        "name": "ola_nina_worker_response",
        "strict": True,
        "schema": schema,
    }

    class OllamaResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "message": {"content": '{"decision":"PASS"}'},
                "created_at": "2026-12-25T18:00:00Z",
            }

    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLA_LLM_MODEL", "qwen-schema-test")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or OllamaResponse(),
    )
    _invoke_llm("analyst", "Assess the control.", {"response_schema": schema})
    assert calls[-1][1]["json"]["format"] == schema


def test_ollama_adapter_applies_route_context_budget_to_standard_workers(monkeypatch):
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "analyst": {
                "provider": "ollama",
                "model": "qwen2.5:3b",
                "timeout_seconds": 600,
                "num_predict": 512,
                "num_ctx": 2048,
            }
        },
    }
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OLA_MODEL_ROUTES_JSON", json.dumps(config))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "message": {"content": '{"decision":"UNKNOWN"}'},
                "created_at": "2026-12-25T18:00:00Z",
            }

    monkeypatch.setattr(
        httpx, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or Response(),
    )
    _invoke_llm("analyst", "Assess the supplied evidence.", {})

    assert calls[0][1]["json"]["model"] == "qwen2.5:3b"
    assert calls[0][1]["json"]["options"]["num_ctx"] == 2048
    assert calls[0][1]["json"]["options"]["num_predict"] == 512
    assert calls[0][1]["timeout"].read == 600


def test_router_blocks_non_loopback_ollama_http_before_provider_call():
    with pytest.raises(ValueError, match="Ollama HTTP endpoint must be loopback"):
        resolve_model_route("analyst", environ={
            "OLA_LLM_PROVIDER": "ollama",
            "OLA_LLM_MODEL": "qwen2.5:3b",
            "OLLAMA_BASE_URL": "http://192.0.2.10:11434",
        })


@pytest.mark.parametrize("base_url", [
    "http://api.openai.com/v1",
    "https://api.openai.com:8443/v1",
    "https://unapproved.example/v1",
])
def test_router_blocks_unapproved_openai_endpoint_before_provider_call(base_url):
    with pytest.raises(ValueError, match="OpenAI endpoint must use HTTPS"):
        resolve_model_route("reviewer", environ={
            "OLA_LLM_PROVIDER": "openai",
            "OLA_LLM_MODEL": "gpt-review-model",
            "OPENAI_BASE_URL": base_url,
            "OLA_LLM_ALLOWED_HOSTS": "api.openai.com",
        })


def test_route_manifest_binds_endpoint_identity_and_policy():
    route = resolve_model_route("analyst", environ={
        "OLA_LLM_PROVIDER": "ollama",
        "OLA_LLM_MODEL": "qwen2.5:3b",
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
    })
    assert route.route_config["endpoint"] == {
        "scheme": "http",
        "host": "127.0.0.1",
        "port": 11434,
        "path": "",
    }
    assert route.route_config["endpoint_policy"] == {
        "kind": "ollama-loopback-or-https-allowlist",
        "allowed_hosts": [],
    }
    from hashlib import sha256
    material = json.dumps(
        route.route_config, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    assert sha256(material).hexdigest() == route.route_config_digest


def test_model_digest_is_validated_and_bound_to_route_digest():
    import copy

    first_digest = "sha256:" + "a" * 64
    second_digest = "sha256:" + "b" * 64
    base = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "*": {
                "provider": "ollama",
                "model": "qwen2.5:3b",
                "model_digest": first_digest,
            }
        },
    }
    first = resolve_model_route("analyst", environ={
        "OLA_MODEL_ROUTES_JSON": json.dumps(base),
    })
    base["routes"]["*"]["model_digest"] = second_digest
    second = resolve_model_route("analyst", environ={
        "OLA_MODEL_ROUTES_JSON": json.dumps(base),
    })
    assert first.route_config["model_digest"] == first_digest
    assert second.route_config["model_digest"] == second_digest
    assert first.route_config_digest != second.route_config_digest


def test_model_router_rejects_malformed_provider_model_digest():
    config = {
        "schema": "ola.model-routes/v1",
        "routes": {"analyst": {
            "provider": "ollama",
            "model": "qwen2.5:3b",
            "model_digest": "sha256:short",
        }},
    }
    with pytest.raises(ValueError, match="model_digest"):
        resolve_model_route("analyst", environ={"OLA_MODEL_ROUTES_JSON": json.dumps(config)})


def test_router_blocks_nonstandard_remote_ollama_https_port():
    with pytest.raises(ValueError, match="Ollama HTTPS endpoint must use port 443"):
        resolve_model_route("analyst", environ={
            "OLA_LLM_PROVIDER": "ollama",
            "OLA_LLM_MODEL": "qwen2.5:3b",
            "OLLAMA_BASE_URL": "https://ollama.example:11434",
            "OLA_OLLAMA_ALLOWED_HOSTS": "ollama.example",
        })


def test_ollama_generation_budget_does_not_leak_into_openai_route():
    route = resolve_model_route("reviewer", environ={
        "OLA_LLM_PROVIDER": "openai",
        "OLA_LLM_MODEL": "gpt-review-model",
        "OLA_OLLAMA_NUM_PREDICT": "192",
        "OLA_OLLAMA_NUM_CTX": "4096",
    })
    assert route.num_predict is None
    assert route.num_ctx is None
    assert route.max_output_tokens == 512


def test_provider_specific_budgets_are_mutually_exclusive():
    with pytest.raises(ValueError, match="only valid for Ollama"):
        resolve_model_route("reviewer", environ={
            "OLA_MODEL_ROUTES_JSON": json.dumps({
                "schema": "ola.model-routes/v1",
                "routes": {"reviewer": {
                    "provider": "openai",
                    "model": "gpt-review-model",
                    "num_predict": 192,
                }},
            })
        })
    with pytest.raises(ValueError, match="only valid for OpenAI"):
        resolve_model_route("analyst", environ={
            "OLA_MODEL_ROUTES_JSON": json.dumps({
                "schema": "ola.model-routes/v1",
                "routes": {"analyst": {
                    "provider": "ollama",
                    "model": "qwen2.5:3b",
                    "max_output_tokens": 1024,
                }},
            })
        })
