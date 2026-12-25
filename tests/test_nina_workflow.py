import hashlib
import pytest
from app.workflow_engine import WorkflowPlanError, validate_plan
from app.nina_workflow import run_nina_workflow



def _planner_response(response_id, output):
    return {
        "invocation_type": "real_llm",
        "response_id": response_id,
        "provider_response_id": response_id,
        "response_id_kind": "provider_native",
        "provider": "ollama",
        "model": "qwen-test",
        "prompt_digest": "a" * 64,
        "response_digest": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        "output": output,
    }


@pytest.mark.parametrize("tools,independent", [
    ([], False),
    (["llm_agent", "llm_agent"], False),
    (["llm_agent", 42], False),
    (["llm_agent"], "yes"),
])
def test_nina_plan_schema_rejects_invalid_tool_allowlist_or_mode(tools, independent):
    from app.workflow_contracts import build_nina_plan_schema
    with pytest.raises(ValueError):
        build_nina_plan_schema(tools, independent_only=independent)


def test_nina_plan_schema_is_strict_and_limits_dependencies_for_independent_nodes():
    from app.workflow_contracts import build_nina_plan_schema

    schema = build_nina_plan_schema(
        ["llm_agent", "safe_expression"], independent_only=True
    )
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    nodes = schema["properties"]["nodes"]
    assert nodes["minItems"] == 2
    assert nodes["maxItems"] == 4
    item = nodes["items"]
    assert item["additionalProperties"] is False
    assert item["required"] == ["id", "tool", "task", "needs"]
    assert item["properties"]["tool"]["enum"] == ["llm_agent", "safe_expression"]
    assert item["properties"]["needs"]["maxItems"] == 0


def test_worker_schema_encodes_array_and_text_size_bounds_for_all_providers():
    from app.workflow_contracts import (
        MAX_WORKER_FINDINGS,
        MAX_WORKER_TEXT_ITEMS,
        MAX_WORKER_FIELD_CHARS,
        NINA_WORKER_RESPONSE_SCHEMA,
    )

    props = NINA_WORKER_RESPONSE_SCHEMA["properties"]
    assert props["findings"]["maxItems"] == MAX_WORKER_FINDINGS
    finding = props["findings"]["items"]["properties"]
    assert finding["fact"]["minLength"] == 1
    assert finding["fact"]["maxLength"] == MAX_WORKER_FIELD_CHARS
    assert finding["risk"]["maxLength"] == MAX_WORKER_FIELD_CHARS
    for field in ("unknowns", "recommendations"):
        assert props[field]["maxItems"] == MAX_WORKER_TEXT_ITEMS
        assert props[field]["items"]["minLength"] == 1
        assert props[field]["items"]["maxLength"] == MAX_WORKER_FIELD_CHARS


def test_worker_response_contract_accepts_exact_structured_payload():
    from app.workflow_contracts import validate_worker_output

    payload = {
        "decision": "CONDITIONAL",
        "findings": [{
            "severity": "HIGH",
            "fact": "The certificate expires on 2027-01-15.",
            "risk": "The renewal window is short.",
        }],
        "unknowns": ["Whether automated renewal is enabled."],
        "recommendations": ["Verify renewal configuration."],
    }
    assert validate_worker_output(__import__("json").dumps(payload)) == payload


@pytest.mark.parametrize("raw", [
    '{"decision":"PASS","findings":[],"unknowns":[],"recommendations":[],"extra":true}',
    '{"decision":"PASS","decision":"FAIL","findings":[],"unknowns":[],"recommendations":[]}',
    '{"decision":"NOT_A_DECISION","findings":[],"unknowns":[],"recommendations":[]}',
    '{"decision":"PASS","findings":[{"severity":"INVALID","fact":"x","risk":"y"}],"unknowns":[],"recommendations":[]}',
    '{"decision":"PASS","findings":[],"unknowns":[42],"recommendations":[]}',
    '{"decision":NaN,"findings":[],"unknowns":[],"recommendations":[]}',
])
def test_worker_response_contract_rejects_malformed_or_ambiguous_payloads(raw):
    from app.workflow_contracts import validate_worker_output
    with pytest.raises(ValueError):
        validate_worker_output(raw)


def test_worker_response_contract_rejects_oversized_output():
    from app.workflow_contracts import MAX_WORKER_RESPONSE_BYTES, validate_worker_output
    raw = (
        '{"decision":"PASS","findings":[],"unknowns":[],"recommendations":["'
        + ("x" * MAX_WORKER_RESPONSE_BYTES)
        + '"]}'
    )
    with pytest.raises(ValueError, match="byte limit"):
        validate_worker_output(raw)


