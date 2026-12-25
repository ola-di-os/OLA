"""Fresh-process IGOR verifier for the exact six-worker acceptance run."""
from __future__ import annotations

import copy
import json
import os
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
        }
        output = {
            "schema": "ola.igor-six-worker-fresh-process/v1",
            "verifier_pid": os.getpid(),
            "verifier_parent_pid": os.getppid(),
            "coordinator_pid": coordinator_pid,
            "report": report,
            "tamper_negative_control": tamper_report,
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
