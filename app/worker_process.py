"""One real OS process per NINA DAG node, with bounded diagnostics.

The parent owns scheduling and evidence persistence. A child receives one
validated task plus its bounded execution context, executes only a registered
NINA capability, and returns a strict JSON envelope. The child never writes to
the evidence store.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any


MAX_REQUEST_BYTES = 131_072
MAX_RESPONSE_BYTES = 32_768
MAX_STDERR_EXCERPT = 2_048
DEFAULT_WORKER_TIMEOUT_SECONDS = 300


class WorkerProcessError(RuntimeError):
    """A child process failure with safe, bounded diagnostic metadata."""

    def __init__(self, diagnostics: dict[str, Any]):
        self.diagnostics = diagnostics
        super().__init__(str(diagnostics.get("error_code", "WORKER_EXECUTION_FAILED")))


def _canonical_digest(value: Any) -> str:
    material = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _classify_exception(exc: BaseException) -> tuple[str, str]:
    name = type(exc).__name__
    message = str(exc).lower()

    try:
        import httpx
    except ImportError:
        httpx = None

    if httpx is not None and isinstance(exc, httpx.TimeoutException):
        return "PROVIDER_TIMEOUT", "provider_request"
    if httpx is not None and isinstance(exc, httpx.HTTPStatusError):
        return "PROVIDER_HTTP_ERROR", "provider_response"
    if httpx is not None and isinstance(exc, (httpx.ConnectError, httpx.NetworkError)):
        return "PROVIDER_CONNECTION_ERROR", "provider_connect"
    if "unsupported provider" in message or "unsupported model provider" in message:
        return "PROVIDER_UNSUPPORTED", "provider_configuration"
    if isinstance(exc, ValueError) and any(
        token in message for token in ("ola_llm_", "ollama_", "schema", "json")
    ):
        return "MODEL_CONFIGURATION_INVALID", "provider_configuration"
    if name == "WorkflowPlanError":
        return "WORKER_CONTRACT_REJECTED", "worker_contract"
    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        return "WORKER_BOOTSTRAP_FAILED", "worker_bootstrap"
    if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
        return "WORKER_PROTOCOL_INVALID", "worker_protocol"
    return "WORKER_EXECUTION_FAILED", "worker_execution"


def _safe_excerpt(raw: bytes, environ: dict[str, str]) -> str:
    if not raw:
        return ""
    text = raw.decode("utf-8", errors="replace")
    # Remove configured credentials before evidence can contain stderr.
    secrets = {
        value for key, value in environ.items()
        if any(marker in key.upper() for marker in ("KEY", "TOKEN", "SECRET", "PASSWORD"))
        and isinstance(value, str) and len(value) >= 8
    }
    context_json = environ.get("OLA_WORKER_REDACTED_CONTEXT_JSON")
    if isinstance(context_json, str):
        try:
            context = json.loads(context_json)
        except (TypeError, ValueError):
            context = None

        def collect_sensitive_strings(value, key=None):
            sensitive_keys = {
                "task", "workflow_goal", "requester_id", "tenant_id",
                "prompt", "previous_output", "dependencies", "mission_plan",
            }
            if isinstance(value, str):
                if key in sensitive_keys or len(value) >= 32:
                    secrets.add(value)
            elif isinstance(value, dict):
                for child_key, child_value in value.items():
                    collect_sensitive_strings(child_value, child_key)
            elif isinstance(value, list):
                for child_value in value:
                    collect_sensitive_strings(child_value, key)

        if context is not None:
            collect_sensitive_strings(context)
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)sk-[A-Za-z0-9_-]{12,}", "[REDACTED]", text)
    text = re.sub(r"(?i)rk-[A-Za-z0-9_-]{12,}", "[REDACTED]", text)
    return text[-MAX_STDERR_EXCERPT:]


def _diagnostic(
    *,
    error_code: str,
    error_stage: str,
    error_class: str,
    worker_pid: int | None,
    worker_parent_pid: int,
    worker_started_ns: int,
    worker_finished_ns: int,
    exit_code: int | None,
    stderr: bytes,
    environ: dict[str, str],
) -> dict[str, Any]:
    return {
        "error_code": error_code,
        "error_stage": error_stage,
        "error_class": error_class,
        "worker_pid": worker_pid,
        "worker_parent_pid": worker_parent_pid,
        "worker_started_ns": worker_started_ns,
        "worker_finished_ns": worker_finished_ns,
        "exit_code": exit_code,
        "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
        "stderr_excerpt": _safe_excerpt(stderr, environ),
        "execution_boundary": "subprocess",
    }


def _child_environment() -> dict[str, str]:
    # Preserve only the operating-system/Python runtime and the provider
    # credentials/endpoints that the child actually needs. No DB, Stripe,
    # deployment, or unrelated application secrets are inherited.
    allowed_exact = {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG",
        "LC_ALL", "VIRTUAL_ENV", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "OLLAMA_BASE_URL", "OLLAMA_MODEL",
        "OLA_MODEL_ROUTES_JSON",
    }
    allowed_prefixes = (
        "OLA_LLM_", "OLA_OLLAMA_", "OLLAMA_",
    )
    env = {
        key: value for key, value in os.environ.items()
        if key in allowed_exact or key.startswith(allowed_prefixes)
    }
    project_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = project_root
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_worker_process(
    node,
    dependencies: dict[str, Any],
    workflow_context: dict[str, Any],
    *,
    timeout_seconds: float = DEFAULT_WORKER_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run one WorkflowNode in one distinct process; fail closed on any defect."""
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise ValueError("worker timeout must be a finite positive number")
    if not 1 <= timeout_seconds <= 3600:
        raise ValueError("worker timeout must be between 1 and 3600 seconds")
    if not isinstance(dependencies, dict) or not isinstance(workflow_context, dict):
        raise ValueError("worker context must be JSON objects")

    request = {
        "schema": "ola.worker-request/v1",
        "node": {
            "id": node.id,
            "tool": node.tool,
            "task": node.task,
            "needs": list(node.needs),
        },
        "dependencies": dependencies,
        "workflow_context": workflow_context,
    }
    request_bytes = json.dumps(
        request, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    request_context_digest = hashlib.sha256(request_bytes).hexdigest()
    if len(request_bytes) > MAX_REQUEST_BYTES:
        raise ValueError("worker request exceeds the bounded context size")

    env = _child_environment()
    diagnostic_env = {
        **env,
        "OLA_WORKER_REDACTED_CONTEXT_JSON": request_bytes.decode("utf-8"),
    }
    command = [sys.executable, "-m", "app.worker_process", "--child"]
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
    started_parent_ns = time.perf_counter_ns()
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(Path(__file__).resolve().parents[1]),
            env=env,
            shell=False,
            close_fds=True,
            start_new_session=(os.name != "nt"),
            creationflags=creationflags,
        )
    except OSError as exc:
        finished = time.perf_counter_ns()
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_START_FAILED",
            error_stage="process_start",
            error_class=type(exc).__name__,
            worker_pid=None,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished,
            exit_code=None,
            stderr=b"",
            environ=diagnostic_env,
        )) from None

    try:
        stdout, stderr = process.communicate(
            input=request_bytes,
            timeout=float(timeout_seconds),
        )
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate()
        finished_parent_ns = time.perf_counter_ns()
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_TIMEOUT",
            error_stage="process_execution",
            error_class="TimeoutExpired",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        )) from None

    finished_parent_ns = time.perf_counter_ns()
    if len(stdout) > MAX_RESPONSE_BYTES:
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_OUTPUT_TOO_LARGE",
            error_stage="worker_protocol",
            error_class="OutputLimitExceeded",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        ))

    try:
        envelope = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_PROTOCOL_INVALID",
            error_stage="worker_protocol",
            error_class="InvalidJSONEnvelope",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        )) from None

    if not isinstance(envelope, dict):
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_PROTOCOL_INVALID",
            error_stage="worker_protocol",
            error_class="NonObjectEnvelope",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        ))

    worker_pid = envelope.get("worker_pid")
    worker_parent_pid = envelope.get("worker_parent_pid")
    worker_started_ns = envelope.get("worker_started_ns")
    worker_finished_ns = envelope.get("worker_finished_ns")
    if envelope.get("worker_context_digest") != request_context_digest:
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_CONTEXT_MISMATCH",
            error_stage="worker_protocol",
            error_class="WorkerContextDigestMismatch",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        ))

    if (
        worker_pid != process.pid
        or worker_parent_pid != os.getpid()
        or not isinstance(worker_started_ns, int)
        or isinstance(worker_started_ns, bool)
        or not isinstance(worker_finished_ns, int)
        or isinstance(worker_finished_ns, bool)
        or worker_started_ns >= worker_finished_ns
    ):
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_IDENTITY_MISMATCH",
            error_stage="worker_protocol",
            error_class="ProcessIdentityMismatch",
            worker_pid=process.pid,
            worker_parent_pid=os.getpid(),
            worker_started_ns=started_parent_ns,
            worker_finished_ns=finished_parent_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        ))

    if process.returncode != 0 or envelope.get("status") != "completed":
        failure = envelope.get("diagnostic", {})
        if not isinstance(failure, dict):
            failure = {}
        diag = _diagnostic(
            error_code=str(failure.get("error_code", "WORKER_EXECUTION_FAILED")),
            error_stage=str(failure.get("error_stage", "worker_execution")),
            error_class=str(failure.get("error_class", "ChildProcessError")),
            worker_pid=worker_pid,
            worker_parent_pid=worker_parent_pid,
            worker_started_ns=worker_started_ns,
            worker_finished_ns=worker_finished_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        )
        raise WorkerProcessError(diag)

    output = envelope.get("output")
    try:
        output_bytes = json.dumps(
            output, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError):
        output_bytes = b""
    if not output_bytes or len(output_bytes) > 8192:
        raise WorkerProcessError(_diagnostic(
            error_code="WORKER_OUTPUT_INVALID",
            error_stage="worker_protocol",
            error_class="InvalidWorkerOutput",
            worker_pid=worker_pid,
            worker_parent_pid=worker_parent_pid,
            worker_started_ns=worker_started_ns,
            worker_finished_ns=worker_finished_ns,
            exit_code=process.returncode,
            stderr=stderr,
            environ=diagnostic_env,
        ))

    from .workflow_engine import WorkerExecutionResult

    return WorkerExecutionResult(
        output=output,
        metadata={
            "worker_pid": worker_pid,
            "worker_parent_pid": worker_parent_pid,
            "worker_started_ns": worker_started_ns,
            "worker_finished_ns": worker_finished_ns,
            "exit_code": process.returncode,
            "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
            "stderr_excerpt": _safe_excerpt(stderr, env),
            "execution_boundary": "subprocess",
            "worker_context_digest": request_context_digest,
        },
    )


