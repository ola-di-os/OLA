import threading
import time

import pytest

from app.workflow_engine import WorkflowEngine, WorkflowPlanError, validate_plan


def test_parallel_independent_nodes_and_dependency_barrier():
    plan = validate_plan({"nodes": [
        {"id": "a", "tool": "safe_expression", "task": "1+2", "needs": []},
        {"id": "b", "tool": "safe_expression", "task": "4*5", "needs": []},
        {"id": "join", "tool": "sha256", "task": "all done", "needs": ["a", "b"]},
    ]}, allowed_tools={"safe_expression", "sha256"})
    barrier = threading.Barrier(2, timeout=2)
    observed = []
    lock = threading.Lock()

    def execute(node, dependencies):
        if node.id in ("a", "b"):
            barrier.wait()
            time.sleep(0.02)
        with lock:
            observed.append((node.id, set(dependencies)))
        return "ok:" + node.id

    events = []
    result = WorkflowEngine(max_workers=2).run(plan, execute, events.append)
    assert result["status"] == "COMPLETED_UNVERIFIED"
    assert result["results"] == {"a": "ok:a", "b": "ok:b", "join": "ok:join"}
    assert observed[-1] == ("join", {"a", "b"})
    assert len([x for x in events if x["event"] == "task.completed"]) == 3
    assert events[-1]["event"] == "workflow.completed"


def test_invalid_dag_is_blocked_before_any_execution():
    invalid = [
        {"nodes": [{"id": "a", "task": "x", "tool": "shell", "needs": []}]},
        {"nodes": [{"id": "a", "task": "x", "tool": "sha256", "needs": ["b"]}]},
        {"nodes": [{"id": "a", "task": "x", "tool": "sha256", "needs": ["b"]},
                   {"id": "b", "task": "x", "tool": "sha256", "needs": ["a"]}]},
        {"nodes": [{"id": "a", "task": "x", "tool": "sha256", "needs": []},
                   {"id": "a", "task": "y", "tool": "sha256", "needs": []}]},
    ]
    for plan in invalid:
        with pytest.raises(WorkflowPlanError):
            validate_plan(plan, allowed_tools={"sha256"})


def test_failure_blocks_dependants_and_never_claims_verified():
    plan = validate_plan({"nodes": [
        {"id": "a", "tool": "sha256", "task": "x", "needs": []},
        {"id": "b", "tool": "sha256", "task": "y", "needs": ["a"]},
    ]}, allowed_tools={"sha256"})
    executed = []

    def execute(node, dependencies):
        executed.append(node.id)
        raise RuntimeError("boom")

    events = []
    result = WorkflowEngine(max_workers=2).run(plan, execute, events.append)
    assert result["status"] == "BLOCK"
    assert executed == ["a"]
    assert "b" not in result["results"]
    assert any(x["event"] == "task.failed" for x in events)


def test_rejects_extra_fields_and_oversized_plans():
    with pytest.raises(WorkflowPlanError):
        validate_plan({"nodes": [
            {"id": "a", "tool": "sha256", "task": "x", "needs": [], "unsafe": True}
        ]}, allowed_tools={"sha256"})
    with pytest.raises(WorkflowPlanError):
        validate_plan({"nodes": [
            {"id": f"a{i}", "tool": "sha256", "task": "x", "needs": []}
            for i in range(17)
        ]}, allowed_tools={"sha256"})


def test_workflow_deadline_blocks_downstream_and_never_claims_success():
    plan = validate_plan({"nodes": [
        {"id": "slow", "tool": "safe_expression", "task": "one", "needs": []},
        {"id": "dependent", "tool": "safe_expression", "task": "two", "needs": ["slow"]},
    ]}, allowed_tools={"safe_expression"})
    executed, events = [], []
    def execute(node, _):
        executed.append(node.id)
        if node.id == "slow":
            time.sleep(0.10)
        return "done"
    result = WorkflowEngine(max_workers=1, deadline_seconds=0.02).run(
        plan, execute, events.append)
    assert result["status"] == "BLOCK"
    assert "workflow_deadline" in result["failed"]
    assert "dependent" not in executed
    assert events[-1]["event"] == "workflow.failed"


