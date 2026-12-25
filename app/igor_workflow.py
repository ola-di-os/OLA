"""Independent DAG verifier; it never invokes the NINA planner or executor.

The optional fresh-process wrapper passes only a bounded evidence snapshot to
a separate process. IGOR independently recomputes the complete tenant chain,
workflow state, worker process identities and measured execution intervals.
"""
import hashlib
import json
import os

from .igor_evidence_verifier import verify_chain, trusted_record
from .process_boundary import ProcessBoundaryError, run_in_fresh_process


def _hash(value):
    material = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()


def _result(status, reason, **kw):
    return {"status": status, "reason": reason, **kw}


def _object_without_duplicate_keys(pairs):
    parsed = {}
    for key, value in pairs:
        if key in parsed:
            raise ValueError("duplicate JSON object key")
        parsed[key] = value
    return parsed


def _reject_json_constant(value):
    raise ValueError("non-finite JSON number")


def _valid_worker_contract(value):
    required = {"decision", "findings", "unknowns", "recommendations"}
    if not isinstance(value, dict) or set(value) != required:
        return False
    if not isinstance(value.get("decision"), str) or value["decision"] not in {
        "PASS", "CONDITIONAL", "FAIL", "UNKNOWN"
    }:
        return False
    findings = value.get("findings")
    if not isinstance(findings, list) or len(findings) > 20:
        return False
    for finding in findings:
        if not isinstance(finding, dict) or set(finding) != {"severity", "fact", "risk"}:
            return False
        if not isinstance(finding["severity"], str) or finding["severity"] not in {
            "LOW", "MEDIUM", "HIGH", "CRITICAL"
        }:
            return False
        for key in ("fact", "risk"):
            if not isinstance(finding[key], str) or not finding[key].strip() or len(finding[key]) > 1000:
                return False
    for key in ("unknowns", "recommendations"):
        values = value.get(key)
        if not isinstance(values, list) or len(values) > 20:
            return False
        if any(not isinstance(item, str) or not item.strip() or len(item) > 1000
               for item in values):
            return False
    return True


