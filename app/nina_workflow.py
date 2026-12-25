"""Feature-gated NINA planning and isolated worker execution.

The coordinator validates the plan and owns all evidence writes. Each LLM
worker runs once in its own OS process. Provider concurrency is bounded by OS
file locks that are automatically released when a worker process exits.
"""
import hashlib
import json
import os
import uuid

from .process_boundary import (
    ProcessBoundaryError,
    create_provider_slot_pool,
    run_in_fresh_process,
)
from .workflow_contracts import (
    NINA_WORKER_RESPONSE_SCHEMA,
    build_nina_plan_schema,
    strict_json_loads,
    validate_worker_output,
)
from .workflow_engine import WorkflowEngine, WorkflowPlanError, validate_plan


def model_plan(goal, tools, *, independent_only=False):
    from .agent_runtime import _invoke_llm

    if not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
        raise WorkflowPlanError("invalid goal")
    contract = (
        'Respond with ONLY JSON: {"nodes":[{"id":"short_unique_id",'
        '"tool":"one_allowed_tool","task":"bounded instruction",'
        '"needs":[]}]}. Generate 1 to 16 useful nodes. '
        'Use dependencies only when needed and parallel independent work. '
        'Every needs entry MUST match an actual id of another node in the '
        'same plan; for independent nodes use needs:[]. '
        'No code fences, no prose. Never request tools outside allowed_tools.'
    )
    if independent_only:
        contract += (
            " The user needs independent work only: create TWO to FOUR "
            "independent llm_agent nodes with needs:[] for every node. "
            "Choose the node identities and the substantive tasks yourself. "
            "Do not create imaginary dependencies or extra joins."
        )
    try:
        plan_schema = build_nina_plan_schema(
            list(tools), independent_only=independent_only
        )
    except (TypeError, ValueError) as exc:
        raise WorkflowPlanError("planner schema configuration is invalid") from exc
    rejection = None
    for attempt in range(1, 4):
        context = {
            "contract": contract,
            "allowed_tools": list(tools),
            "response_schema": plan_schema,
        }
        if independent_only:
            context["independent_only"] = True
        if rejection:
            context["revision"] = (
                f"Previous plan rejected: {rejection}. Generate a new plan with "
                "all needs referencing defined node ids (or [] for independent "
                "work), exact required fields, and only allowlisted tools."
            )
        try:
            response = _invoke_llm("nina_dag_planner", goal, context)
        except Exception as exc:
            raise WorkflowPlanError(f"planner failed: {type(exc).__name__}") from exc
        if not isinstance(response, dict) or response.get("invocation_type") != "real_llm":
            raise WorkflowPlanError("real LLM planning and response provenance required")
        provider = response.get("provider")
        model = response.get("model")
        response_id = response.get("response_id")
        provider_response_id = response.get("provider_response_id")
        response_id_kind = response.get("response_id_kind")
        prompt_digest = response.get("prompt_digest")
        response_digest = response.get("response_digest")
        raw_output = response.get("output")
        def valid_digest(value):
            return (
                isinstance(value, str) and len(value) == 64
                and all(char in "0123456789abcdef" for char in value)
            )
        valid_response_id_source = (
            response_id_kind == "provider_native"
            and isinstance(provider_response_id, str)
            and provider_response_id
            and provider_response_id == response_id
        ) or (
            provider == "ollama"
            and response_id_kind == "client_correlation"
            and provider_response_id is None
            and isinstance(response_id, str)
            and response_id.startswith("ollama:client:")
        )
        if (provider not in {"openai", "ollama"}
                or not isinstance(model, str) or not model.strip()
                or not isinstance(response_id, str) or not response_id
                or not valid_digest(prompt_digest)
                or not isinstance(raw_output, str)
                or len(raw_output.encode("utf-8")) > 32768
                or not valid_digest(response_digest)
                or hashlib.sha256(raw_output.encode("utf-8")).hexdigest() != response_digest
                or not valid_response_id_source):
            raise WorkflowPlanError("planner response provenance or content digest invalid")
        try:
            data = strict_json_loads(raw_output)
        except (ValueError, TypeError):
            rejection = "planner output is not strict JSON"
            continue
        try:
            nodes = validate_plan(data, allowed_tools=set(tools))
            if independent_only and (not 2 <= len(nodes) <= 4
                                     or any(node.needs or node.tool != "llm_agent"
                                            for node in nodes)):
                raise WorkflowPlanError("independent plan must have 2-4 root LLM nodes")
        except WorkflowPlanError as exc:
            rejection = str(exc)
            continue
        return nodes, {
            "provider": provider,
            "model": model,
            "invocation_type": "real_llm",
            "response_id": response_id,
            "provider_response_id": provider_response_id,
            "response_id_kind": response_id_kind,
            "prompt_digest": prompt_digest,
            "response_digest": response_digest,
            "output": raw_output,
            "attempts": attempt,
        }
    raise WorkflowPlanError(f"planner output invalid after 3 attempts: {rejection}")