def test_worker_context_contains_full_workflow_contract_without_tenant_identifiers():
    from app.nina_workflow import build_worker_context
    from app.workflow_contracts import NINA_WORKER_RESPONSE_SCHEMA

    plan = [{
        "id": "tls_worker", "tool": "llm_agent",
        "task": "Assess certificate expiry", "needs": [],
    }]
    context = build_worker_context(
        goal="Assess six operational controls",
        allowed_tools=["llm_agent"],
        plan_snapshot=plan,
        provenance={"provider": "ollama", "model": "qwen", "response_id": "plan-1"},
        run_id="run-context-1",
    )
    assert context["workflow_goal"] == "Assess six operational controls"
    assert context["allowed_tools"] == ["llm_agent"]
    assert context["workflow_plan"] == plan
    assert context["run_id"] == "run-context-1"
    assert context["response_schema"] == NINA_WORKER_RESPONSE_SCHEMA
    assert context["output_contract"] == "ola.nina.worker-response/v1"
    assert "tenant_id" not in context
    assert "requester_id" not in context


def test_planner_receives_provider_neutral_strict_json_schema(monkeypatch):
    from app.nina_workflow import model_plan
    from app.workflow_contracts import build_nina_plan_schema

    calls = []

    def fake_llm(agent, goal, context):
        calls.append((agent, context))
        output = (
            '{"nodes":[{"id":"tls","tool":"llm_agent","task":"assess TLS",'
            '"needs":[]},{"id":"backup","tool":"llm_agent",'
            '"task":"assess backups","needs":[]}]}'
        )
        return _planner_response("planner-response-1", output)

    import sys
    from types import ModuleType
    runtime = ModuleType("app.agent_runtime")
    runtime._invoke_llm = fake_llm
    monkeypatch.setitem(sys.modules, "app.agent_runtime", runtime)
    nodes, _ = model_plan("Assess TLS and backups", ["llm_agent"], independent_only=True)

    assert len(nodes) == 2
    schema = calls[0][1]["response_schema"]
    assert schema == build_nina_plan_schema(["llm_agent"], independent_only=True)
    assert schema["properties"]["nodes"]["minItems"] == 2
    assert schema["properties"]["nodes"]["maxItems"] == 4
    assert schema["properties"]["nodes"]["items"]["properties"]["needs"]["maxItems"] == 0


@pytest.mark.parametrize(
    "configured,expected",
    [("ollama", "openai"), ("provider-typo", "provider-typo"), ("deterministic", None)],
)
def test_nina_rejects_invalid_or_mismatched_provider_before_worker_execution(
    monkeypatch, configured, expected
):
    from app.nina_workflow import run_nina_workflow
    from app.workflow_engine import validate_plan

    monkeypatch.setenv("OLA_LLM_PROVIDER", configured)
    nodes = validate_plan({"nodes": [
        {"id": "worker", "tool": "llm_agent", "task": "assess TLS", "needs": []},
    ]}, allowed_tools={"llm_agent"})
    writes = []
    with pytest.raises(WorkflowPlanError):
        run_nina_workflow(
            tenant_id="tenant",
            requester_id="requester",
            goal="assess TLS",
            allowed_tools=["llm_agent"],
            expected_provider=expected,
            append=lambda tenant, kind, payload: writes.append((kind, payload)) or {"id": "x"},
            planner=lambda _goal, _tools: (
                nodes, {"provider": "fixture", "model": "fixture", "response_id": "plan"},
            ),
        )
    assert writes == []


def test_end_to_end_workflow_service_records_every_step():
    nodes = validate_plan({"nodes": [
        {"id": "first", "tool": "safe_expression", "task": "2+3", "needs": []},
        {"id": "next", "tool": "local_mcp_tool_registry.sha256", "task": "hash", "needs": ["first"]},
    ]}, allowed_tools={"safe_expression", "local_mcp_tool_registry.sha256"})
    writes = []

    def append(tenant, kind, payload):
        writes.append((tenant, kind, payload))
        return {"id": str(len(writes))}

    def execute(node, dependencies):
        return str(len(dependencies))

    result = run_nina_workflow(tenant_id="tenantA", requester_id="u1", goal="test",
        allowed_tools=["safe_expression", "local_mcp_tool_registry.sha256"], append=append,
        planner=lambda goal, tools: (nodes, {"provider": "ollama", "model": "test", "response_id": "abc"}),
        executor=execute)
    assert result["status"] == "COMPLETED_UNVERIFIED"
    assert result["verified"] is False
    assert len(result["evidence_ids"]) == 6
    assert writes[0][1] == "workflow.planned"
    assert writes[-1][1] == "workflow.completed"
    assert all(item[0] == "tenantA" for item in writes)