def _child_main() -> int:
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        return 64
    started = time.perf_counter_ns()
    try:
        request = json.loads(raw.decode("utf-8"))
        if not isinstance(request, dict) or request.get("schema") != "ola.worker-request/v1":
            raise ValueError("invalid worker request schema")
        node_data = request.get("node")
        dependencies = request.get("dependencies")
        workflow_context = request.get("workflow_context")
        if (
            not isinstance(node_data, dict)
            or set(node_data) != {"id", "tool", "task", "needs"}
            or not isinstance(dependencies, dict)
            or not isinstance(workflow_context, dict)
        ):
            raise ValueError("invalid worker request fields")

        from .workflow_engine import WorkflowNode
        from .nina_workflow import execute_registered_node

        node = WorkflowNode(
            id=node_data["id"],
            tool=node_data["tool"],
            task=node_data["task"],
            needs=tuple(node_data["needs"]),
        )
        output = execute_registered_node(node, dependencies, workflow_context)
        finished = time.perf_counter_ns()
        context_digest = _canonical_digest(request)
        envelope = {
            "status": "completed",
            "worker_context_digest": context_digest,
            "output": output,
            "worker_pid": os.getpid(),
            "worker_parent_pid": os.getppid(),
            "worker_started_ns": started,
            "worker_finished_ns": finished,
        }
        encoded = json.dumps(
            envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if len(encoded.encode("utf-8")) > MAX_RESPONSE_BYTES:
            raise ValueError("worker response exceeds policy")
        sys.stdout.buffer.write(encoded.encode("utf-8"))
        return 0
    except BaseException as exc:
        finished = time.perf_counter_ns()
        error_code, error_stage = _classify_exception(exc)
        envelope = {
            "status": "failed",
            "worker_context_digest": _canonical_digest(request) if isinstance(locals().get("request"), dict) else None,
            "worker_pid": os.getpid(),
            "worker_parent_pid": os.getppid(),
            "worker_started_ns": started,
            "worker_finished_ns": finished,
            "diagnostic": {
                "error_code": error_code,
                "error_stage": error_stage,
                "error_class": type(exc).__name__,
            },
        }
        sys.stdout.buffer.write(json.dumps(
            envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8"))
        return 2


if __name__ == "__main__" and sys.argv[1:] == ["--child"]:
    raise SystemExit(_child_main())