def _invoke_llm_worker(agent, task, context):
    """Spawn target: invoke one provider request and validate it in the child."""
    from .agent_runtime import _invoke_llm

    response = _invoke_llm(agent, task, context)
    prompt_digest = response.get("prompt_digest") if isinstance(response, dict) else None
    response_digest = response.get("response_digest") if isinstance(response, dict) else None
    response_id = response.get("response_id") if isinstance(response, dict) else None
    response_id_kind = response.get("response_id_kind") if isinstance(response, dict) else None
    provider_response_id = response.get("provider_response_id") if isinstance(response, dict) else None
    valid_digest = lambda value: (
        isinstance(value, str) and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )
    valid_id_source = (
        response_id_kind == "provider_native" and provider_response_id == response_id
    ) or (
        response_id_kind == "client_correlation"
        and response.get("provider") == "ollama"
        and provider_response_id is None
        and isinstance(response_id, str)
        and response_id.startswith("ollama:client:")
    )
    raw_output = response.get("output") if isinstance(response, dict) else None
    raw_output_digest = (
        hashlib.sha256(raw_output.encode("utf-8")).hexdigest()
        if isinstance(raw_output, str) else None
    )
    if (not response or response.get("invocation_type") != "real_llm"
            or not isinstance(response_id, str) or not response_id
            or not response.get("output")
            or not valid_digest(prompt_digest)
            or not valid_digest(response_digest)
            or response_digest != raw_output_digest
            or not valid_id_source):
        raise ProcessBoundaryError(
            "PROVIDER_RESPONSE_MISSING",
            error_type="ProviderResponseMissing",
            retryable=False,
        )
    try:
        parsed = validate_worker_output(raw_output)
    except (TypeError, ValueError):
        raise ProcessBoundaryError(
            "MODEL_OUTPUT_INVALID",
            error_type="WorkerResponseValidationError",
            retryable=False,
        ) from None
    return {
        "output": response["output"],
        "parsed_output": parsed,
        "provider": response["provider"],
        "model": response["model"],
        "response_id": response["response_id"],
        "prompt_digest": prompt_digest,
        "response_digest": response_digest,
        "response_id_kind": response_id_kind,
        "provider_response_id": provider_response_id,
    }


def _bounded_integer_env(name, default, minimum, maximum):
    raw = os.getenv(name, str(default))
    if not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal():
        raise WorkflowPlanError(f"{name} must be an integer")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise WorkflowPlanError(f"{name} is outside policy")
    return value


def execute_registered_node(node, deps, *, worker_context=None,
                            slot_pool=None, worker_timeout_seconds=300):
    if node.tool == "safe_expression":
        from .agent_runtime import _safe_expression
        return _safe_expression(node.task)
    if node.tool == "local_mcp_tool_registry.sha256":
        from .agent_runtime import _mcp_tool_call
        value = json.dumps(deps, sort_keys=True) if deps else node.task
        return _mcp_tool_call("sha256", {"value": value})
    if node.tool == "llm_agent":
        context = dict(worker_context or {})
        context.update({
            "worker_id": node.id,
            "assigned_task": node.task,
            "dependency_results": deps,
            "response_schema": NINA_WORKER_RESPONSE_SCHEMA,
        })
        result = run_in_fresh_process(
            _invoke_llm_worker,
            (node.id, node.task, context),
            timeout_seconds=worker_timeout_seconds,
            slot_pool=slot_pool,
        )
        response = result.result
        # The child has validated the schema; the coordinator checks it again
        # before the output enters the evidence chain.
        parsed = validate_worker_output(response.get("parsed_output"))
        parsed_from_raw = validate_worker_output(response.get("output"))
        if parsed_from_raw != parsed:
            raise WorkflowPlanError("worker parsed output does not match raw response")
        return {
            "output": response["output"],
            "parsed_output": parsed,
            "provider": response["provider"],
            "model": response["model"],
            "response_id": response["response_id"],
            "prompt_digest": response["prompt_digest"],
            "response_digest": response["response_digest"],
            "response_id_kind": response["response_id_kind"],
            "provider_response_id": response["provider_response_id"],
            "_worker": result.worker_metadata,
        }
    raise WorkflowPlanError("tool not permitted by workflow executor")


def build_worker_context(*, goal, allowed_tools, plan_snapshot, provenance, run_id=None):
    """Build the complete model-visible task context without tenant identity data."""
    context = {
        "workflow_goal": goal,
        "allowed_tools": list(allowed_tools),
        "workflow_plan": plan_snapshot,
        "planner_provenance": {
            "provider": provenance.get("provider"),
            "model": provenance.get("model"),
        },
        "output_contract": "ola.nina.worker-response/v1",
        "response_schema": NINA_WORKER_RESPONSE_SCHEMA,
    }
    if run_id is not None:
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id must be a non-empty string")
        context["run_id"] = run_id
    return context


