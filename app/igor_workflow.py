"""Independent DAG verifier: no calls to NINA planner, scheduler, or executor.

Certifies integrity/consistency of *captured* local events, not an external
attestation that requests were truly handled by the named LLM provider.
"""
import hashlib
import json

from .igor_evidence_verifier import verify_chain, trusted_record


def _hash(value):
    material = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()


def _result(status, reason, **kw):
    return {"status": status, "reason": reason, **kw}


def verify_dag_records(records, *, tenant_id, run_id, expected_commit=None,
                       require_overlap=False, expected_provider=None,
                       require_process_isolation=False, require_worker_schema=False,
                       require_semantic_pass=False):
    if not records:
        return _result("UNKNOWN", "no tenant evidence")
    try:
        if any(row.get("tenant_id") != tenant_id for row in records):
            return _result("BLOCK", "tenant provenance mismatch")
        chain_ok, chain_reason = verify_chain(records)
        if not chain_ok:
            return _result("BLOCK", "tenant chain " + chain_reason)
        relevant = []
        for row in records:
            # Validate the complete hash chain, but never parse untrusted
            # customer payload shapes as privileged workflow trace events.
            if not row["record_type"].startswith(("workflow.", "task.")):
                continue
            payload = json.loads(row["payload_json"])
            if not isinstance(payload, dict):
                return _result("BLOCK", "trusted workflow event is not an object")
            if payload.get("run_id") == run_id:
                if not trusted_record(row):
                    return _result("BLOCK", "legacy or untrusted workflow producer")
                if payload.get("event") != row["record_type"]:
                    return _result("BLOCK", "event type mismatch")
                relevant.append(payload)
        if not relevant:
            return _result("UNKNOWN", "run evidence missing")
        plan_event = relevant[0]
        if plan_event.get("event") != "workflow.planned":
            return _result("BLOCK", "missing plan")
        plan = plan_event.get("nodes")
        if not isinstance(plan, list) or not 1 <= len(plan) <= 16 or _hash(plan) != plan_event.get("plan_digest"):
            return _result("BLOCK", "invalid plan digest or size")
        worker_context = None
        if require_process_isolation:
            worker_context = plan_event.get("worker_context")
            if (not isinstance(worker_context, dict)
                    or plan_event.get("worker_context_digest") != _hash(worker_context)):
                return _result("BLOCK", "full worker mission context missing or digest mismatch")
            mission_plan = worker_context.get("mission_plan")
            if (mission_plan != plan
                    or worker_context.get("mission_node_count") != len(plan)):
                return _result("BLOCK", "worker mission context does not match the recorded plan")
        nodes = {}
        coordinator_pid = plan_event.get("coordinator_pid")
        if require_process_isolation and (
            not isinstance(coordinator_pid, int)
            or isinstance(coordinator_pid, bool)
            or coordinator_pid <= 0
        ):
            return _result("BLOCK", "coordinator process identity missing")
        for node in plan:
            if not isinstance(node, dict) or set(node) != {"id", "tool", "task", "needs"}:
                return _result("BLOCK", "malformed DAG node")
            nid, needs = node["id"], node["needs"]
            if not isinstance(nid, str) or nid in nodes or not isinstance(needs, list):
                return _result("BLOCK", "duplicate node or invalid dependencies")
            if not isinstance(node["tool"], str) or not isinstance(node["task"], str):
                return _result("BLOCK", "malformed DAG tool/task")
            if any(not isinstance(dep, str) for dep in needs) or len(set(needs)) != len(needs):
                return _result("BLOCK", "invalid dependency list")
            nodes[nid] = node
        if any(dep not in nodes or dep == nid for nid, node in nodes.items() for dep in node["needs"]):
            return _result("BLOCK", "unresolvable dependencies")
        starts, finishes, response_ids = {}, {}, set()
        worker_pids = set()
        terminal = None
        for index, event in enumerate(relevant):
            if event.get("requester_id") != plan_event.get("requester_id"):
                return _result("BLOCK", "requester mismatch")
            if event.get("planner") != plan_event.get("planner"):
                return _result("BLOCK", "planner provenance mismatch")
            if event.get("commit") != plan_event.get("commit"):
                return _result("BLOCK", "run commit mismatch")
            if expected_commit and event.get("commit") != expected_commit:
                return _result("BLOCK", "expected commit mismatch")
            if index == 0:
                continue
            if terminal is not None:
                return _result("BLOCK", "event after terminal state")
            kind, nid = event.get("event"), event.get("node_id")
            if kind == "task.started":
                if nid not in nodes or nid in starts:
                    return _result("BLOCK", "unknown or duplicate task start")
                if any(dep not in finishes for dep in nodes[nid]["needs"]):
                    return _result("BLOCK", "dependency not completed before start")
                deps = {dep: finishes[dep]["output"] for dep in nodes[nid]["needs"]}
                if event.get("input_digest") != _hash({"task": nodes[nid]["task"], "deps": deps}):
                    return _result("BLOCK", "input digest mismatch")
                if require_process_isolation:
                    expected_context_digest = _hash({
                        "schema": "ola.worker-request/v1",
                        "node": {
                            "id": nid,
                            "tool": nodes[nid]["tool"],
                            "task": nodes[nid]["task"],
                            "needs": list(nodes[nid]["needs"]),
                        },
                        "dependencies": deps,
                        "workflow_context": worker_context,
                    })
                    if event.get("worker_context_digest") != expected_context_digest:
                        return _result("BLOCK", "worker start context digest mismatch")
                starts[nid] = event
            elif kind == "task.completed":
                if nid not in starts or nid in finishes:
                    return _result("BLOCK", "completion without unique start")
                if _hash(event.get("output")) != event.get("output_digest"):
                    return _result("BLOCK", "output digest mismatch")
                if require_process_isolation and (
                    event.get("worker_context_digest") != starts[nid].get("worker_context_digest")
                ):
                    return _result("BLOCK", "worker context changed between start and completion")
                begun, ended = event.get("worker_started_ns"), event.get("worker_finished_ns")
                if (not isinstance(begun, int) or isinstance(begun, bool)
                        or not isinstance(ended, int) or isinstance(ended, bool)
                        or begun >= ended):
                    return _result("BLOCK", "missing or invalid measured worker interval")
                if nodes[nid]["tool"] == "llm_agent":
                    output = event.get("output")
                    if (not isinstance(output, dict) or not all(
                            isinstance(output.get(key), str) and bool(output[key])
                            for key in ("output", "provider", "model", "response_id"))):
                        return _result("BLOCK", "LLM provenance missing")
                    if expected_provider and output["provider"] != expected_provider:
                        return _result("BLOCK", "LLM provider mismatch")
                    if output["response_id"] in response_ids:
                        return _result("BLOCK", "duplicate LLM response ID")
                    response_ids.add(output["response_id"])
                    if require_process_isolation:
                        route_id = output.get("route_id")
                        route_digest = output.get("route_config_digest")
                        raw_digest = output.get("raw_output_sha256")
                        if not isinstance(route_id, str) or not route_id:
                            return _result("BLOCK", "model route identity missing")
                        for field, digest in (("route", route_digest), ("raw output", raw_digest)):
                            if (not isinstance(digest, str) or len(digest) != 64
                                    or any(ch not in "0123456789abcdef" for ch in digest)):
                                return _result("BLOCK", f"{field} digest missing or malformed")
                    if require_worker_schema and output.get("response_schema_id") != "ola.nina-worker-response/v1":
                        return _result("BLOCK", "worker response schema identity mismatch")
                if require_process_isolation:
                    pid = event.get("worker_pid")
                    parent_pid = event.get("worker_parent_pid")
                    if (not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0
                            or pid == coordinator_pid or pid in worker_pids):
                        return _result("BLOCK", "worker PID missing, reused or equals coordinator")
                    if parent_pid != coordinator_pid:
                        return _result("BLOCK", "worker parent PID mismatch")
                    if event.get("execution_boundary") != "subprocess":
                        return _result("BLOCK", "worker did not cross subprocess boundary")
                    if event.get("exit_code") != 0:
                        return _result("BLOCK", "worker process exit code is not zero")
                    stderr_hash = event.get("stderr_sha256")
                    if (not isinstance(stderr_hash, str) or len(stderr_hash) != 64
                            or any(ch not in "0123456789abcdef" for ch in stderr_hash)):
                        return _result("BLOCK", "worker stderr digest missing or malformed")
                    stderr_excerpt = event.get("stderr_excerpt")
                    if not isinstance(stderr_excerpt, str) or len(stderr_excerpt) > 2048:
                        return _result("BLOCK", "worker stderr excerpt exceeds policy")
                    worker_pids.add(pid)
                finishes[nid] = event
            elif kind in ("workflow.completed", "workflow.failed"):
                if index != len(relevant) - 1:
                    return _result("BLOCK", "early terminal state")
                terminal = event
            else:
                return _result("BLOCK", "unexpected event")
        if terminal is None or terminal["event"] != "workflow.completed":
            return _result("BLOCK", "workflow did not complete")
        if (set(starts) != set(nodes) or set(finishes) != set(nodes)
                or terminal.get("status") != "COMPLETED_UNVERIFIED"
                or terminal.get("completed") != sorted(nodes)
                or terminal.get("failed") != {} or terminal.get("skipped") != []):
            return _result("BLOCK", "terminal summary mismatch or incomplete nodes")
        if require_semantic_pass:
            semantic = terminal.get("semantic_validation")
            expected_semantic_nodes = {
                "tls_certificate_expiry",
                "tls_protocol_posture",
                "tls_missing_evidence",
                "backup_failure_domain",
                "backup_restore_test",
                "backup_rpo_rto",
            }
            if (
                len(nodes) != 6
                or set(nodes) != expected_semantic_nodes
                or any(node["tool"] != "llm_agent" or node["needs"] for node in nodes.values())
            ):
                return _result("BLOCK", "six-worker semantic acceptance plan mismatch")
            if not isinstance(semantic, dict) or semantic.get("status") != "PASS":
                return _result("BLOCK", "independent semantic acceptance is missing or not PASS")
            semantic_checks = semantic.get("checks")
            if (
                semantic.get("schema_id") != "ola.nina-six-worker-semantics/v1"
                or semantic.get("worker_count") != 6
                or semantic.get("passed_count") != 6
                or semantic.get("failed_count") != 0
                or not isinstance(semantic_checks, dict)
                or set(semantic_checks) != expected_semantic_nodes
            ):
                return _result("BLOCK", "semantic acceptance report is incomplete or malformed")
            for node_id in expected_semantic_nodes:
                check = semantic_checks[node_id]
                completed_output = finishes[node_id].get("output")
                worker_output = completed_output.get("output") if isinstance(completed_output, dict) else None
                if (
                    not isinstance(check, dict)
                    or check.get("status") != "PASS"
                    or not isinstance(check.get("assertions"), dict)
                    or not check["assertions"]
                    or not all(value is True for value in check["assertions"].values())
                    or not isinstance(worker_output, dict)
                    or check.get("decision") != worker_output.get("decision")
                    or not isinstance(worker_output.get("findings"), list)
                    or not worker_output["findings"]
                    or not isinstance(worker_output.get("unknowns"), list)
                    or not worker_output["unknowns"]
                    or not isinstance(worker_output.get("recommendations"), list)
                    or not worker_output["recommendations"]
                ):
                    return _result("BLOCK", "semantic report does not match the recorded worker output")
        overlap = 0
        llm_ids = [nid for nid, node in nodes.items() if node["tool"] == "llm_agent"]
        for index, a in enumerate(llm_ids):
            for b in llm_ids[index+1:]:
                if a in nodes[b]["needs"] or b in nodes[a]["needs"]:
                    continue
                left, right = finishes[a], finishes[b]
                overlap = max(overlap, min(left["worker_finished_ns"], right["worker_finished_ns"])
                              - max(left["worker_started_ns"], right["worker_started_ns"]))
        if require_overlap and overlap <= 0:
            return _result("BLOCK", "real LLM execution intervals did not overlap", overlap_ns=overlap)
        chain_tip = records[-1]["record_hash"]
        if require_process_isolation and len(worker_pids) != len(nodes):
            return _result("BLOCK", "not every workflow node has a distinct worker process")
        chain_tip = records[-1]["record_hash"]
        report_digest = _hash({"tenant_id": tenant_id, "run_id": run_id, "chain_tip": chain_tip,
                               "plan_digest": plan_event["plan_digest"], "completed": sorted(finishes),
                               "overlap_ns": overlap, "worker_pids": sorted(worker_pids)})
        return _result("VERIFIED", "captured DAG events, worker identities and full tenant chain consistent",
                       verified_nodes=len(finishes), evidence_count=len(relevant),
                       chain_tip=chain_tip, plan_digest=plan_event["plan_digest"],
                       overlap_ns=overlap, worker_pids=sorted(worker_pids),
                       worker_process_count=len(worker_pids),
                       coordinator_pid=coordinator_pid if require_process_isolation else None,
                       report_digest=report_digest,
                       trust_scope="LOCAL_HASH_CHAIN_AND_CAPTURED_RUNTIME_EVENTS")
    except (TypeError, KeyError, ValueError, IndexError, AttributeError, OverflowError):
        return _result("BLOCK", "malformed evidence")