def test_engine_preserves_real_worker_process_metadata_in_evidence():
    import os
    plan = validate_plan({"nodes": [
        {"id": "worker", "tool": "llm_agent", "task": "return a result", "needs": []},
    ]}, allowed_tools={"llm_agent"})
    events = []
    started = time.perf_counter_ns()
    finished = started + 10
    expected_pid = os.getpid() + 1000

    def execute(_node, _dependencies):
        return {
            "output": "{\\"decision\\":\\"PASS\\"}",
            "provider": "ollama",
            "model": "qwen-test",
            "response_id": "response-worker-1",
            "_worker": {
                "pid": expected_pid,
                "parent_pid": os.getpid(),
                "started_ns": started,
                "finished_ns": finished,
                "process_started_ns": started - 10,
                "process_finished_ns": finished + 10,
                "exit_code": 0,
                "execution_boundary": "process",
            },
        }

    result = WorkflowEngine(max_workers=1).run(plan, execute, events.append)
    completed = next(event for event in events if event["event"] == "task.completed")
    assert result["status"] == "COMPLETED_UNVERIFIED"
    assert completed["worker_pid"] == expected_pid
    assert completed["worker_parent_pid"] == os.getpid()
    assert completed["execution_boundary"] == "process"
    assert completed["worker_started_ns"] == started
    assert completed["worker_finished_ns"] == finished
    assert completed["worker_exit_code"] == 0


def test_engine_preserves_only_safe_structured_worker_failure_diagnostics():
    plan = validate_plan({"nodes": [
        {"id": "worker", "tool": "llm_agent", "task": "return a result", "needs": []},
    ]}, allowed_tools={"llm_agent"})
    events = []

    class SafeWorkerFailure(RuntimeError):
        diagnostic = {
            "error_code": "PROVIDER_TIMEOUT",
            "retryable": True,
            "provider": "ollama",
            "http_status": None,
        }

    def execute(_node, _dependencies):
        raise SafeWorkerFailure("do not persist arbitrary exception text")

    result = WorkflowEngine(max_workers=1).run(plan, execute, events.append)
    failed = next(event for event in events if event["event"] == "task.failed")
    assert result["status"] == "BLOCK"
    assert failed["error_class"] == "SafeWorkerFailure"
    assert failed["error_code"] == "PROVIDER_TIMEOUT"
    assert failed["retryable"] is True
    assert "do not persist" not in repr(failed)


def _process_echo(payload):
    import os
    return {"pid": os.getpid(), "parent_pid": os.getppid(), "payload": payload}


def _process_sleep(seconds):
    time.sleep(seconds)
    return {"status": "finished"}


def _process_mark_then_sleep(marker_path, seconds):
    from pathlib import Path
    Path(marker_path).write_text("provider slot acquired", encoding="utf-8")
    time.sleep(seconds)
    return {"status": "finished"}


def _process_raise_sensitive_error():
    raise RuntimeError("sensitive-prompt-and-secret-must-not-leak")


def test_fresh_process_boundary_returns_distinct_pid_and_complete_payload():
    import os
    from app.process_boundary import run_in_fresh_process

    payload = {
        "workflow_goal": "audit six controls",
        "allowed_tools": ["llm_agent"],
        "plan": [{"id": "tls", "task": "audit certificate", "needs": []}],
        "response_schema": {"type": "object"},
    }
    result = run_in_fresh_process(_process_echo, (payload,), timeout_seconds=5)
    assert result.pid != os.getpid()
    assert result.parent_pid == os.getpid()
    assert result.result["pid"] == result.pid
    assert result.result["parent_pid"] == os.getpid()
    assert result.result["payload"] == payload
    assert result.worker_metadata["execution_boundary"] == "process"
    assert result.started_ns < result.finished_ns



def test_six_distinct_worker_processes_can_wait_behind_two_provider_slots():
    import os
    from concurrent.futures import ThreadPoolExecutor
    from app.process_boundary import create_provider_slot_pool, run_in_fresh_process

    slot_pool = create_provider_slot_pool(2)
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [
                pool.submit(
                    run_in_fresh_process,
                    _process_sleep,
                    (2,),
                    timeout_seconds=12,
                    slot_pool=slot_pool,
                )
                for _ in range(6)
            ]
            results = [future.result(timeout=15) for future in futures]

        pids = [result.pid for result in results]
        assert len(pids) == 6
        assert len(set(pids)) == 6
        assert all(result.parent_pid == os.getpid() for result in results)
        assert min(result.process_finished_ns for result in results) > max(
            result.process_started_ns for result in results
        )
        intervals = [(result.started_ns, result.finished_ns) for result in results]
        overlap = max(
            min(a_end, b_end) - max(a_start, b_start)
            for index, (a_start, a_end) in enumerate(intervals)
            for b_start, b_end in intervals[index + 1:]
        )
        assert overlap > 0
    finally:
        slot_pool.cleanup()