def verify_dag_records(records, *, tenant_id, run_id, expected_commit=None,
                       require_overlap=False, expected_provider=None,
                       require_process_isolation=False, expected_worker_count=None,
                       require_all_processes_overlap=False):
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
        expected_provider_policy = plan_event.get("expected_provider")
        if expected_provider_policy is not None and expected_provider_policy not in {"openai", "ollama"}:
            return _result("BLOCK", "workflow provider policy is outside the allowlist")
        if expected_provider is not None and expected_provider_policy != expected_provider:
            return _result("BLOCK", "workflow provider policy does not match verifier expectation")
        effective_expected_provider = expected_provider or expected_provider_policy
        plan = plan_event.get("nodes")
        if not isinstance(plan, list) or not 1 <= len(plan) <= 16 or _hash(plan) != plan_event.get("plan_digest"):
            return _result("BLOCK", "invalid plan digest or size")
        nodes = {}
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

        planner = plan_event.get("planner")
        if not isinstance(planner, dict):
            return _result("BLOCK", "planner provenance is missing")
        planner_response_id = None
        planner_invocation = planner.get("invocation_type")
        if planner_invocation == "real_llm":
            planner_provider = planner.get("provider")
            planner_model = planner.get("model")
            planner_response_id = planner.get("response_id")
            planner_provider_id = planner.get("provider_response_id")
            planner_id_kind = planner.get("response_id_kind")
            planner_prompt_digest = planner.get("prompt_digest")
            planner_response_digest = planner.get("response_digest")
            planner_output = plan_event.get("planner_output")
            if (planner_provider not in {"openai", "ollama"}
                    or not isinstance(planner_model, str) or not planner_model.strip()
                    or not isinstance(planner_response_id, str) or not planner_response_id
                    or not isinstance(planner_prompt_digest, str) or len(planner_prompt_digest) != 64
                    or any(char not in "0123456789abcdef" for char in planner_prompt_digest)
                    or not isinstance(planner_response_digest, str) or len(planner_response_digest) != 64
                    or any(char not in "0123456789abcdef" for char in planner_response_digest)
                    or not isinstance(planner_output, str)
                    or len(planner_output.encode("utf-8")) > 32768):
                return _result("BLOCK", "real planner provenance is incomplete or unbounded")
            if hashlib.sha256(planner_output.encode("utf-8")).hexdigest() != planner_response_digest:
                return _result("BLOCK", "planner response digest does not match raw output")
            if planner_id_kind == "provider_native":
                if not isinstance(planner_provider_id, str) or planner_provider_id != planner_response_id:
                    return _result("BLOCK", "planner provider-native response ID mismatch")
            elif planner_id_kind == "client_correlation":
                if (planner_provider != "ollama" or planner_provider_id is not None
                        or not planner_response_id.startswith("ollama:client:")):
                    return _result("BLOCK", "planner Ollama correlation ID invalid")
            else:
                return _result("BLOCK", "planner response ID source is invalid")
            try:
                raw_plan = json.loads(
                    planner_output,
                    object_pairs_hook=_object_without_duplicate_keys,
                    parse_constant=_reject_json_constant,
                )
            except (TypeError, ValueError):
                return _result("BLOCK", "raw planner response is not strict JSON")
            if (not isinstance(raw_plan, dict) or set(raw_plan) != {"nodes"}
                    or not isinstance(raw_plan.get("nodes"), list)):
                return _result("BLOCK", "raw planner response does not contain a strict node list")
            raw_nodes = []
            for raw_node in raw_plan["nodes"]:
                if not isinstance(raw_node, dict):
                    return _result("BLOCK", "raw planner node is malformed")
                raw_node = dict(raw_node)
                if isinstance(raw_node.get("task"), str):
                    raw_node["task"] = raw_node["task"].strip()
                raw_nodes.append(raw_node)
            if raw_nodes != plan:
                return _result("BLOCK", "executed DAG differs from raw planner response")
        elif planner_invocation is not None:
            return _result("BLOCK", "unknown planner invocation type")

        coordinator_pid = plan_event.get("coordinator_pid")
        if require_process_isolation and (
            not isinstance(coordinator_pid, int) or isinstance(coordinator_pid, bool)
            or coordinator_pid <= 0
        ):
            return _result("BLOCK", "workflow coordinator process identity missing")

        starts, finishes, response_ids = {}, {}, set()
        if planner_response_id:
            response_ids.add(planner_response_id)
        worker_pids, process_intervals, worker_intervals = {}, {}, {}
        terminal = None
        for index, event in enumerate(relevant):
            if event.get("requester_id") != plan_event.get("requester_id"):
                return _result("BLOCK", "requester mismatch")
            if event.get("planner") != plan_event.get("planner"):
                return _result("BLOCK", "planner provenance mismatch")
            if event.get("commit") != plan_event.get("commit"):
                return _result("BLOCK", "run commit mismatch")
            if event.get("expected_provider") != expected_provider_policy:
                return _result("BLOCK", "workflow provider policy changed within run")
            if expected_commit and event.get("commit") != expected_commit:
                return _result("BLOCK", "expected commit mismatch")
            if require_process_isolation and event.get("coordinator_pid") != coordinator_pid:
                return _result("BLOCK", "workflow coordinator PID changed within run")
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
                starts[nid] = event
            elif kind == "task.completed":
                if nid not in starts or nid in finishes:
                    return _result("BLOCK", "completion without unique start")
                if _hash(event.get("output")) != event.get("output_digest"):
                    return _result("BLOCK", "output digest mismatch")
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
                    if output["provider"] not in {"openai", "ollama"}:
                        return _result("BLOCK", "LLM provider is outside the allowlist")
                    if effective_expected_provider and output["provider"] != effective_expected_provider:
                        return _result("BLOCK", "LLM provider mismatch")
                    prompt_digest = output.get("prompt_digest")
                    response_digest = output.get("response_digest")
                    if (not isinstance(prompt_digest, str) or len(prompt_digest) != 64
                            or any(char not in "0123456789abcdef" for char in prompt_digest)):
                        return _result("BLOCK", "LLM canonical prompt digest missing or invalid")
                    if (not isinstance(response_digest, str) or len(response_digest) != 64
                            or any(char not in "0123456789abcdef" for char in response_digest)):
                        return _result("BLOCK", "LLM provider response digest missing or invalid")
                    raw_output = output.get("output")
                    if not isinstance(raw_output, str):
                        return _result("BLOCK", "raw LLM response text missing")
                    if hashlib.sha256(raw_output.encode("utf-8")).hexdigest() != response_digest:
                        return _result("BLOCK", "LLM response digest does not match raw text")
                    try:
                        raw_parsed = json.loads(
                            raw_output,
                            object_pairs_hook=_object_without_duplicate_keys,
                            parse_constant=_reject_json_constant,
                        )
                    except (TypeError, ValueError):
                        return _result("BLOCK", "raw LLM response is not strict JSON")
                    parsed_output = output.get("parsed_output")
                    if raw_parsed != parsed_output or not _valid_worker_contract(parsed_output):
                        return _result("BLOCK", "parsed worker output does not match validated raw response")
                    id_kind = output.get("response_id_kind")
                    provider_response_id = output.get("provider_response_id")
                    if id_kind == "provider_native":
                        if provider_response_id != output["response_id"]:
                            return _result("BLOCK", "provider-native response ID mismatch")
                    elif id_kind == "client_correlation":
                        if (output["provider"] != "ollama"
                                or provider_response_id is not None
                                or not output["response_id"].startswith("ollama:client:")):
                            return _result("BLOCK", "Ollama client correlation ID invalid")
                    else:
                        return _result("BLOCK", "response ID source is missing or unknown")
                    if output["response_id"] in response_ids:
                        return _result("BLOCK", "duplicate LLM response ID")
                    response_ids.add(output["response_id"])

                    if require_process_isolation:
                        pid = event.get("worker_pid")
                        parent_pid = event.get("worker_parent_pid")
                        boundary = event.get("execution_boundary")
                        process_started = event.get("worker_process_started_ns")
                        process_finished = event.get("worker_process_finished_ns")
                        exit_code = event.get("worker_exit_code")
                        if (not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0
                                or not isinstance(parent_pid, int) or isinstance(parent_pid, bool)
                                or parent_pid != coordinator_pid or pid == coordinator_pid
                                or boundary != "process"):
                            return _result("BLOCK", "worker process identity or boundary invalid")
                        if pid in worker_pids.values():
                            return _result("BLOCK", "worker PID reused within workflow")
                        if (not isinstance(process_started, int) or isinstance(process_started, bool)
                                or not isinstance(process_finished, int) or isinstance(process_finished, bool)
                                or isinstance(exit_code, bool) or not isinstance(exit_code, int) or exit_code != 0
                                or not process_started <= begun < ended <= process_finished):
                            return _result("BLOCK", "worker process lifetime interval invalid")
                        parsed_output = output.get("parsed_output")
                        if not _valid_worker_contract(parsed_output):
                            return _result("BLOCK", "worker structured response contract invalid")
                        worker_pids[nid] = pid
                        process_intervals[nid] = (process_started, process_finished)
                        worker_intervals[nid] = (begun, ended)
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

        overlap = 0
        llm_ids = [nid for nid, node in nodes.items() if node["tool"] == "llm_agent"]
        for index, a in enumerate(llm_ids):
            for b in llm_ids[index + 1:]:
                if a in nodes[b]["needs"] or b in nodes[a]["needs"]:
                    continue
                left, right = finishes[a], finishes[b]
                overlap = max(
                    overlap,
                    min(left["worker_finished_ns"], right["worker_finished_ns"])
                    - max(left["worker_started_ns"], right["worker_started_ns"]),
                )
        if require_overlap and overlap <= 0:
            return _result("BLOCK", "real LLM execution intervals did not overlap", overlap_ns=overlap)

        process_overlap = 0
        if require_process_isolation:
            if expected_worker_count is not None:
                if (not isinstance(expected_worker_count, int)
                        or isinstance(expected_worker_count, bool)
                        or expected_worker_count < 1
                        or len(llm_ids) != expected_worker_count
                        or len(worker_pids) != expected_worker_count
                        or len(set(worker_pids.values())) != expected_worker_count):
                    return _result("BLOCK", "expected distinct worker process count not met")
            if len(worker_pids) != len(llm_ids):
                return _result("BLOCK", "one or more LLM tasks lack process identity")
            if worker_pids:
                process_overlap = (
                    min(end for _start, end in process_intervals.values())
                    - max(start for start, _end in process_intervals.values())
                )
            if require_all_processes_overlap and process_overlap <= 0:
                return _result("BLOCK", "all required worker processes did not coexist")

        chain_tip = records[-1]["record_hash"]
        report_digest = _hash({
            "tenant_id": tenant_id, "run_id": run_id, "chain_tip": chain_tip,
            "plan_digest": plan_event["plan_digest"], "completed": sorted(finishes),
            "overlap_ns": overlap, "worker_pids": worker_pids,
            "process_overlap_ns": process_overlap,
        })
        return _result(
            "VERIFIED", "captured DAG events and full tenant chain consistent",
            verified_nodes=len(finishes), evidence_count=len(relevant),
            chain_tip=chain_tip, plan_digest=plan_event["plan_digest"],
            overlap_ns=overlap, process_overlap_ns=process_overlap,
            worker_pids=worker_pids, worker_count=len(worker_pids),
            report_digest=report_digest,
            trust_scope="LOCAL_HASH_CHAIN_AND_CAPTURED_RUNTIME_EVENTS",
        )
    except (TypeError, KeyError, ValueError, IndexError, AttributeError, OverflowError):
        return _result("BLOCK", "malformed evidence")