def run_nina_workflow(*, tenant_id, requester_id, goal, allowed_tools, append,
                      planner=model_plan, executor=execute_registered_node,
                      fetch_records=None, require_overlap=False,
                      expected_provider=None, required_worker_count=None,
                      require_all_processes_overlap=False):
    # The route checks NINA policy before calling this service. Defence in depth.
    supported = {"safe_expression", "local_mcp_tool_registry.sha256", "llm_agent"}
    if not set(allowed_tools) <= supported:
        raise WorkflowPlanError("unregistered workflow tool")
    nodes, provenance = planner(goal, tuple(allowed_tools))
    nodes = validate_plan({"nodes": [
        {"id": n.id, "tool": n.tool, "task": n.task, "needs": list(n.needs)}
        for n in nodes]}, allowed_tools=set(allowed_tools))
    evidence_ids = []
    plan_snapshot = [
        {"id": n.id, "tool": n.tool, "task": n.task, "needs": list(n.needs)}
        for n in nodes
    ]
    run_id = str(uuid.uuid4())
    worker_context = build_worker_context(
        goal=goal,
        allowed_tools=allowed_tools,
        plan_snapshot=plan_snapshot,
        provenance=provenance,
        run_id=run_id,
    )

    process_isolated = executor is execute_registered_node
    has_llm_workers = any(node.tool == "llm_agent" for node in nodes)
    provider_policy = expected_provider
    configured_provider = os.getenv("OLA_LLM_PROVIDER", "").strip().lower()
    if process_isolated and has_llm_workers:
        if configured_provider not in {"openai", "ollama"}:
            raise WorkflowPlanError("configured provider is outside the local provider allowlist")
        if provider_policy is None:
            provider_policy = configured_provider
        elif provider_policy != configured_provider:
            raise WorkflowPlanError("expected provider does not match the configured provider")
    if provider_policy is not None and provider_policy not in {"openai", "ollama"}:
        raise WorkflowPlanError("expected provider is outside the configured provider allowlist")
    slot_pool = None
    if process_isolated and any(node.tool == "llm_agent" for node in nodes):
        provider_slots = _bounded_integer_env(
            "OLA_LLM_MAX_CONCURRENT_REQUESTS", 2, 1, 6
        )
        slot_pool = create_provider_slot_pool(provider_slots, shared=True)
        worker_timeout = _bounded_integer_env(
            "OLA_NINA_WORKER_TIMEOUT", 900, 1, 900
        )
        workflow_deadline = _bounded_integer_env(
            "OLA_NINA_WORKFLOW_DEADLINE", 900, 1, 3600
        )

        def run_node(node, deps):
            return executor(
                node, deps, worker_context=worker_context,
                slot_pool=slot_pool,
                worker_timeout_seconds=worker_timeout,
            )
    else:
        workflow_deadline = _bounded_integer_env(
            "OLA_NINA_WORKFLOW_DEADLINE", 300, 1, 3600
        )
        run_node = executor

    coordinator_pid = os.getpid()
    public_provenance = {
        key: value for key, value in provenance.items() if key != "output"
    }

    def record(event):
        payload = {
            **event,
            "requester_id": requester_id,
            "planner": public_provenance,
            "commit": os.getenv("OLA_RUNTIME_COMMIT", "UNKNOWN"),
            "coordinator_pid": coordinator_pid,
            "expected_provider": provider_policy,
        }
        if event["event"] == "workflow.planned" and isinstance(provenance.get("output"), str):
            payload["planner_output"] = provenance["output"]
        saved = append(tenant_id, event["event"], payload)
        if not isinstance(saved, dict) or not saved.get("id"):
            raise RuntimeError("evidence write was not confirmed")
        evidence_ids.append(saved["id"])

    try:
        result = WorkflowEngine(
            max_workers=min(8, max(1, len(nodes))),
            deadline_seconds=workflow_deadline,
        ).run(nodes, run_node, record, run_id=run_id)
    finally:
        if slot_pool is not None:
            slot_pool.cleanup()

    from .igor_workflow import verify_dag_records_fresh
    igor = {"status": "UNKNOWN", "reason": "independent evidence reader not configured"}
    if fetch_records is not None:
        igor = verify_dag_records_fresh(
            fetch_records(tenant_id),
            tenant_id=tenant_id,
            run_id=result["run_id"],
            expected_commit=os.getenv("OLA_RUNTIME_COMMIT") or None,
            require_overlap=require_overlap,
            expected_provider=expected_provider,
            require_process_isolation=process_isolated,
            expected_worker_count=required_worker_count,
            require_all_processes_overlap=require_all_processes_overlap,
        )
    final_status = result["status"] if igor["status"] in ("VERIFIED", "UNKNOWN") else "BLOCK"
    if process_isolated and igor["status"] != "VERIFIED":
        final_status = "BLOCK"
    return {
        **result,
        "status": final_status,
        "tenant_id": tenant_id,
        "planner": public_provenance,
        "evidence_ids": evidence_ids,
        "igor": igor,
        "human_gate": "NOT_APPROVED",
        "verified": False,
    }
