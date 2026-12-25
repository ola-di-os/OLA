"""Explicit model routing policy for provider adapters.

No implicit fallback, retries across providers, or silent model substitution.
Callers must select an allowed provider and supply a bounded policy context.
"""
from .llm_providers import invoke_ollama, invoke_openai


PROVIDER_ADAPTERS = {
    "openai": invoke_openai,
    "ollama": invoke_ollama,
}


def route_llm_request(provider, *, agent, task, context, prompt,
                      system_message, timeout_seconds, max_output_tokens):
    """Dispatch to exactly one configured provider adapter."""
    if not isinstance(provider, str) or not provider.strip():
        raise RuntimeError("LLM provider must be explicitly configured")
    name = provider.strip().lower()
    adapter = PROVIDER_ADAPTERS.get(name)
    if adapter is None:
        raise RuntimeError(f"OLA_LLM_MODE=required but unsupported provider: {name}")
    return adapter(
        agent=agent,
        task=task,
        context=context,
        prompt=prompt,
        system_message=system_message,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
    )
