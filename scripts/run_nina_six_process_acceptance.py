"""Real-provider six-worker NINA acceptance and fresh-process IGOR proof."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid


def _write_json(path: Path, value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def main() -> int:
    if os.getenv("OLA_LLM_MODE") != "required":
        raise RuntimeError("OLA_LLM_MODE=required is mandatory for real six-worker acceptance")
    if not os.getenv("OLA_LLM_PROVIDER") or not (
        os.getenv("OLA_LLM_MODEL") or os.getenv("OLLAMA_MODEL")
    ):
        raise RuntimeError("a real provider and exact model identifier must be configured")
    provider = os.environ["OLA_LLM_PROVIDER"].strip().lower()
    if provider not in {"openai", "ollama"}:
        raise RuntimeError("six-worker acceptance supports only the explicit OpenAI and Ollama adapters")
    configured_model = os.getenv("OLA_LLM_MODEL") or (
        os.getenv("OLLAMA_MODEL") if provider == "ollama" else None
    )
    model_digest = None
    if provider == "ollama":
        import httpx
        from app.agent_runtime import _validate_ollama_base_url

        acceptance_model = os.getenv("OLA_SIX_WORKER_ACCEPTANCE_MODEL", "qwen2.5:3b")
        base_url = _validate_ollama_base_url(
            os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
        )
        timeout = httpx.Timeout(
            timeout=900,
            connect=5,
            read=900,
            write=60,
            pool=5,
        )
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            pull = client.post(
                base_url + "/api/pull",
                json={"name": acceptance_model, "stream": False},
            )
            pull.raise_for_status()
            pull_result = pull.json()
            if pull_result.get("status") != "success":
                raise RuntimeError("the exact six-worker Ollama model pull was not confirmed")
            inventory = client.get(base_url + "/api/tags")
            inventory.raise_for_status()
            models = inventory.json().get("models", [])
        match = next(
            (item for item in models
             if item.get("name") == acceptance_model
             or item.get("model") == acceptance_model),
            None,
        )
        digest_value = match.get("digest") if isinstance(match, dict) else None
        if not isinstance(digest_value, str):
            raise RuntimeError("Ollama did not return a digest for the acceptance model")
        model_digest = digest_value if digest_value.startswith("sha256:") else "sha256:" + digest_value
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", model_digest):
            raise RuntimeError("Ollama returned a malformed model digest")
        configured_model = acceptance_model
        os.environ["OLA_LLM_MODEL"] = acceptance_model
        os.environ["OLLAMA_MODEL"] = acceptance_model
    if not configured_model:
        raise RuntimeError("an explicit provider model is required for six-worker acceptance")

    routes = {
        "schema": "ola.model-routes/v1",
        "routes": {
            "*": {
                "provider": provider,
                "model": configured_model,
                "timeout_seconds": 600,
                "model_digest": model_digest,
            }
        },
    }
    if provider == "ollama":
        routes["routes"]["*"].update({
            "num_predict": 512,
            "num_ctx": 2048,
        })
    # The acceptance run pins its route manifest; no inherited wildcard
    # configuration may silently change a worker's provider or model.
    os.environ["OLA_MODEL_ROUTES_JSON"] = json.dumps(
        routes, sort_keys=True, separators=(",", ":")
    )

    from app.database import SessionLocal
    from app.main import append_record, read_tenant_evidence
    from app.models import Tenant
    from app.nina_acceptance import six_worker_plan, validate_six_worker_semantics
    from app.nina_workflow import run_nina_workflow
    from app.runtime_provenance import runtime_source_commit
    from app.workflow_engine import validate_plan

    source_commit = runtime_source_commit()
    if not isinstance(source_commit, str) or len(source_commit) != 40:
        raise RuntimeError("exact runtime source identity is unavailable")

    tenant_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="nina-six-process-acceptance"))
        db.commit()

    nodes = validate_plan(
        six_worker_plan(),
        allowed_tools={"llm_agent"},
        max_nodes=6,
    )
    plan_provenance = {
        "provider": "fixed-acceptance-matrix",
        "model": "ola.nina-six-worker-semantics/v1",
        "response_id": "six-control-plan-" + source_commit[:12],
        "source": "versioned deterministic acceptance scenario",
    }

    result = run_nina_workflow(
        tenant_id=tenant_id,
        requester_id="six-process-acceptance",
        goal=(
            "Perform six independent, evidence-based control assessments. "
            "Each worker receives the complete mission plan and its own assigned task. "
            "Return only the strict OLA NINA worker response schema. "
            "Never upgrade unknown evidence into PASS."
        ),
        allowed_tools=["llm_agent"],
        append=append_record,
        fetch_records=read_tenant_evidence,
        planner=lambda _goal, _tools: (nodes, plan_provenance),
        require_overlap=True,
        expected_provider=provider,
        max_workers=6,
        worker_timeout_seconds=600,
        workflow_deadline_seconds=1800,
        structured_output=True,
        result_validator=validate_six_worker_semantics,
        require_model_digest=(provider == "ollama"),
    )

    records = read_tenant_evidence(tenant_id)
    igor_in_workflow = result.get("igor", {})
    coordinator_pid = igor_in_workflow.get("coordinator_pid")
    if not isinstance(coordinator_pid, int):
        planned = [
            json.loads(row["payload_json"])
            for row in records
            if row.get("record_type") == "workflow.planned"
            and json.loads(row["payload_json"]).get("run_id") == result.get("run_id")
        ]
        coordinator_pid = planned[0].get("coordinator_pid") if len(planned) == 1 else None

    proof = {
        "schema": "ola.nina-six-process-acceptance/v1",
        "source_commit": source_commit,
        "tenant_id": tenant_id,
        "run_id": result.get("run_id"),
        "workflow_status": result.get("status"),
        "semantic_validation": result.get("semantic_validation"),
        "igor_in_workflow": igor_in_workflow,
        "planner_provenance": result.get("planner"),
        "worker_results": {
            node_id: {
                "provider": value.get("provider"),
                "model": value.get("model"),
                "served_model": value.get("served_model"),
                "response_id": value.get("response_id"),
                "route_id": value.get("route_id"),
                "route_config": value.get("route_config"),
                "route_config_digest": value.get("route_config_digest"),
                "response_schema_id": value.get("response_schema_id"),
                "raw_output_sha256": value.get("raw_output_sha256"),
            }
            for node_id, value in result.get("results", {}).items()
            if isinstance(value, dict)
        },
        "worker_count": len(result.get("results", {})),
        "failed": result.get("failed"),
        "skipped": result.get("skipped"),
        "coordinator_pid": coordinator_pid,
        "evidence_count": len(records),
    }

    verifier_path = Path(__file__).with_name("verify_nina_six_process_igor.py")
    verifier_env = dict(os.environ)
    project_root = str(Path(__file__).resolve().parents[1])
    verifier_env["PYTHONPATH"] = project_root + os.pathsep + verifier_env.get("PYTHONPATH", "")
    verifier = subprocess.run(
        [sys.executable, str(verifier_path)],
        input=json.dumps({
            "records": records,
            "tenant_id": tenant_id,
            "run_id": result.get("run_id"),
            "expected_commit": source_commit,
            "expected_provider": provider,
            "require_model_digest": (provider == "ollama"),
            "coordinator_pid": coordinator_pid,
        }).encode("utf-8"),
        capture_output=True,
        timeout=120,
        env=verifier_env,
        shell=False,
        check=False,
    )
    if verifier.returncode != 0:
        raise RuntimeError("fresh IGOR process failed closed: " + type(RuntimeError).__name__)
    fresh_igor = json.loads(verifier.stdout.decode("utf-8"))
    proof["fresh_igor"] = fresh_igor

    evidence_path = Path("nina-six-process-evidence.json")
    proof_path = Path("nina-six-process-proof.json")
    evidence_sha256 = _write_json(evidence_path, records)
    proof["evidence_sha256"] = evidence_sha256
    proof_sha256 = _write_json(proof_path, proof)
    print(json.dumps({
        "status": "PASS" if fresh_igor.get("ok") and result.get("status") == "COMPLETED_UNVERIFIED" else "FAIL",
        "run_id": result.get("run_id"),
        "source_commit": source_commit,
        "worker_count": len(result.get("results", {})),
        "workflow_status": result.get("status"),
        "semantic_status": (result.get("semantic_validation") or {}).get("status"),
        "in_workflow_igor": igor_in_workflow.get("status"),
        "fresh_igor_ok": fresh_igor.get("ok"),
        "fresh_verifier_pid": fresh_igor.get("verifier_pid"),
        "coordinator_pid": coordinator_pid,
        "tamper_negative_control": (fresh_igor.get("tamper_negative_control") or {}).get("status"),
        "evidence_sha256": evidence_sha256,
        "proof_sha256": proof_sha256,
        "checks": fresh_igor.get("checks"),
    }, ensure_ascii=False, sort_keys=True))

    return 0 if fresh_igor.get("ok") and result.get("status") == "COMPLETED_UNVERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
