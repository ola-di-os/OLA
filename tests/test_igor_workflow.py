import hashlib
import json

from app.hashchain import canonical_json, compute_record_hash, compute_record_hash_v2, sealed_payload_json, EVIDENCE_META_KEY
from app.igor_workflow import verify_dag_records
from app.workflow_engine import WorkflowEngine, validate_plan


def proof():
    events = []
    nodes = validate_plan({"nodes": [
        {"id": "alpha", "tool": "llm_agent", "task": "one", "needs": []},
        {"id": "beta", "tool": "llm_agent", "task": "two", "needs": []},
        {"id": "join", "tool": "safe_expression", "task": "2+2", "needs": ["alpha", "beta"]},
    ]}, allowed_tools={"llm_agent", "safe_expression"})
    def execute(node, deps):
        if node.tool == "llm_agent":
            parsed = {
                "decision": "PASS",
                "findings": [],
                "unknowns": [],
                "recommendations": [],
            }
            raw = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
            return {
                "output": raw,
                "parsed_output": parsed,
                "provider": "ollama",
                "model": "qwen",
                "response_id": f"ollama:client:{node.id}",
                "provider_response_id": None,
                "response_id_kind": "client_correlation",
                "prompt_digest": "a" * 64,
                "response_digest": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            }
        return "4"
    WorkflowEngine(max_workers=2).run(nodes, execute,
        lambda event: events.append({**event, "requester_id": "person1",
                                     "planner": {"response_id": "p1"}, "commit": "expected",
                                     "expected_provider": None}),
        run_id="run1")
    return rehash(events)


def rehash(events):
    records = []
    prev = "0" * 64
    for seq, event in enumerate(events):
        event = dict(event)
        event.pop(EVIDENCE_META_KEY, None)
        producer = "tenant_api" if event["event"] == "customer.proof" else "ola_runtime"
        raw = sealed_payload_json(event["event"], event, producer=producer)
        current = compute_record_hash_v2("tenant", seq, prev, event["event"], producer, raw)
        records.append({"tenant_id": "tenant", "seq": seq, "prev_hash": prev,
                        "record_hash": current, "record_type": event["event"], "payload_json": raw})
        prev = current
    return records


def check(records, **kwargs):
    return verify_dag_records(records, tenant_id="tenant", run_id="run1",
                              expected_commit="expected", **kwargs)



def process_proof():
    import os
    events = []
    coordinator_pid = os.getpid()
    nodes = validate_plan({"nodes": [
        {"id": f"worker-{index}", "tool": "llm_agent",
         "task": f"independent task {index}", "needs": []}
        for index in range(6)
    ]}, allowed_tools={"llm_agent"})

    def execute(node, _dependencies):
        index = int(node.id.rsplit("-", 1)[1])
        started = 2_000_000 + index * 10
        parsed = {
            "decision": "PASS", "findings": [],
            "unknowns": [], "recommendations": [],
        }
        raw = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
        return {
            "output": raw,
            "parsed_output": parsed,
            "provider": "ollama",
            "model": "qwen-test",
            "response_id": f"ollama:client:response-{index}",
            "provider_response_id": None,
            "response_id_kind": "client_correlation",
            "prompt_digest": "a" * 64,
            "response_digest": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "_worker": {
                "pid": 30001 + index,
                "parent_pid": coordinator_pid,
                "started_ns": started,
                "finished_ns": started + 100,
                "process_started_ns": 1_000_000,
                "process_finished_ns": 3_000_000,
                "exit_code": 0,
                "execution_boundary": "process",
            },
        }

    WorkflowEngine(max_workers=6).run(
        nodes, execute,
        lambda event: events.append({
            **event, "requester_id": "requester",
            "planner": {"response_id": "plan"},
            "commit": "expected", "coordinator_pid": coordinator_pid,
            "expected_provider": "ollama",
        }),
        run_id="process-run",
    )
    return process_rehash(events), coordinator_pid


def process_rehash(events):
    records = []
    prev = "0" * 64
    for seq, event in enumerate(events):
        event = dict(event)
        event.pop(EVIDENCE_META_KEY, None)
        raw = sealed_payload_json(event["event"], event, producer="ola_runtime")
        current = compute_record_hash_v2(
            "tenant", seq, prev, event["event"], "ola_runtime", raw
        )
        records.append({
            "tenant_id": "tenant", "seq": seq, "prev_hash": prev,
            "record_hash": current, "record_type": event["event"],
            "payload_json": raw,
        })
        prev = current
    return records


