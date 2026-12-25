"""Real six-process Ollama acceptance plus autonomous planner proof.

The fixed six-control suite has independent semantic assertions. Six child
processes must have distinct PIDs and one coordinator parent. All six process
lifetimes must overlap; provider inference concurrency remains separately
bounded by OLA_LLM_MAX_CONCURRENT_REQUESTS. A fresh IGOR process independently
recomputes the full tenant chain and a tamper mutation must be blocked.
"""
import json
import os
import uuid

from app.database import SessionLocal
from app.models import Tenant
from app.main import append_record, read_tenant_evidence
from app.workflow_engine import validate_plan
from app.nina_workflow import model_plan, run_nina_workflow
from app.igor_workflow import verify_dag_records_fresh
from app.workflow_contracts import validate_worker_output


SIX_CONTROL_TASKS = [
    (
        "tls_certificate_expiry",
        "TLS certificate assessment. Assessment date 2026-12-25. The public API "
        "certificate expires on 2027-01-15. Exactly 21 days remain. Its SAN matches "
        "api.example.test. The certificate is NOT expired today. Automated renewal "
        "is NOT confirmed. Assess the near-term renewal risk and operational impact. "
        "State the exact expiry date and 21-day window. Do not claim that it has expired. "
        "Do not give PASS because renewal is unconfirmed."
    ),
    (
        "tls_protocol_posture",
        "TLS protocol assessment. TLS 1.2 and TLS 1.3 are enabled. TLS 1.0 and TLS 1.1 "
        "are disabled. HTTP redirects to HTTPS. HSTS max-age is 31536000 and "
        "includeSubDomains is enabled. Assess only those facts. Mention every TLS "
        "version, HSTS max-age and includeSubDomains. Do not infer cipher-suite strength."
    ),
    (
        "tls_missing_evidence",
        "TLS evidence-gap assessment. No evidence is supplied for cipher suites, "
        "certificate chain validation or OCSP, key rotation, mutual TLS (mTLS), or an "
        "external TLS scan. These are UNKNOWN, not proven failures and not proven "
        "controls. Do not mark PASS. Explicitly identify cipher suites, mTLS, "
        "certificate chain/OCSP and key rotation as unverified. Do not claim enabled."
    ),
    (
        "backup_failure_domain",
        "Backup architecture assessment. Production and all encrypted daily snapshots "
        "are in the SAME cloud account AND the SAME region. No evidence is supplied "
        "for immutable, offline or cross-region copies. Assess correlated account or "
        "region compromise and shared failure-domain risk. The same account and same "
        "region create a material shared failure domain. Do not mark PASS. State both "
        "same-account and same-region facts. Do not invent a separate backup copy."
    ),
    (
        "backup_restore_test",
        "Backup restore assessment. Retention is 14 days. The last restore test occurred "
        "120 days ago and restored ONE FILE only. No full-system restore evidence is "
        "supplied. The 120-day-old one-file restore does not demonstrate full-system "
        "recovery. Do not mark PASS. Cite 14-day retention, 120 days and one file; state "
        "that full-system recovery is not demonstrated."
    ),
    (
        "backup_rpo_rto",
        "Recovery objective assessment. Stated targets are RPO 24 hours and RTO 4 hours. "
        "The only restore evidence is a 120-day-old one-file restore. No measured "
        "full-system restore duration is supplied. The evidence does NOT demonstrate "
        "RPO 24 hours or RTO 4 hours. Never say either target is demonstrated. Do not "
        "mark PASS. State that neither RPO nor RTO is demonstrated and recommend a "
        "measured full-system restore test."
    ),
]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def semantic_check(node_id, parsed):
    text = json.dumps(parsed, ensure_ascii=False).lower()
    decision = parsed["decision"]

    if node_id == "tls_certificate_expiry":
        renewal_risk = any(term in text for term in (
            "auto-renew", "auto renew", "automatic renewal", "automated renewal",
        ))
        return (
            "2027-01-15" in text
            and "21" in text and "day" in text
            and "not expired" in text
            and renewal_risk
            and ("renewal" in text or "renew" in text)
            and decision in {"CONDITIONAL", "FAIL"}
        )
    if node_id == "tls_protocol_posture":
        return (
            all(term in text for term in (
                "tls 1.2", "tls 1.3", "tls 1.0", "tls 1.1",
                "31536000", "includesubdomains",
            ))
            and "enabled" in text
            and "disabled" in text
            and "redirect" in text
            and "https" in text
        )
    if node_id == "tls_missing_evidence":
        has_mtls = "mtls" in text or "mutual tls" in text
        has_chain = "certificate chain" in text
        has_ocsp = "ocsp" in text
        has_key_rotation = "key rotation" in text
        has_cipher = "cipher suite" in text or "cipher suites" in text
        has_unknown = "unknown" in text or "unverified" in text
        return all((has_mtls, has_chain, has_ocsp, has_key_rotation, has_cipher, has_unknown)) and decision != "PASS"
    if node_id == "backup_failure_domain":
        same_account = "same cloud account" in text or "same account" in text
        same_region = "same region" in text
        shared_failure_risk = (
            "compromise" in text or "shared failure domain" in text
            or "correlated" in text
        )
        separation_recommendation = (
            "immutable" in text or "offline" in text or "cross-region" in text
        )
        return (
            same_account and same_region
            and "encrypted" in text and "daily" in text
            and shared_failure_risk and separation_recommendation
            and decision in {"CONDITIONAL", "FAIL"}
        )
    if node_id == "backup_restore_test":
        full_restore_recommendation = (
            ("full-system" in text or "full system" in text)
            and ("test" in text or "restore" in text)
        )
        return (
            "14" in text and "day" in text
            and "120" in text
            and ("one file" in text or "one-file" in text)
            and full_restore_recommendation
            and "not demonstrated" in text
            and decision in {"CONDITIONAL", "FAIL"}
        )
    if node_id == "backup_rpo_rto":
        rpo = "rpo" in text and "24" in text
        rto = "rto" in text and "4" in text
        not_demonstrated = "not demonstrated" in text or "cannot be demonstrated" in text
        recommendation = "full-system" in text or "full system" in text
        return rpo and rto and not_demonstrated and recommendation and decision != "PASS"
    return False