def test_evidence_sink_error_never_reports_success():
    nodes = validate_plan({"nodes": [
        {"id": "a", "tool": "safe_expression", "task": "1+1", "needs": []}
    ]}, allowed_tools={"safe_expression"})
    with pytest.raises(RuntimeError, match="evidence write"):
        run_nina_workflow(tenant_id="t", requester_id="u", goal="g",
            allowed_tools=["safe_expression"],
            append=lambda *args: {"status": "fake"},
            planner=lambda g, tools: (nodes, {"provider": "ollama", "model": "test", "response_id": "abc"}),
            executor=lambda node, deps: "2")


def test_reject_unregistered_tool_before_planning():
    with pytest.raises(WorkflowPlanError):
        run_nina_workflow(tenant_id="t", requester_id="u", goal="g",
            allowed_tools=["shell"], append=lambda *args: None,
            planner=lambda *args: (_ for _ in ()).throw(AssertionError("called")))


def test_llm_agent_never_accepts_a_deterministic_stub(monkeypatch):
    import sys
    from types import ModuleType, SimpleNamespace
    from app.nina_workflow import execute_registered_node
    from app.process_boundary import ProcessBoundaryError
    from app.workflow_engine import WorkflowNode
    import app.nina_workflow as nina_workflow

    mod = ModuleType("app.agent_runtime")
    mod._invoke_llm = lambda *args: None
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)

    def fake_process(target, args, **kwargs):
        return SimpleNamespace(
            result=target(*args),
            worker_metadata={
                "pid": 30001, "parent_pid": 30000,
                "started_ns": 10, "finished_ns": 20,
                "process_started_ns": 5, "process_finished_ns": 25,
                "exit_code": 0,
                "execution_boundary": "process",
            },
        )

    monkeypatch.setattr(nina_workflow, "run_in_fresh_process", fake_process)
    with pytest.raises(ProcessBoundaryError, match="PROVIDER_RESPONSE_MISSING"):
        execute_registered_node(
            WorkflowNode("worker1", "llm_agent", "analysis", ()), {}
        )


def test_llm_agent_attaches_model_provenance(monkeypatch):
    import hashlib
    import sys
    from types import ModuleType, SimpleNamespace
    from app.nina_workflow import execute_registered_node
    from app.workflow_engine import WorkflowNode
    import app.nina_workflow as nina_workflow

    mod = ModuleType("app.agent_runtime")
    raw = (
        '{"decision":"CONDITIONAL","findings":[],"unknowns":[],'
        '"recommendations":["verify renewal"]}'
    )
    mod._invoke_llm = lambda *args: {
        "invocation_type": "real_llm",
        "response_id": "ollama:client:id42",
        "output": raw,
        "provider": "ollama",
        "model": "qwen",
        "prompt_digest": "a" * 64,
        "response_digest": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "response_id_kind": "client_correlation",
        "provider_response_id": None,
    }
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)

    def fake_process(target, args, **kwargs):
        return SimpleNamespace(
            result=target(*args),
            worker_metadata={
                "pid": 30001, "parent_pid": 30000,
                "started_ns": 10, "finished_ns": 20,
                "process_started_ns": 5, "process_finished_ns": 25,
                "exit_code": 0,
                "execution_boundary": "process",
            },
        )

    monkeypatch.setattr(nina_workflow, "run_in_fresh_process", fake_process)
    result = execute_registered_node(
        WorkflowNode("worker2", "llm_agent", "analysis", ()), {}
    )
    assert result["output"] == raw
    assert result["provider"] == "ollama"
    assert result["model"] == "qwen"
    assert result["response_id"] == "ollama:client:id42"
    assert result["response_digest"] == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert result["response_id_kind"] == "client_correlation"
    assert result["provider_response_id"] is None
    assert result["_worker"]["pid"] == 30001


def test_planner_requires_real_model_and_json(monkeypatch):
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan
    mod = ModuleType("app.agent_runtime")
    mod._invoke_llm = lambda *args: None
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    with pytest.raises(WorkflowPlanError, match="real LLM"):
        model_plan("plan", ["llm_agent"])
    mod._invoke_llm = lambda *args: _planner_response("id", "not-json")
    with pytest.raises(WorkflowPlanError, match="strict JSON"):
        model_plan("plan", ["llm_agent"])


def test_planner_rejects_duplicate_keys_and_non_finite_json_before_execution(monkeypatch):
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan

    mod = ModuleType("app.agent_runtime")
    malformed = (
        '{"nodes":[{"id":"worker","tool":"llm_agent","task":"analyse","needs":[]}],'
        '"nodes":[]}'
    )
    mod._invoke_llm = lambda *args: _planner_response("duplicate-plan", malformed)
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    with pytest.raises(WorkflowPlanError, match="strict JSON"):
        model_plan("plan", ["llm_agent"])


def test_planner_makes_real_model_plan_with_provenance(monkeypatch):
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan
    mod = ModuleType("app.agent_runtime")
    mod._invoke_llm = lambda *args: _planner_response(
        "id",
        '{"nodes":[{"id":"worker","tool":"llm_agent","task":"analyse","needs":[]}]}',
    )
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    nodes, provenance = model_plan("plan", ["llm_agent"])
    assert nodes[0].id == "worker"
    assert provenance["response_id"] == "id"