def test_igor_requires_six_distinct_worker_pids_and_full_process_overlap():
    evidence, _coordinator = process_proof()
    report = verify_dag_records(
        evidence, tenant_id="tenant", run_id="process-run",
        expected_commit="expected", expected_provider="ollama",
        require_overlap=True, require_process_isolation=True,
        expected_worker_count=6, require_all_processes_overlap=True,
    )
    assert report["status"] == "VERIFIED", report
    assert report["worker_count"] == 6
    assert len(set(report["worker_pids"].values())) == 6
    assert report["process_overlap_ns"] > 0
    assert report["overlap_ns"] > 0


def test_igor_blocks_duplicate_or_wrong_parent_worker_pid_after_chain_rehash():
    import json
    evidence, coordinator_pid = process_proof()
    events = [json.loads(row["payload_json"]) for row in evidence]
    completed = [event for event in events if event["event"] == "task.completed"]
    completed[1]["worker_pid"] = completed[0]["worker_pid"]
    forged = process_rehash(events)
    report = verify_dag_records(
        forged, tenant_id="tenant", run_id="process-run",
        expected_commit="expected", expected_provider="ollama",
        require_process_isolation=True, expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"

    events = [json.loads(row["payload_json"]) for row in evidence]
    completed = [event for event in events if event["event"] == "task.completed"]
    completed[0]["worker_parent_pid"] = coordinator_pid + 1
    forged = process_rehash(events)
    report = verify_dag_records(
        forged, tenant_id="tenant", run_id="process-run",
        expected_commit="expected", require_process_isolation=True,
        expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"


def test_igor_binds_provider_to_immutable_workflow_policy():
    import json
    evidence, _coordinator = process_proof()

    events = [json.loads(row["payload_json"]) for row in evidence]
    completed = next(event for event in events if event["event"] == "task.completed")
    completed["output"]["provider"] = "openai"
    from app.workflow_engine import _digest
    completed["output_digest"] = _digest(completed["output"])
    report = verify_dag_records(
        process_rehash(events), tenant_id="tenant", run_id="process-run",
        expected_commit="expected", require_process_isolation=True,
        expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"
    assert "provider" in report["reason"].lower()

    events = [json.loads(row["payload_json"]) for row in evidence]
    for event in events:
        event["expected_provider"] = "openai"
    report = verify_dag_records(
        process_rehash(events), tenant_id="tenant", run_id="process-run",
        expected_commit="expected", require_process_isolation=True,
        expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"
    assert "provider" in report["reason"].lower()


def test_igor_recomputes_response_digest_even_after_outer_chain_is_rehashed():
    events = [json.loads(row["payload_json"]) for row in process_proof()[0]]
    completed = next(event for event in events if event["event"] == "task.completed")
    completed["output"]["output"] += " "
    from app.workflow_engine import _digest
    completed["output_digest"] = _digest(completed["output"])
    forged = process_rehash(events)
    report = verify_dag_records(
        forged,
        tenant_id="tenant",
        run_id="process-run",
        expected_commit="expected",
        expected_provider="ollama",
        require_process_isolation=True,
        expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"
    assert "response digest" in report["reason"].lower()


def test_igor_rejects_raw_and_parsed_response_disagreement_after_rehash():
    events = [json.loads(row["payload_json"]) for row in process_proof()[0]]
    completed = next(event for event in events if event["event"] == "task.completed")
    completed["output"]["parsed_output"]["decision"] = "FAIL"
    from app.workflow_engine import _digest
    completed["output_digest"] = _digest(completed["output"])
    forged = process_rehash(events)
    report = verify_dag_records(
        forged,
        tenant_id="tenant",
        run_id="process-run",
        expected_commit="expected",
        expected_provider="ollama",
        require_process_isolation=True,
        expected_worker_count=6,
    )
    assert report["status"] == "BLOCK"
    assert "parsed worker output" in report["reason"].lower()


def test_fresh_igor_verifier_runs_in_a_distinct_os_process():
    import os
    from app.igor_workflow import verify_dag_records_fresh

    evidence, _coordinator = process_proof()
    report = verify_dag_records_fresh(
        evidence, tenant_id="tenant", run_id="process-run",
        expected_commit="expected", expected_provider="ollama",
        require_overlap=True, require_process_isolation=True,
        expected_worker_count=6, require_all_processes_overlap=True,
    )
    assert report["status"] == "VERIFIED", report
    assert report["independent_verifier_pid"] != os.getpid()
    assert report["independent_verifier_parent_pid"] == os.getpid()

def test_standalone_verifier_recomputes_full_trace():
    report = check(proof())
    assert report["status"] == "VERIFIED", report
    assert report["verified_nodes"] == 3
    assert report["report_digest"]


def test_igor_binds_model_generated_dag_to_raw_planner_response():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in proof()]
    plan_event = events[0]
    plan_output = json.dumps(
        {"nodes": plan_event["nodes"]},
        sort_keys=True,
        separators=(",", ":"),
    )
    planner = {
        "provider": "ollama",
        "model": "qwen-test",
        "invocation_type": "real_llm",
        "response_id": "ollama:client:planner-1",
        "provider_response_id": None,
        "response_id_kind": "client_correlation",
        "prompt_digest": "a" * 64,
        "response_digest": hashlib.sha256(plan_output.encode("utf-8")).hexdigest(),
        "attempts": 1,
    }
    for event in events:
        event["planner"] = planner
    events[0]["planner_output"] = plan_output

    records = rehash(events)
    report = check(records)
    assert report["status"] == "VERIFIED", report

    events[0]["planner_output"] = plan_output.replace('"alpha"', '"tampered-alpha"')
    tampered_records = rehash(events)
    tampered = check(tampered_records)
    assert tampered["status"] == "BLOCK"
    assert "planner response digest" in tampered["reason"].lower()


def test_tamper_breaks_chain_even_when_execution_claims_success():
    evidence = proof()
    evidence[2]["payload_json"] = "{}"
    assert check(evidence)["status"] == "BLOCK"


def test_missing_terminal_is_blocked():
    evidence = proof()[:-1]
    assert check(evidence)["status"] == "BLOCK"


def test_fake_timing_rejected_even_after_rehash():
    events = [json.loads(row["payload_json"]) for row in proof()]
    for event in events:
        if event["event"] == "task.completed":
            event["worker_finished_ns"] = event["worker_started_ns"]
    assert check(rehash(events))["status"] == "BLOCK"


def test_wrong_commit_and_missing_run_block():
    assert verify_dag_records(proof(), tenant_id="tenant", run_id="run1",
                              expected_commit="wrong")["status"] == "BLOCK"
    assert verify_dag_records(proof(), tenant_id="tenant", run_id="other")["status"] == "UNKNOWN"


def test_missing_node_or_duplicate_response_rejected():
    events = [json.loads(row["payload_json"]) for row in proof()]
    values = [e for e in events if e["event"] == "task.completed" and isinstance(e["output"], dict)]
    values[1]["output"]["response_id"] = values[0]["output"]["response_id"]
    from app.workflow_engine import _digest
    values[1]["output_digest"] = _digest(values[1]["output"])
    assert check(rehash(events))["status"] == "BLOCK"

def test_customer_evidence_with_matching_run_id_does_not_poison_dag_verification():
    # The full tenant chain includes customer evidence, but only trusted
    # workflow/task record types belong to the NINA execution trace.
    events = [json.loads(row["payload_json"]) for row in proof()]
    events.insert(-1, {"event": "customer.proof", "run_id": "run1",
                       "note": "unrelated user evidence"})
    report = check(rehash(events))
    assert report["status"] == "VERIFIED", report
    assert report["evidence_count"] == len(events) - 1


def test_unexpected_internal_workflow_event_remains_blocked():
    events = [json.loads(row["payload_json"]) for row in proof()]
    events.insert(-1, {"event": "workflow.unexpected", "run_id": "run1",
                       "requester_id": "person1", "planner": {"response_id": "p1"},
                       "commit": "expected"})
    assert check(rehash(events))["status"] == "BLOCK"


def test_v1_forged_customer_trace_never_promotes_to_trusted_workflow():
    legacy = []
    prev = "0" * 64
    for seq, row in enumerate(proof()):
        payload = json.loads(row["payload_json"])
        payload.pop(EVIDENCE_META_KEY)
        raw = canonical_json(payload)
        digest = compute_record_hash("tenant", seq, prev, raw)
        legacy.append({**row, "seq": seq, "prev_hash": prev,
                       "record_hash": digest, "payload_json": raw})
        prev = digest
    assert check(legacy)["status"] == "BLOCK"


def test_v2_type_tamper_is_detected_even_when_hash_is_unchanged():
    from app.hashchain import verify_chain
    forged = proof()
    forged[0]["record_type"] = "customer.proof"
    assert verify_chain(forged) == (False, "record type or producer binding mismatch")
    assert check(forged)["status"] == "BLOCK"
