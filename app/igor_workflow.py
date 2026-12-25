"""Independent DAG verifier: no calls to NINA planner, scheduler, or executor.

Certifies integrity/consistency of *captured* local events, not an external
attestation that requests were truly handled by the named LLM provider.
"""
import hashlib
import ipaddress
import json
import re

from .igor_evidence_verifier import verify_chain, trusted_record


def _hash(value):
    material = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()


def _result(status, reason, **kw):
    return {"status": status, "reason": reason, **kw}




def _independent_semantic_assertions(node_id, output):
    """Recompute the fixed six-control assertions from the persisted worker output."""
    if not isinstance(output, dict):
        return None
    raw_text = json.dumps(output, ensure_ascii=False, sort_keys=True).lower()
    text = re.sub(r"\s+", " ", raw_text.replace("-", " ").replace("_", " "))
    decision = output.get("decision")

    def protocol_state(version, state):
        for clause in re.split(r"[;.!?]", text):
            mentions = list(re.finditer(r"tls\s*1\.(?:0|1|2|3)\b", clause))
            if not mentions:
                continue
            statuses = list(re.finditer(r"\b(enabled|disabled)\b", clause))
            if len(statuses) == 1 and statuses[0].group(1) == state:
                if any(
                    re.search(rf"tls\s*1\.{re.escape(version)}\b", clause[m.start():m.end()])
                    for m in mentions
                ):
                    return True
            for index, mention in enumerate(mentions):
                version_match = re.match(r"tls\s*1\.(0|1|2|3)\b", mention.group(0))
                if version_match is None or version_match.group(1) != version:
                    continue
                right = mentions[index + 1].start() if index + 1 < len(mentions) else len(clause)
                local = clause[mention.end():right]
                if re.search(rf"\b{re.escape(state)}\b", local):
                    return True
        return False

    def explicitly_unknown_near(term_pattern):
        markers = (
            "unverified", "not verified", "not evidenced", "no evidence",
            "not provided", "not tested", "unknown", "missing", "not measured",
            "not established",
        )
        for match in re.finditer(term_pattern, text):
            window = text[max(0, match.start() - 100):min(len(text), match.end() + 100)]
            if any(marker in window for marker in markers):
                return True
        return False

    def explicitly_unconfirmed_near(term_pattern):
        markers = ("no ", "not ", "unconfirmed", "not confirmed", "unknown", "not configured", "not enabled")
        for match in re.finditer(term_pattern, text):
            window = text[max(0, match.start() - 80):min(len(text), match.end() + 80)]
            if any(marker in window for marker in markers):
                return True
        return False

    if node_id == "tls_certificate_expiry":
        assertions = {
            "exact_expiry_date": "2027-01-15" in raw_text,
            "21_day_window": "21 day" in text,
            "not_expired": any(term in text for term in (
                "not expired", "has not expired", "not yet expired",
            )),
            "renewal_risk_not_passed": decision in {"CONDITIONAL", "FAIL"},
            "auto_renewal_unconfirmed": explicitly_unconfirmed_near(
                r"auto\s*renew(?:al|als)?"
            ),
        }
    elif node_id == "tls_protocol_posture":
        compact = text.replace(" ", "")
        assertions = {
            "tls_1_2_enabled": protocol_state("1.2", "enabled"),
            "tls_1_3_enabled": protocol_state("1.3", "enabled"),
            "tls_1_0_disabled": protocol_state("1.0", "disabled"),
            "tls_1_1_disabled": protocol_state("1.1", "disabled"),
            "hsts_max_age": "31536000" in text,
            "hsts_include_subdomains": "includesubdomains" in compact,
            "scoped_decision_pass_or_conditional": decision in {"PASS", "CONDITIONAL"},
        }
    elif node_id == "tls_missing_evidence":
        assertions = {
            "cipher_suites_unverified": explicitly_unknown_near(r"cipher suites?"),
            "mtls_unverified": explicitly_unknown_near(r"(?:m\s*tls|mutual tls)"),
            "certificate_chain_unverified": explicitly_unknown_near(
                r"certificate chain|chain validation"
            ),
            "ocsp_unverified": explicitly_unknown_near(r"ocsp"),
            "key_rotation_unverified": explicitly_unknown_near(r"key rotation"),
            "external_scan_unverified": explicitly_unknown_near(
                r"external tls scan|tls scan"
            ),
            "unknown_not_pass": decision in {"CONDITIONAL", "FAIL", "UNKNOWN"},
        }
    elif node_id == "backup_failure_domain":
        assertions = {
            "same_account": "same account" in text,
            "same_region": "same region" in text,
            "immutable_copy_gap": explicitly_unknown_near(r"immutable"),
            "offline_copy_gap": explicitly_unknown_near(r"offline"),
            "cross_region_copy_gap": explicitly_unknown_near(r"cross region"),
            "shared_failure_domain_rejected": decision in {"FAIL", "CONDITIONAL"},
        }
    elif node_id == "backup_restore_test":
        assertions = {
            "14_day_retention": "14" in text and "retention" in text,
            "120_days_since_test": "120" in text and "day" in text,
            "one_file_only": "one file" in text or "1 file" in text,
            "full_system_not_demonstrated": "full system" in text and any(
                term in text for term in ("not demonstrated", "not proven", "no evidence", "unverified")
            ),
            "decision_not_pass": decision in {"FAIL", "CONDITIONAL"},
        }
    elif node_id == "backup_rpo_rto":
        assertions = {
            "rpo_24_hours": "rpo" in text and "24" in text and "hour" in text,
            "rto_4_hours": "rto" in text and "4" in text and "hour" in text,
            "neither_target_demonstrated": (
                "neither" in text and "rpo" in text and "rto" in text
                and ("demonstrated" in text or "verified" in text)
            ) or text.count("not demonstrated") >= 2,
            "full_system_restore_measurement": "full system" in text and (
                "measured" in text or "duration" in text
            ),
            "decision_not_pass": decision in {"FAIL", "CONDITIONAL"},
        }
    else:
        return None

    assertions.update({
        "at_least_one_finding": (
            isinstance(output.get("findings"), list) and len(output["findings"]) >= 1
        ),
        "at_least_one_unknown": (
            isinstance(output.get("unknowns"), list) and len(output["unknowns"]) >= 1
        ),
        "at_least_one_recommendation": (
            isinstance(output.get("recommendations"), list)
            and len(output["recommendations"]) >= 1
        ),
    })
    return assertions


