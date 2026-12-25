"""Fresh-process IGOR verifier for the exact six-worker acceptance run."""
from __future__ import annotations

import copy
import json
import os
import re
import sys


MAX_INPUT_BYTES = 4_000_000


def main() -> int:
    raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        print(json.dumps({"ok": False, "reason": "input exceeds policy"}))
        return 2
    try:
        data = json.loads(raw.decode("utf-8"))
        from app.igor_workflow import verify_dag_records

        records = data["records"]
        tenant_id = data["tenant_id"]
        run_id = data["run_id"]
        expected_commit = data["expected_commit"]
        expected_provider = data["expected_provider"]
        require_model_digest = data["require_model_digest"]
        coordinator_pid = data["coordinator_pid"]

        model_inventory = {
            "required": require_model_digest,
            "verified": not require_model_digest,
            "model": None,
            "digest": None,
        }
        if require_model_digest:
            import httpx
            from app.agent_runtime import _validate_ollama_base_url

            completed = []
            for row in records:
                if row.get("record_type") != "task.completed":
                    continue
                try:
                    event = json.loads(row["payload_json"])
                except (KeyError, TypeError, ValueError):
                    continue
                if event.get("run_id") == run_id and isinstance(event.get("output"), dict):
                    completed.append(event["output"])
            route_configs = [
                output.get("route_config")
                for output in completed
                if isinstance(output.get("route_config"), dict)
            ]
            models = {route.get("model") for route in route_configs}
            digests = {route.get("model_digest") for route in route_configs}
            if len(route_configs) != 6 or len(models) != 1 or len(digests) != 1:
                model_inventory["reason"] = "worker route manifests do not share one pinned model digest"
            else:
                model_name = next(iter(models))
                expected_digest = next(iter(digests))
                base_url = _validate_ollama_base_url(
                    os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
                )
                with httpx.Client(
                    timeout=httpx.Timeout(timeout=15, connect=5, read=15, write=5, pool=5),
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    response = client.get(base_url + "/api/tags")
                    response.raise_for_status()
                    inventory = response.json().get("models", [])
                model_entry = next(
                    (entry for entry in inventory
                     if isinstance(entry, dict)
                     and (entry.get("name") == model_name or entry.get("model") == model_name)),
                    None,
                )
                current_digest = model_entry.get("digest") if isinstance(model_entry, dict) else None
                if isinstance(current_digest, str) and not current_digest.startswith("sha256:"):
                    current_digest = "sha256:" + current_digest
                model_inventory.update({
                    "model": model_name,
                    "digest": current_digest,
                    "verified": (
                        isinstance(expected_digest, str)
                        and re.fullmatch(r"sha256:[0-9a-f]{64}", expected_digest) is not None
                        and current_digest == expected_digest
                    ),
                })
                if not model_inventory["verified"]:
                    model_inventory["reason"] = "current Ollama model digest differs from the worker route manifest"

        report = verify_dag_records(
            records,
            tenant_id=tenant_id,
            run_id=run_id,
            expected_commit=expected_commit,
            require_overlap=True,
            expected_provider=expected_provider,
            require_process_isolation=True,
            require_worker_schema=True,
            require_semantic_pass=True,
            require_model_digest=require_model_digest,
        )

        tampered = copy.deepcopy(records)
        if not tampered:
            tamper_report = {"status": "UNKNOWN", "reason": "no evidence to mutate"}
        else:
            # Mutate a stored payload without rebuilding the chain. IGOR must
            # independently recompute the full tenant chain and block it.
            target = next(
                (row for row in tampered if row.get("record_type") == "task.completed"),
                tampered[0],
            )
            target["payload_json"] = "{}"
            tamper_report = verify_dag_records(
                tampered,
                tenant_id=tenant_id,
                run_id=run_id,
                expected_commit=expected_commit,
                require_overlap=True,
                expected_provider=expected_provider,
                require_process_isolation=True,
                require_worker_schema=True,
                require_semantic_pass=True,
                require_model_digest=require_model_digest,
            )

        worker_pids = report.get("worker_pids", [])
        checks = {
            "fresh_process": os.getpid() != os.getppid(),
            "verifier_distinct_from_coordinator": os.getpid() != coordinator_pid,
            "verifier_not_a_worker_process": os.getpid() not in set(worker_pids),
            "report_verified": report.get("status") == "VERIFIED",
            "coordinator_matches_evidence": report.get("coordinator_pid") == coordinator_pid,
            "exact_six_distinct_worker_pids": (
                report.get("worker_process_count") == 6
                and len(worker_pids) == 6
                and len(set(worker_pids)) == 6
                and all(isinstance(pid, int) and pid > 0 for pid in worker_pids)
            ),
            "real_overlap": isinstance(report.get("overlap_ns"), int) and report["overlap_ns"] > 0,
            "semantic_gate_passed": report.get("status") == "VERIFIED",
            "negative_tamper_control": tamper_report.get("status") == "BLOCK",
            "model_digest_matches_current_provider_inventory": model_inventory["verified"],
        }
        output = {
            "schema": "ola.igor-six-worker-fresh-process/v1",
            "verifier_pid": os.getpid(),
            "verifier_parent_pid": os.getppid(),
            "coordinator_pid": coordinator_pid,
            "report": report,
            "tamper_negative_control": tamper_report,
            "model_inventory": model_inventory,
            "checks": checks,
            "ok": all(checks.values()),
        }
        sys.stdout.write(json.dumps(output, sort_keys=True, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Never serialize arbitrary exception text; it may contain a prompt,
        # key or provider response fragment.
        sys.stdout.write(json.dumps({
            "schema": "ola.igor-six-worker-fresh-process/v1",
            "verifier_pid": os.getpid(),
            "ok": False,
            "error_class": type(exc).__name__,
        }))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