def test_live_ollama_planner_uses_shared_json_schema_and_sufficient_token_budget(monkeypatch):
    """Planner schema comes from the shared contract, not the Ollama adapter."""
    import httpx
    from app.agent_runtime import _invoke_llm
    from app.workflow_contracts import build_nina_plan_schema

    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLA_LLM_MODE", "required")
    monkeypatch.setenv("OLA_LLM_MODEL", "qwen2.5:3b")
    monkeypatch.setenv("OLA_OLLAMA_NUM_PREDICT", "64")
    schema = build_nina_plan_schema(["llm_agent"], independent_only=True)
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "message": {
                    "content": (
                        '{"nodes":[{"id":"tls","tool":"llm_agent",'
                        '"task":"assess TLS","needs":[]},'
                        '{"id":"backup","tool":"llm_agent",'
                        '"task":"assess backups","needs":[]}]}'
                    )
                },
                "done": True,
            }

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setattr(httpx, "post", fake_post)
    response = _invoke_llm(
        "nina_dag_planner",
        "Review resilience",
        {
            "contract": "strict DAG JSON",
            "allowed_tools": ["llm_agent"],
            "independent_only": True,
            "response_schema": schema,
        },
    )
    assert response["invocation_type"] == "real_llm"
    assert len(calls) == 1
    assert calls[0][1]["json"]["format"] == schema
    assert calls[0][1]["json"]["options"]["num_predict"] >= 256


def test_planner_replans_rejected_dependency_but_never_executes_it(monkeypatch):
    """A malformed model DAG is rejected; only a second valid model plan runs."""
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan
    mod = ModuleType("app.agent_runtime")
    requests = []

    def fake_llm(agent, task, context):
        requests.append(context)
        invalid = '{"nodes":[{"id":"analyst","tool":"llm_agent","task":"check TLS","needs":["missing"]}]}'
        valid = ('{"nodes":[{"id":"analyst","tool":"llm_agent",'
                 '"task":"check TLS","needs":[]},{"id":"auditor","tool":"llm_agent",'
                 '"task":"check backups","needs":[]}]}')
        output = invalid if len(requests) == 1 else valid
        return _planner_response(f"planner-{len(requests)}", output)

    mod._invoke_llm = fake_llm
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    nodes, provenance = model_plan("Check two independent risks", ["llm_agent"])
    assert len(nodes) == 2
    assert len(requests) == 2
    assert "revision" not in requests[0]
    assert '"needs":[]' in requests[0]["contract"]
    assert "predecessor_id" not in requests[0]["contract"]
    assert "unknown dependency" in requests[1]["revision"]
    assert provenance["response_id"] == "planner-2"
    assert provenance["attempts"] == 2


def test_planner_exhaustion_blocks_without_static_fallback(monkeypatch):
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan
    mod = ModuleType("app.agent_runtime")
    calls = []

    def bad_llm(agent, task, context):
        calls.append(context)
        output = '{"nodes":[{"id":"analyst","tool":"llm_agent","task":"x","needs":["unknown"]}]}'
        return _planner_response(f"bad-{len(calls)}", output)

    mod._invoke_llm = bad_llm
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    with pytest.raises(WorkflowPlanError, match="after 3 attempts"):
        model_plan("Check", ["llm_agent"])
    assert len(calls) == 3



def test_independent_goal_requires_model_chosen_parallel_nodes(monkeypatch):
    import sys
    from types import ModuleType
    from app.nina_workflow import model_plan
    mod = ModuleType("app.agent_runtime")
    requests = []

    def fake_planner(agent, goal, context):
        requests.append(context)
        invalid = ('{"nodes":[{"id":"first","tool":"llm_agent",'
                   '"task":"TLS risk","needs":["missing"]}]}')
        valid = ('{"nodes":[{"id":"tls","tool":"llm_agent","task":"TLS",'
                 '"needs":[]},{"id":"backups","tool":"llm_agent",'
                 '"task":"backup recovery","needs":[]}]}')
        output = invalid if len(requests) == 1 else valid
        return _planner_response(f"plan-{len(requests)}", output)

    mod._invoke_llm = fake_planner
    monkeypatch.setitem(sys.modules, "app.agent_runtime", mod)
    nodes, provenance = model_plan("Two independent issues", ["llm_agent"],
                                   independent_only=True)
    assert [node.id for node in nodes] == ["tls", "backups"]
    assert all(not node.needs for node in nodes)
    assert len(requests) == 2 and all(req["independent_only"] is True for req in requests)
    assert provenance["attempts"] == 2
    assert provenance["response_id"] == "plan-2"