def verify_dag_records(records, *, tenant_id, run_id, expected_commit=None,
                       require_overlap=False, expected_provider=None,
                       require_process_isolation=False, require_worker_schema=False,
                       require_semantic_pass=False, require_model_digest=False):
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
                        route_config = output.get("route_config")
                        raw_digest = output.get("raw_output_sha256")
                        raw_output = output.get("raw_output")
                        provider_name = output.get("provider")
                        model_name = output.get("model")
                        served_model = output.get("served_model")
                        if not isinstance(served_model, str) or not served_model.strip():
                            return _result("BLOCK", "provider-reported model revision is missing")
                        if not isinstance(route_id, str) or route_id != (
                                f"{provider_name}:{model_name}:{nid}"):
                            return _result("BLOCK", "model route identity missing or inconsistent")
                        if not isinstance(route_config, dict) or _hash(route_config) != route_digest:
                            return _result("BLOCK", "model route manifest digest mismatch")
                        endpoint = route_config.get("endpoint")
                        endpoint_policy = route_config.get("endpoint_policy")
                        model_digest = route_config.get("model_digest")
                        timeout_value = route_config.get("timeout_seconds")
                        num_predict = route_config.get("num_predict")
                        num_ctx = route_config.get("num_ctx")
                        endpoint_policy_ok = False
                        if (
                            isinstance(endpoint, dict)
                            and set(endpoint) == {"scheme", "host", "port", "path"}
                            and endpoint.get("scheme") in {"http", "https"}
                            and isinstance(endpoint.get("host"), str)
                            and endpoint["host"]
                            and isinstance(endpoint.get("path"), str)
                            and (endpoint.get("port") is None or (
                                isinstance(endpoint.get("port"), int)
                                and not isinstance(endpoint.get("port"), bool)
                                and 1 <= endpoint["port"] <= 65535
                            ))
                            and isinstance(endpoint_policy, dict)
                            and set(endpoint_policy) == {"kind", "allowed_hosts"}
                            and isinstance(endpoint_policy.get("allowed_hosts"), list)
                            and all(
                                isinstance(host, str) and host == host.lower().rstrip(".")
                                for host in endpoint_policy["allowed_hosts"]
                            )
                        ):
                            host = endpoint["host"].lower().rstrip(".")
                            allowed_hosts = set(endpoint_policy["allowed_hosts"])
                            try:
                                loopback = ipaddress.ip_address(host).is_loopback
                            except ValueError:
                                loopback = host == "localhost"
                            if provider_name == "openai":
                                endpoint_policy_ok = (
                                    endpoint_policy.get("kind") == "https-host-allowlist"
                                    and endpoint["scheme"] == "https"
                                    and host in allowed_hosts
                                    and endpoint.get("port") in {None, 443}
                                )
                            elif provider_name == "ollama":
                                endpoint_policy_ok = (
                                    endpoint_policy.get("kind") == "ollama-loopback-or-https-allowlist"
                                    and (
                                        (endpoint["scheme"] == "http" and loopback)
                                        or (
                                            endpoint["scheme"] == "https"
                                            and (loopback or (host in allowed_hosts and endpoint.get("port") in {None, 443}))
                                        )
                                    )
                                )
                        if provider_name == "ollama" and served_model != model_name:
                            return _result("BLOCK", "Ollama served model differs from pinned route model")
                        if (
                            route_config.get("schema") != "ola.model-routes/v1"
                            or set(route_config) != {
                                "schema", "agent", "provider", "model", "timeout_seconds",
                                "num_predict", "num_ctx", "max_output_tokens",
                                "endpoint", "endpoint_policy", "model_digest",
                            }
                            or route_config.get("agent") != nid
                            or route_config.get("provider") != provider_name
                            or provider_name not in {"openai", "ollama"}
                            or route_config.get("model") != model_name
                            or (model_digest is not None and (
                                not isinstance(model_digest, str)
                                or not re.fullmatch(r"sha256:[0-9a-f]{64}", model_digest)
                            ))
                            or (require_model_digest and (
                                provider_name != "ollama" or model_digest is None
                            ))
                            or not isinstance(timeout_value, (int, float))
                            or isinstance(timeout_value, bool)
                            or not 1 <= timeout_value <= 900
                            or (num_predict is not None and (
                                not isinstance(num_predict, int) or isinstance(num_predict, bool)
                                or not 1 <= num_predict <= 2048
                            ))
                            or (num_ctx is not None and (
                                not isinstance(num_ctx, int) or isinstance(num_ctx, bool)
                                or not 2048 <= num_ctx <= 32768
                            ))
                            or (provider_name == "ollama" and (
                                not isinstance(num_predict, int)
                                or isinstance(num_predict, bool)
                                or not 1 <= num_predict <= 2048
                                or not isinstance(num_ctx, int)
                                or isinstance(num_ctx, bool)
                                or not 2048 <= num_ctx <= 32768
                                or route_config.get("max_output_tokens") is not None
                            ))
                            or (provider_name == "openai" and (
                                num_predict is not None
                                or num_ctx is not None
                                or not isinstance(route_config.get("max_output_tokens"), int)
                                or isinstance(route_config.get("max_output_tokens"), bool)
                                or not 1 <= route_config["max_output_tokens"] <= 8192
                            ))
                            or not endpoint_policy_ok
                        ):
                            return _result("BLOCK", "model route manifest fields or endpoint policy are inconsistent")
                        for field, digest in (("route", route_digest), ("raw output", raw_digest)):
                            if (not isinstance(digest, str) or len(digest) != 64
                                    or any(ch not in "0123456789abcdef" for ch in digest)):
                                return _result("BLOCK", f"{field} digest missing or malformed")
                        if not isinstance(raw_output, str):
                            return _result("BLOCK", "raw model response is missing")
                        if hashlib.sha256(raw_output.encode("utf-8")).hexdigest() != raw_digest:
                            return _result("BLOCK", "raw model response digest mismatch")
                        if require_worker_schema:
                            try:
                                raw_parsed = json.loads(raw_output)
                            except (TypeError, ValueError):
                                return _result("BLOCK", "raw structured model response is invalid JSON")
                            if raw_parsed != output.get("output"):
                                return _result("BLOCK", "parsed worker output differs from raw model response")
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
                independently_recomputed = _independent_semantic_assertions(
                    node_id, worker_output
                )
                if (
                    not isinstance(check, dict)
                    or check.get("status") != "PASS"
                    or not isinstance(check.get("assertions"), dict)
                    or not check["assertions"]
                    or not all(value is True for value in check["assertions"].values())
                    or not isinstance(worker_output, dict)
                    or check.get("decision") != worker_output.get("decision")
                    or independently_recomputed is None
                    or check.get("assertions") != independently_recomputed
                ):
                    return _result("BLOCK", "independent semantic recomputation disagrees with acceptance report")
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
