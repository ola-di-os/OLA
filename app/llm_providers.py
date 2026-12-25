"""Transport adapters for external and local LLM providers.

Adapters own provider HTTP payloads and endpoint validation only. Routing,
workflow policy, response schemas and execution provenance are owned elsewhere.
"""
import hashlib
import ipaddress
import json
import os
import uuid
from urllib.parse import urlsplit

import httpx


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_ollama_base_url(base_url):
    try:
        parsed = urlsplit(base_url)
        host = (parsed.hostname or "").rstrip(".").lower()
        parsed.port
    except ValueError:
        raise RuntimeError("OLLAMA_BASE_URL is not an approved Ollama endpoint") from None
    if (not host or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.scheme not in {"http", "https"}):
        raise RuntimeError("OLLAMA_BASE_URL is not an approved Ollama endpoint")
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = host == "localhost"
    allowed_hosts = {
        item.strip().lower().rstrip(".")
        for item in os.getenv("OLA_OLLAMA_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    }
    if parsed.scheme == "http" and not is_loopback:
        raise RuntimeError("OLLAMA_BASE_URL requires loopback HTTP or an allowlisted HTTPS host")
    if parsed.scheme == "https" and not is_loopback and host not in allowed_hosts:
        raise RuntimeError("OLLAMA_BASE_URL requires loopback HTTP or an allowlisted HTTPS host")
    return base_url


def invoke_openai(*, agent, task, context, prompt, system_message,
                  timeout_seconds, max_output_tokens):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OLA_LLM_MODE=required but OPENAI_API_KEY is missing")
    model = os.getenv("OLA_LLM_MODEL", "").strip()
    if not model:
        raise RuntimeError("OLA_LLM_MODEL must be explicitly configured when LLM mode is required")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    parsed_url = urlsplit(base_url)
    allowed_hosts = {
        host.strip().lower()
        for host in os.getenv("OLA_LLM_ALLOWED_HOSTS", "api.openai.com").split(",")
        if host.strip()
    }
    if (parsed_url.scheme != "https" or not parsed_url.hostname
            or parsed_url.hostname.lower() not in allowed_hosts
            or parsed_url.username or parsed_url.password
            or parsed_url.query or parsed_url.fragment):
        raise RuntimeError("OPENAI_BASE_URL is not an approved HTTPS LLM endpoint")

    response_schema = context.get("response_schema")
    payload = {
        "model": model,
        "input": [
            {"role": "system", "content": system_message},
            {"role": "user", "content": prompt},
        ],
        "max_output_tokens": max_output_tokens,
        "store": False,
    }
    if response_schema is not None:
        payload["text"] = {
            "format": {
                "type": "json_schema",
                "name": (
                    "nina_dag_plan"
                    if agent == "nina_dag_planner"
                    else "nina_worker_response"
                ),
                "strict": True,
                "schema": response_schema,
            }
        }

    response = httpx.post(
        base_url + "/responses",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    body = response.json()
    output = body.get("output_text")
    if not output:
        parts = []
        for item in body.get("output", []):
            for content in item.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    parts.append(content["text"])
        output = "\n".join(parts)
    if not output:
        raise RuntimeError("OpenAI response contained no output text")
    provider_response_id = body.get("id")
    return {
        "provider": "openai",
        "model": model,
        "invocation_type": "real_llm",
        "prompt_digest": _digest(prompt),
        "response_digest": _digest(output),
        "output": output,
        "response_id": provider_response_id,
        "provider_response_id": provider_response_id,
        "response_id_kind": "provider_native",
    }


def invoke_ollama(*, agent, task, context, prompt, system_message,
                  timeout_seconds, max_output_tokens):
    model = os.getenv("OLA_LLM_MODEL", os.getenv("OLLAMA_MODEL", "qwen2.5:0.5b-instruct"))
    base_url = os.getenv(
        "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
    ).strip().rstrip("/")
    base_url = validate_ollama_base_url(base_url)

    options = {"temperature": 0}
    token_budget = os.getenv("OLA_OLLAMA_NUM_PREDICT")
    if token_budget is not None:
        if (not token_budget.isascii() or not token_budget.isdecimal()
                or not 1 <= int(token_budget) <= 512):
            raise ValueError("OLA_OLLAMA_NUM_PREDICT must be an integer from 1 to 512")
        options["num_predict"] = int(token_budget)

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_message},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": options,
    }
    response_schema = context.get("response_schema")
    if response_schema is not None:
        payload["format"] = response_schema
        options["num_predict"] = max(options.get("num_predict", 0), 256)

    response = httpx.post(
        f"{base_url}/api/chat",
        headers={"Content-Type": "application/json"},
        json=payload,
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    body = response.json()
    output = body.get("message", {}).get("content")
    if not output:
        raise RuntimeError("Ollama response contained no message content")
    provider_response_id = body.get("id")
    response_id = provider_response_id or f"ollama:client:{uuid.uuid4()}"
    return {
        "provider": "ollama",
        "model": model,
        "invocation_type": "real_llm",
        "prompt_digest": _digest(prompt),
        "response_digest": _digest(output),
        "output": output,
        "response_id": response_id,
        "provider_response_id": provider_response_id,
        "response_id_kind": (
            "provider_native" if provider_response_id else "client_correlation"
        ),
    }