def _verify_dag_payload(payload):
    return verify_dag_records(
        payload["records"],
        tenant_id=payload["tenant_id"],
        run_id=payload["run_id"],
        expected_commit=payload.get("expected_commit"),
        require_overlap=payload.get("require_overlap", False),
        expected_provider=payload.get("expected_provider"),
        require_process_isolation=payload.get("require_process_isolation", False),
        expected_worker_count=payload.get("expected_worker_count"),
        require_all_processes_overlap=payload.get("require_all_processes_overlap", False),
    )


def verify_dag_records_fresh(records, *, tenant_id, run_id, expected_commit=None,
                              require_overlap=False, expected_provider=None,
                              require_process_isolation=False,
                              expected_worker_count=None,
                              require_all_processes_overlap=False):
    """Run IGOR in a fresh process against a bounded evidence snapshot."""
    payload = {
        "records": records,
        "tenant_id": tenant_id,
        "run_id": run_id,
        "expected_commit": expected_commit,
        "require_overlap": require_overlap,
        "expected_provider": expected_provider,
        "require_process_isolation": require_process_isolation,
        "expected_worker_count": expected_worker_count,
        "require_all_processes_overlap": require_all_processes_overlap,
    }
    try:
        result = run_in_fresh_process(
            _verify_dag_payload, (payload,), timeout_seconds=60,
            max_result_bytes=16384,
        )
    except ProcessBoundaryError as exc:
        return _result(
            "BLOCK", "fresh independent IGOR process failed",
            verifier_error=exc.diagnostic.get("error_code"),
        )
    if not isinstance(result.result, dict) or result.result.get("status") not in {
        "VERIFIED", "BLOCK", "UNKNOWN"
    }:
        return _result("BLOCK", "fresh independent IGOR returned an invalid report")
    return {
        **result.result,
        "independent_verifier_pid": result.pid,
        "independent_verifier_parent_pid": result.parent_pid,
        "independent_verifier_process_started_ns": result.process_started_ns,
        "independent_verifier_process_finished_ns": result.process_finished_ns,
    }
