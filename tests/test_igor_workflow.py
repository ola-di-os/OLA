import json

from app.hashchain import canonical_json, compute_record_hash, compute_record_hash_v2, sealed_payload_json, EVIDENCE_META_KEY
from app.igor_workflow import verify_dag_records, _hash
from app.workflow_engine import WorkflowEngine, validate_plan
import threading


def proof():
    events = []
    nodes = validate_plan({"nodes": [
        {"id": "alpha", "tool": "llm_agent", "task": "one", "needs": []},
        {"id": "beta", "tool": "llm_agent", "task": "two", "needs": []},
        {"id": "join", "tool": "safe_expression", "task": "2+2", "needs": ["alpha", "beta"]},
    ]}, allowed_tools={"llm_agent", "safe_expression"})
    barrier = threading.Barrier(2, timeout=2)

    def execute(node, deps):
        if node.tool == "llm_agent":
            import hashlib
            barrier.wait()
            route_config = {
                "schema": "ola.model-routes/v1",
                "agent": node.id,
                "provider": "ollama",
                "model": "qwen",
                "model_digest": None,
                "timeout_seconds": 120,
                "num_predict": 64,
                "num_ctx": 2048,
                "endpoint": {
                    "scheme": "http", "host": "127.0.0.1",
                    "port": 11434, "path": "",
                },
                "endpoint_policy": {
                    "kind": "ollama-loopback-or-https-allowlist",
                    "allowed_hosts": [],
                },
            }
            route_digest = hashlib.sha256(json.dumps(
                route_config, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")).hexdigest()
            raw_output = node.id
            return {
                "output": node.id,
                "raw_output": raw_output,
                "provider": "ollama", "model": "qwen", "served_model": "qwen",
                "response_id": node.id,
                "route_id": f"ollama:qwen:{node.id}",
                "route_config": route_config,
                "route_config_digest": route_digest,
                "raw_output_sha256": hashlib.sha256(raw_output.encode()).hexdigest(),
                "response_schema_id": None,
            }
        return "4"

    worker_context = {
        "tenant_id": "tenant",
        "requester_id": "person1",
        "workflow_goal": "independent process verification fixture",
        "allowed_tools": ["llm_agent", "safe_expression"],
        "source_commit": "expected",
        "planner_provenance": {"response_id": "p1"},
        "structured_output": True,
        "mission_plan": [
            {"id": node.id, "tool": node.tool, "task": node.task, "needs": list(node.needs)}
            for node in nodes
        ],
        "mission_node_count": len(nodes),
    }

    def record(event):
        payload = {**event, "requester_id": "person1",
                   "planner": {"response_id": "p1"}, "commit": "expected"}
        if event["event"] == "workflow.planned":
            payload["worker_context"] = worker_context
            payload["worker_context_digest"] = _hash(worker_context)
        events.append(payload)

    WorkflowEngine(max_workers=2).run(
        nodes, execute, record, run_id="run1", worker_context=worker_context
    )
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




def six_semantic_proof(*, include_semantic=True):
    from app.nina_acceptance import validate_six_worker_semantics

    facts = {
        "tls_certificate_expiry": (
            "The certificate expires on 2027-01-15, exactly 21 days remain. "
            "It is not expired today. Auto renewal is not confirmed.",
            "A missed renewal could cause a service outage.",
            "CONDITIONAL",
        ),
        "tls_protocol_posture": (
            "TLS 1.2 and TLS 1.3 are enabled. TLS 1.0 and TLS 1.1 are disabled. "
            "HTTP redirects to HTTPS. HSTS max-age is 31536000 and includeSubDomains is enabled.",
            "Cipher-suite strength is not inferred.",
            "PASS",
        ),
        "tls_missing_evidence": (
            "Cipher suites, certificate chain validation and OCSP, key rotation, "
            "mutual TLS (mTLS), and external TLS scan are unverified.",
            "Missing evidence is not proof of failure.",
            "UNKNOWN",
        ),
        "backup_failure_domain": (
            "Production and all snapshots share the same cloud account and the same region. "
            "Immutable, offline and cross-region copies are not evidenced.",
            "Account or region compromise creates a shared failure domain.",
            "FAIL",
        ),
        "backup_restore_test": (
            "Retention is 14 days. The last restore test was 120 days ago and restored one file only. "
            "Full system recovery is not demonstrated.",
            "The one-file test does not show full-system recoverability.",
            "FAIL",
        ),
        "backup_rpo_rto": (
            "Neither RPO 24 hours nor RTO 4 hours is demonstrated. A measured full-system "
            "restore duration is required before either objective can be verified.",
            "The 120-day-old one-file restore does not prove either target.",
            "FAIL",
        ),
    }
    ids = list(facts)
    nodes = validate_plan({"nodes": [
        {"id": node_id, "tool": "llm_agent", "task": f"Assess {node_id}", "needs": []}
        for node_id in ids
    ]}, allowed_tools={"llm_agent"}, max_nodes=6)
    worker_context = {
        "tenant_id": "tenant",
        "requester_id": "person1",
        "workflow_goal": "six independent semantic acceptance tasks",
        "allowed_tools": ["llm_agent"],
        "source_commit": "expected",
        "planner_provenance": {"response_id": "six-plan"},
        "structured_output": True,
        "mission_plan": [
            {"id": node.id, "tool": node.tool, "task": node.task, "needs": list(node.needs)}
            for node in nodes
        ],
        "mission_node_count": 6,
    }
    barrier = threading.Barrier(6, timeout=3)

    def execute(node, _deps):
        import hashlib
        barrier.wait()
        fact, risk, decision = facts[node.id]
        worker_response = {
            "decision": decision,
            "findings": [{"severity": "HIGH", "fact": fact, "risk": risk}],
            "unknowns": ["External evidence not included in this verifier fixture."],
            "recommendations": ["Perform the explicitly identified verification action."],
        }
        digest = hashlib.sha256(node.id.encode()).hexdigest()
        raw_output = json.dumps(
            worker_response, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        route_config = {
            "schema": "ola.model-routes/v1",
            "agent": node.id,
            "provider": "ollama",
            "model": "qwen-test",
            "model_digest": None,
            "timeout_seconds": 600,
            "num_predict": 512,
            "num_ctx": 2048,
            "endpoint": {
                "scheme": "http", "host": "127.0.0.1",
                "port": 11434, "path": "",
            },
            "endpoint_policy": {
                "kind": "ollama-loopback-or-https-allowlist",
                "allowed_hosts": [],
            },
        }
        route_digest = hashlib.sha256(json.dumps(
            route_config, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        return {
            "output": worker_response,
            "raw_output": raw_output,
            "provider": "ollama",
            "model": "qwen-test",
            "served_model": "qwen-test",
            "response_id": node.id,
            "route_id": f"ollama:qwen-test:{node.id}",
            "route_config": route_config,
            "route_config_digest": route_digest,
            "raw_output_sha256": hashlib.sha256(raw_output.encode("utf-8")).hexdigest(),
            "response_schema_id": "ola.nina-worker-response/v1",
        }

    events = []

    def record(event):
        payload = {
            **event,
            "requester_id": "person1",
            "planner": {"response_id": "six-plan"},
            "commit": "expected",
        }
        if event["event"] == "workflow.planned":
            payload["worker_context"] = worker_context
            payload["worker_context_digest"] = _hash(worker_context)
        events.append(payload)

    WorkflowEngine(max_workers=6).run(
        nodes,
        execute,
        record,
        run_id="run1",
        worker_context=worker_context,
        completion_validator=(
            validate_six_worker_semantics if include_semantic else None
        ),
    )
    return rehash(events)


def test_standalone_verifier_recomputes_full_trace():
    report = check(proof())
    assert report["status"] == "VERIFIED", report
    assert report["verified_nodes"] == 3
    assert report["report_digest"]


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


def test_independent_igor_requires_distinct_child_processes_when_requested():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in proof()]
    plan = next(event for event in events if event["event"] == "workflow.planned")
    plan["coordinator_pid"] = 1000
    completed = [event for event in events if event["event"] == "task.completed"]
    starts = {event["node_id"]: event for event in events if event["event"] == "task.started"}
    for index, event in enumerate(completed, start=1):
        event.update({
            "worker_context_digest": starts[event["node_id"]]["worker_context_digest"],
            "worker_pid": 2000 + index,
            "worker_parent_pid": 1000,
            "execution_boundary": "subprocess",
            "exit_code": 0,
            "stderr_sha256": hashlib.sha256(b"").hexdigest(),
            "stderr_excerpt": "",
        })
    report = check(rehash(events), require_process_isolation=True)
    assert report["status"] == "VERIFIED", report
    assert report["worker_process_count"] == 3
    assert len(set(report["worker_pids"])) == 3


def test_independent_igor_blocks_reused_worker_pid_or_wrong_parent():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in proof()]
    plan = next(event for event in events if event["event"] == "workflow.planned")
    plan["coordinator_pid"] = 1000
    completed = [event for event in events if event["event"] == "task.completed"]
    for index, event in enumerate(completed, start=1):
        event.update({
            "worker_pid": 2000 if index == 2 else 2000 + index,
            "worker_parent_pid": 999 if index == 3 else 1000,
            "execution_boundary": "subprocess",
            "exit_code": 0,
            "stderr_sha256": hashlib.sha256(b"").hexdigest(),
            "stderr_excerpt": "",
        })
    report = check(rehash(events), require_process_isolation=True)
    assert report["status"] == "BLOCK", report


def test_independent_igor_requires_six_or_node_count_distinct_processes_and_semantic_pass():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in six_semantic_proof()]
    plan = next(event for event in events if event["event"] == "workflow.planned")
    plan["coordinator_pid"] = 1000
    terminal = next(event for event in events if event["event"] == "workflow.completed")
    assert terminal["semantic_validation"]["status"] == "PASS"
    completed = [event for event in events if event["event"] == "task.completed"]
    starts = {event["node_id"]: event for event in events if event["event"] == "task.started"}
    for index, event in enumerate(completed, start=1):
        event.update({
            "worker_context_digest": starts[event["node_id"]]["worker_context_digest"],
            "worker_pid": 2000 + index,
            "worker_parent_pid": 1000,
            "execution_boundary": "subprocess",
            "exit_code": 0,
            "stderr_sha256": hashlib.sha256(b"").hexdigest(),
            "stderr_excerpt": "",
        })
    report = check(rehash(events), require_overlap=True,
                   require_process_isolation=True, require_worker_schema=True,
                   require_semantic_pass=True)
    assert report["status"] == "VERIFIED", report
    assert report["worker_process_count"] == 6
    assert len(set(report["worker_pids"])) == 6


def test_independent_igor_blocks_missing_semantic_pass_even_when_worker_pids_valid():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in six_semantic_proof(include_semantic=False)]
    plan = next(event for event in events if event["event"] == "workflow.planned")
    plan["coordinator_pid"] = 1000
    completed = [event for event in events if event["event"] == "task.completed"]
    for index, event in enumerate(completed, start=1):
        event.update({
            "worker_pid": 2000 + index,
            "worker_parent_pid": 1000,
            "execution_boundary": "subprocess",
            "exit_code": 0,
            "stderr_sha256": hashlib.sha256(b"").hexdigest(),
            "stderr_excerpt": "",
        })
    report = check(rehash(events), require_overlap=True,
                   require_process_isolation=True, require_worker_schema=True,
                   require_semantic_pass=True)
    assert report["status"] == "BLOCK", report


def _process_isolated_six_events():
    import hashlib

    events = [json.loads(row["payload_json"]) for row in six_semantic_proof()]
    plan = next(event for event in events if event["event"] == "workflow.planned")
    plan["coordinator_pid"] = 1000
    completed = [event for event in events if event["event"] == "task.completed"]
    for index, event in enumerate(completed, start=1):
        event.update({
            "worker_pid": 2000 + index,
            "worker_parent_pid": 1000,
            "execution_boundary": "subprocess",
            "exit_code": 0,
            "stderr_sha256": hashlib.sha256(b"").hexdigest(),
            "stderr_excerpt": "",
        })
    return events


def _refresh_output_and_chain(events):
    import hashlib

    for event in events:
        if event.get("event") == "task.completed":
            material = json.dumps(
                event["output"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
            event["output_digest"] = hashlib.sha256(material).hexdigest()
    return rehash(events)


def test_igor_blocks_route_manifest_mutation_even_after_valid_chain_rehash():
    events = _process_isolated_six_events()
    completed = next(event for event in events if event["event"] == "task.completed")
    completed["output"]["route_config"]["model"] = "attacker-substituted-model"
    report = check(
        _refresh_output_and_chain(events),
        require_overlap=True,
        require_process_isolation=True,
        require_worker_schema=True,
        require_semantic_pass=True,
    )
    assert report["status"] == "BLOCK"
    assert "route manifest digest" in report["reason"]


def test_igor_blocks_raw_model_response_mutation_even_after_valid_chain_rehash():
    events = _process_isolated_six_events()
    completed = next(event for event in events if event["event"] == "task.completed")
    completed["output"]["raw_output"] += " manipulated"
    report = check(
        _refresh_output_and_chain(events),
        require_overlap=True,
        require_process_isolation=True,
        require_worker_schema=True,
        require_semantic_pass=True,
    )
    assert report["status"] == "BLOCK"
    assert "raw model response digest" in report["reason"]


def test_igor_blocks_missing_ollama_model_digest_at_six_worker_gate():
    events = _process_isolated_six_events()
    report = check(
        _refresh_output_and_chain(events),
        require_overlap=True,
        require_process_isolation=True,
        require_worker_schema=True,
        require_semantic_pass=True,
        require_model_digest=True,
    )
    assert report["status"] == "BLOCK"
    assert "model digest" in report["reason"]


def test_igor_blocks_remote_ollama_nonstandard_https_port_even_after_rehash():
    events = _process_isolated_six_events()
    for event in events:
        if event.get("event") != "task.completed":
            continue
        output = event["output"]
        route = output["route_config"]
        route["endpoint"] = {
            "scheme": "https",
            "host": "ollama.example",
            "port": 11434,
            "path": "",
        }
        route["endpoint_policy"] = {
            "kind": "ollama-loopback-or-https-allowlist",
            "allowed_hosts": ["ollama.example"],
        }
        route["route_config_digest"] = _hash(route) if False else route.get("route_config_digest")
        # Route manifest digest is the digest of the route object itself.
        route_digest = _hash({
            key: value for key, value in route.items()
        })
        output["route_config_digest"] = route_digest
    report = check(
        _refresh_output_and_chain(events),
        require_overlap=True,
        require_process_isolation=True,
        require_worker_schema=True,
        require_semantic_pass=True,
    )
    assert report["status"] == "BLOCK", report
    assert "endpoint policy" in report["reason"]