def test_provider_concurrency_pool_is_shared_across_independent_workflows(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.process_boundary import create_provider_slot_pool, run_in_fresh_process

    shared_dir = str(tmp_path / "global-provider-slots")
    pool_a = create_provider_slot_pool(2, shared=True, directory=shared_dir)
    pool_b = create_provider_slot_pool(2, shared=True, directory=shared_dir)
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(
                    run_in_fresh_process,
                    _process_sleep,
                    (0.5,),
                    timeout_seconds=5,
                    slot_pool=pool_a if index % 2 == 0 else pool_b,
                )
                for index in range(4)
            ]
            results = [future.result(timeout=8) for future in futures]

        assert len({result.pid for result in results}) == 4
        points = []
        for result in results:
            points.append((result.started_ns, 1))
            points.append((result.finished_ns, -1))
        active = maximum = 0
        for _timestamp, change in sorted(points, key=lambda item: (item[0], item[1])):
            active += change
            maximum = max(maximum, active)
        assert maximum <= 2
        assert 1 <= maximum <= 2
    finally:
        pool_a.cleanup()
        pool_b.cleanup()


def test_killed_worker_releases_provider_slot_for_following_worker(tmp_path):
    from app.process_boundary import (
        ProcessBoundaryError,
        create_provider_slot_pool,
        run_in_fresh_process,
    )

    slot_pool = create_provider_slot_pool(1)
    marker = str(tmp_path / "slot-acquired.txt")
    try:
        with pytest.raises(ProcessBoundaryError) as caught:
            run_in_fresh_process(
                _process_mark_then_sleep, (marker, 8),
                timeout_seconds=4, slot_pool=slot_pool,
            )
        assert caught.value.diagnostic["error_code"] == "WORKER_PROCESS_TIMEOUT"
        assert (tmp_path / "slot-acquired.txt").is_file()

        completed = run_in_fresh_process(
            _process_echo, ({"check": "slot-released"},),
            timeout_seconds=5, slot_pool=slot_pool,
        )
        assert completed.result["payload"] == {"check": "slot-released"}
    finally:
        slot_pool.cleanup()


def _process_exit(code):
    import os
    os._exit(code)


def test_process_boundary_failure_diagnostic_retains_selected_provider(monkeypatch):
    from app.process_boundary import ProcessBoundaryError, run_in_fresh_process

    monkeypatch.setenv("OLA_LLM_PROVIDER", "ollama")
    with pytest.raises(ProcessBoundaryError) as caught:
        run_in_fresh_process(_process_raise_sensitive_error, (), timeout_seconds=5)
    assert caught.value.diagnostic["provider"] == "ollama"
    assert caught.value.diagnostic["error_code"] == "WORKER_EXECUTION_ERROR"
    assert "sensitive-prompt" not in repr(caught.value.diagnostic)


def test_process_boundary_records_abnormal_child_exit_code():
    from app.process_boundary import ProcessBoundaryError, run_in_fresh_process

    with pytest.raises(ProcessBoundaryError) as caught:
        run_in_fresh_process(_process_exit, (17,), timeout_seconds=5)
    assert caught.value.diagnostic["error_code"] == "WORKER_PROCESS_EXIT"
    assert caught.value.diagnostic["exit_code"] == 17
    assert caught.value.diagnostic["termination_signal"] is None


def test_fresh_process_boundary_terminates_timed_out_worker():
    from app.process_boundary import ProcessBoundaryError, run_in_fresh_process

    with pytest.raises(ProcessBoundaryError) as caught:
        run_in_fresh_process(_process_sleep, (5,), timeout_seconds=0.1)
    assert caught.value.diagnostic["error_code"] == "WORKER_PROCESS_TIMEOUT"
    assert caught.value.diagnostic["worker_pid"] is not None


def test_fresh_process_boundary_redacts_untrusted_exception_text():
    from app.process_boundary import ProcessBoundaryError, run_in_fresh_process

    with pytest.raises(ProcessBoundaryError) as caught:
        run_in_fresh_process(_process_raise_sensitive_error, (), timeout_seconds=5)
    assert caught.value.diagnostic["error_code"] == "WORKER_EXECUTION_ERROR"
    assert caught.value.diagnostic["error_type"] == "RuntimeError"
    assert "sensitive-prompt" not in repr(caught.value.diagnostic)


@pytest.mark.parametrize("deadline", [None, 0, -5, float("nan"), float("inf"), True])
def test_invalid_workflow_deadline_fails_closed(deadline):
    with pytest.raises(ValueError, match="workflow deadline"):
        WorkflowEngine(deadline_seconds=deadline)
