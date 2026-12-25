"""Deterministic per-agent model routing; providers never silently fail over."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import ipaddress
import json
import math
import os
import re
from typing import Mapping
from urllib.parse import urlsplit


_ROUTE_SCHEMA = "ola.model-routes/v1"
_ROUTE_FIELDS = {
    "provider", "model", "model_digest", "timeout_seconds",
    "num_predict", "num_ctx", "max_output_tokens",
}
_AGENT_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$")


@dataclass(frozen=True)
class ModelRoute:
    agent: str
    provider: str
    model: str
    model_digest: str | None
    timeout_seconds: float
    num_predict: int | None
    num_ctx: int | None
    max_output_tokens: int | None
    route_id: str
    route_config_digest: str
    route_config: dict


def _positive_number(value, name: str, *, minimum: float, maximum: float) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"{name} must be between {minimum:g} and {maximum:g}")
    return number


def _bounded_int(value, name: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _load_routes(environ: Mapping[str, str]) -> dict:
    raw = environ.get("OLA_MODEL_ROUTES_JSON")
    if raw is None or raw == "":
        return {}
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 16_384:
        raise ValueError("OLA_MODEL_ROUTES_JSON exceeds the 16 KiB configuration limit")
    try:
        document = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("OLA_MODEL_ROUTES_JSON must be strict JSON") from None
    if (
        not isinstance(document, dict)
        or set(document) != {"schema", "routes"}
        or document.get("schema") != _ROUTE_SCHEMA
        or not isinstance(document.get("routes"), dict)
        or len(document["routes"]) > 32
    ):
        raise ValueError("OLA_MODEL_ROUTES_JSON has an unsupported schema or route count")
    for agent, route in document["routes"].items():
        if agent != "*" and (not isinstance(agent, str) or not _AGENT_ID.fullmatch(agent)):
            raise ValueError("model route contains an invalid agent key")
        if not isinstance(route, dict) or set(route) - _ROUTE_FIELDS:
            raise ValueError("model route contains unsupported fields")
    return document["routes"]


def resolve_model_route(agent: str, *, invoice_task: bool = False,
                        environ: Mapping[str, str] | None = None) -> ModelRoute:
    """Resolve one explicit provider/model route without fallback after invocation."""
    env = os.environ if environ is None else environ
    if not isinstance(agent, str) or not _AGENT_ID.fullmatch(agent):
        raise ValueError("model route requires a valid agent identifier")

    routes = _load_routes(env)
    config = routes.get(agent, routes.get("*", {}))
    if not isinstance(config, dict):
        raise ValueError("model route must be a JSON object")

    provider = str(config.get("provider", env.get("OLA_LLM_PROVIDER", "openai"))).strip().lower()
    if provider not in {"openai", "ollama"}:
        raise ValueError("unsupported model provider in route configuration")

    default_model = env.get("OLA_LLM_MODEL", "").strip()
    if provider == "ollama" and not default_model:
        default_model = env.get("OLLAMA_MODEL", "qwen2.5:0.5b-instruct").strip()
    model = str(config.get("model", default_model)).strip()
    if not _MODEL_ID.fullmatch(model):
        raise ValueError("model identifier is missing or invalid")

    model_digest = config.get("model_digest")
    if model_digest is not None and (
        not isinstance(model_digest, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", model_digest)
    ):
        raise ValueError("model_digest must be a sha256 fingerprint")

    default_timeout = 180 if provider == "ollama" and invoice_task else (
        120 if provider == "ollama" else 60
    )
    timeout = _positive_number(
        config.get("timeout_seconds", env.get("OLA_LLM_TIMEOUT", default_timeout)),
        "OLA_LLM_TIMEOUT", minimum=1, maximum=900,
    )

    num_predict = None
    num_ctx = None
    max_output_tokens = None
    if provider == "ollama":
        if "max_output_tokens" in config:
            raise ValueError("max_output_tokens is only valid for OpenAI routes")
        default_predict = 2048 if invoice_task else 512
        raw_predict = config.get(
            "num_predict",
            env.get("OLA_OLLAMA_NUM_PREDICT", str(default_predict)),
        )
        if raw_predict is None:
            raise ValueError("OLA_OLLAMA_NUM_PREDICT cannot be null")
        if isinstance(raw_predict, str) and raw_predict.isascii() and raw_predict.isdecimal():
            raw_predict = int(raw_predict)
        upper = 2048 if invoice_task else 512
        lower = 128 if invoice_task else 1
        num_predict = _bounded_int(raw_predict, "OLA_OLLAMA_NUM_PREDICT",
                                   minimum=lower, maximum=upper)

        raw_ctx = config.get(
            "num_ctx", env.get("OLA_OLLAMA_NUM_CTX", "4096")
        )
        if raw_ctx is None:
            raise ValueError("OLA_OLLAMA_NUM_CTX cannot be null")
        if isinstance(raw_ctx, str) and raw_ctx.isascii() and raw_ctx.isdecimal():
            raw_ctx = int(raw_ctx)
        num_ctx = _bounded_int(raw_ctx, "OLA_OLLAMA_NUM_CTX",
                               minimum=2048, maximum=32768)
    else:
        if "num_predict" in config or "num_ctx" in config:
            raise ValueError("num_predict and num_ctx are only valid for Ollama routes")
        default_output_tokens = 2048 if invoice_task else 512
        raw_output_tokens = config.get(
            "max_output_tokens",
            env.get("OLA_LLM_MAX_OUTPUT_TOKENS", str(default_output_tokens)),
        )
        if raw_output_tokens is None:
            raise ValueError("OLA_LLM_MAX_OUTPUT_TOKENS cannot be null")
        if isinstance(raw_output_tokens, str) and raw_output_tokens.isascii() and raw_output_tokens.isdecimal():
            raw_output_tokens = int(raw_output_tokens)
        max_output_tokens = _bounded_int(
            raw_output_tokens, "OLA_LLM_MAX_OUTPUT_TOKENS",
            minimum=1, maximum=8192,
        )

    endpoint = (
        env.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        if provider == "openai"
        else env.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    )
    try:
        parsed_endpoint = urlsplit(str(endpoint).strip().rstrip("/"))
        hostname = (parsed_endpoint.hostname or "").rstrip(".").lower()
        port = parsed_endpoint.port
    except ValueError:
        raise ValueError("model provider endpoint is malformed") from None
    if (
        parsed_endpoint.scheme not in {"http", "https"}
        or not hostname
        or parsed_endpoint.username
        or parsed_endpoint.password
        or parsed_endpoint.query
        or parsed_endpoint.fragment
    ):
        raise ValueError("model provider endpoint identity is invalid")
    if provider == "openai":
        allowed_hosts = sorted({
            item.strip().lower().rstrip(".")
            for item in env.get("OLA_LLM_ALLOWED_HOSTS", "api.openai.com").split(",")
            if item.strip()
        })
        if (
            parsed_endpoint.scheme.lower() != "https"
            or hostname not in allowed_hosts
            or port not in {None, 443}
        ):
            raise ValueError("OpenAI endpoint must use HTTPS on an allowlisted host and port 443")
        endpoint_policy = {
            "kind": "https-host-allowlist",
            "allowed_hosts": allowed_hosts,
        }
    else:
        allowed_hosts = sorted({
            item.strip().lower().rstrip(".")
            for item in env.get("OLA_OLLAMA_ALLOWED_HOSTS", "").split(",")
            if item.strip()
        })
        try:
            loopback = ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            loopback = hostname == "localhost"
        if parsed_endpoint.scheme.lower() == "http" and not loopback:
            raise ValueError("Ollama HTTP endpoint must be loopback")
        if parsed_endpoint.scheme.lower() == "https" and not loopback:
            if hostname not in allowed_hosts:
                raise ValueError("Ollama HTTPS endpoint must be allowlisted")
            if port not in {None, 443}:
                raise ValueError("Ollama HTTPS endpoint must use port 443")
        endpoint_policy = {
            "kind": "ollama-loopback-or-https-allowlist",
            "allowed_hosts": allowed_hosts,
        }

    endpoint_identity = {
        "scheme": parsed_endpoint.scheme.lower(),
        "host": hostname,
        "port": port,
        "path": parsed_endpoint.path.rstrip("/"),
    }
    material = {
        "schema": _ROUTE_SCHEMA,
        "agent": agent,
        "provider": provider,
        "model": model,
        "model_digest": model_digest,
        "timeout_seconds": timeout,
        "num_predict": num_predict,
        "num_ctx": num_ctx,
        "max_output_tokens": max_output_tokens,
        "endpoint": endpoint_identity,
        "endpoint_policy": endpoint_policy,
    }
    encoded = json.dumps(
        material, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    return ModelRoute(
        agent=agent,
        provider=provider,
        model=model,
        model_digest=model_digest,
        timeout_seconds=timeout,
        num_predict=num_predict,
        num_ctx=num_ctx,
        max_output_tokens=max_output_tokens,
        route_id=f"{provider}:{model}:{agent}",
        route_config_digest=digest,
        route_config=material,
    )