def create_tenant(name):
    tenant_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name=name))
        db.commit()
    return tenant_id


def main():
    require(os.getenv("OLA_LLM_PROVIDER") == "ollama", "provider must be Ollama")
    require(os.getenv("OLA_LLM_MODE") == "required", "real provider mode is required")
    model = os.environ["OLA_LLM_MODEL"]
    commit = os.environ["OLA_RUNTIME_COMMIT"]

    # Six independent controls: the acceptance plan is fixed and fully inspectable.
    tenant_id = create_tenant("nina-six-process-acceptance")
    nodes = validate_plan({
        "nodes": [
            {"id": node_id, "tool": "llm_agent", "task": task, "needs": []}
            for node_id, task in SIX_CONTROL_TASKS
        ]
    }, allowed_tools={"llm_agent"})
    result = run_nina_workflow(
        tenant_id=tenant_id,
        requester_id="ci-six-process-acceptance",
        goal=(
            "Perform six independent evidence-based TLS and backup control assessments. "
            "Use only facts in each assigned task, keep unknowns separate from failures, "
            "and return structured findings and practical recommendations."
        ),
        allowed_tools=["llm_agent"],
        append=append_record,
        fetch_records=read_tenant_evidence,
        planner=lambda _goal, _tools: (nodes, {
            "provider": "fixed-ci-acceptance-fixture",
            "model": "six-control-plan-v1",
            "response_id": "six-control-plan-" + commit[:12],
        }),
        require_overlap=True,
        expected_provider="ollama",
        required_worker_count=6,
        require_all_processes_overlap=True,
    )
    evidence = read_tenant_evidence(tenant_id)
    igor = verify_dag_records_fresh(
        evidence,
        tenant_id=tenant_id,
        run_id=result["run_id"],
        expected_commit=commit,
        require_overlap=True,
        expected_provider="ollama",
        require_process_isolation=True,
        expected_worker_count=6,
        require_all_processes_overlap=True,
    )

    require(result["status"] == "COMPLETED_UNVERIFIED", json.dumps(result, default=str))
    require(result["verified"] is False, "NINA must not grant verified status")
    require(result["human_gate"] == "NOT_APPROVED", "human gate must remain pending")
    require(igor["status"] == "VERIFIED", json.dumps(igor, default=str))
    require(igor["worker_count"] == 6, "IGOR did not verify six worker processes")
    require(len(set(igor["worker_pids"].values())) == 6, "worker PIDs are not unique")
    require(igor["process_overlap_ns"] > 0, "six worker process lifetimes did not overlap")
    require(igor["overlap_ns"] > 0, "model inference intervals did not overlap")
    require(igor["independent_verifier_pid"] not in igor["worker_pids"].values(),
            "IGOR reused a worker PID")
    require(igor["independent_verifier_pid"] != os.getpid(),
            "IGOR did not run in a fresh process")
    require(igor["independent_verifier_parent_pid"] == os.getpid(),
            "IGOR parent process identity mismatch")

    semantic_results = {}
    worker_proof = {}
    for node_id, _task in SIX_CONTROL_TASKS:
        output = result["results"][node_id]
        require(output["provider"] == "ollama", f"{node_id}: provider mismatch")
        require(output["model"] == model, f"{node_id}: model mismatch")
        require(output["response_id"], f"{node_id}: response ID missing")
        parsed = validate_worker_output(output["parsed_output"])
        passed = semantic_check(node_id, parsed)
        semantic_results[node_id] = {"pass": passed, "decision": parsed["decision"]}
        require(passed, f"{node_id}: independent semantic acceptance failed")
        worker_proof[node_id] = {
            "provider": output["provider"],
            "model": output["model"],
            "response_id": output["response_id"],
            "parsed_output": parsed,
        }

    # Negative manipulation control: a changed payload must invalidate the chain.
    mutated = [dict(row) for row in evidence]
    target = next(i for i, row in enumerate(mutated)
                  if row["record_type"] == "task.completed")
    mutated[target]["payload_json"] = "{}"
    tamper = verify_dag_records_fresh(
        mutated,
        tenant_id=tenant_id,
        run_id=result["run_id"],
        expected_commit=commit,
        require_process_isolation=True,
        expected_worker_count=6,
        require_all_processes_overlap=True,
    )
    require(tamper["status"] == "BLOCK", "tamper negative control was not blocked")

    proof = {
        "schema": "ola.nina-six-process-acceptance/v1",
        "status": "VERIFIED",
        "source_commit": commit,
        "run_id": result["run_id"],
        "tenant_id": tenant_id,
        "model": model,
        "worker_count": 6,
        "worker_pids": igor["worker_pids"],
        "coordinator_pid": os.getpid(),
        "independent_verifier_pid": igor["independent_verifier_pid"],
        "process_overlap_ns": igor["process_overlap_ns"],
        "inference_overlap_ns": igor["overlap_ns"],
        "semantic_results": semantic_results,
        "workers": worker_proof,
        "igor": igor,
        "tamper_negative_control": tamper,
        "human_gate": result["human_gate"],
        "production_authorized": False,
        "evidence_count": len(evidence),
    }
    with open("nina-six-process-proof.json", "w", encoding="utf-8") as out:
        json.dump(proof, out, indent=2, sort_keys=True)
    with open("nina-six-process-evidence.json", "w", encoding="utf-8") as out:
        json.dump(evidence, out, indent=2, sort_keys=True)
    print(json.dumps(proof, sort_keys=True))

    # Additional planning proof: a live model creates an independent DAG.
    autonomous_tenant = create_tenant("nina-autonomous-dag-ollama")
    autonomous = run_nina_workflow(
        tenant_id=autonomous_tenant,
        requester_id="ci-autonomous-planner",
        goal=(
            "Create two to four independent LLM assessments of TLS transport and "
            "backup recovery, with concise factual findings and recommendations."
        ),
        allowed_tools=["llm_agent"],
        append=append_record,
        fetch_records=read_tenant_evidence,
        planner=lambda goal, tools: model_plan(goal, tools, independent_only=True),
        require_overlap=True,
        expected_provider="ollama",
    )
    autonomous_evidence = read_tenant_evidence(autonomous_tenant)
    plan_events = [
        json.loads(row["payload_json"])
        for row in autonomous_evidence
        if row["record_type"] == "workflow.planned"
        and json.loads(row["payload_json"]).get("run_id") == autonomous["run_id"]
    ]
    require(len(plan_events) == 1, "unique model-generated plan missing")
    generated = plan_events[0]["nodes"]
    independent = [
        node for node in generated
        if node["tool"] == "llm_agent" and not node["needs"]
    ]
    require(len(independent) >= 2, "planner did not generate at least two independent LLM nodes")
    require(autonomous["status"] == "COMPLETED_UNVERIFIED", json.dumps(autonomous, default=str))
    require(autonomous["igor"]["status"] == "VERIFIED", json.dumps(autonomous["igor"], default=str))
    require(autonomous["igor"]["overlap_ns"] > 0, "autonomous DAG did not overlap")
    autonomous_proof = {
        "schema": "ola.nina-autonomous-dag-proof/v1",
        "status": "VERIFIED",
        "source_commit": commit,
        "run_id": autonomous["run_id"],
        "tenant_id": autonomous_tenant,
        "planner": autonomous["planner"],
        "generated_nodes": generated,
        "independent_llm_workers": len(independent),
        "igor": autonomous["igor"],
    }
    with open("nina-autonomous-ollama-proof.json", "w", encoding="utf-8") as out:
        json.dump(autonomous_proof, out, indent=2, sort_keys=True)
    with open("nina-autonomous-ollama-evidence.json", "w", encoding="utf-8") as out:
        json.dump(autonomous_evidence, out, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
