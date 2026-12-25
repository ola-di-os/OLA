"""Bounded one-task-per-process execution boundary.

The coordinator owns persistence and scheduling. Child processes receive only
explicit arguments and return a bounded, JSON-serializable result envelope.
Arbitrary exception text is never persisted.
"""
from dataclasses import dataclass
import json
import multiprocessing
import os
import shutil
import signal
import tempfile
import time


MAX_PROCESS_RESULT_BYTES = 65536
MAX_PROCESS_INPUT_BYTES = 4 * 1024 * 1024
MAX_PROCESS_TIMEOUT_SECONDS = 900


@dataclass(frozen=True)
class ProcessResult:
    result: object
    pid: int
    parent_pid: int
    started_ns: int
    finished_ns: int
    process_started_ns: int
    process_finished_ns: int
    exit_code: int

    @property
    def worker_metadata(self):
        return {
            "pid": self.pid,
            "parent_pid": self.parent_pid,
            "started_ns": self.started_ns,
            "finished_ns": self.finished_ns,
            "process_started_ns": self.process_started_ns,
            "process_finished_ns": self.process_finished_ns,
            "exit_code": self.exit_code,
            "execution_boundary": "process",
        }


@dataclass(frozen=True)
class ProviderSlotPool:
    """Cross-platform OS file-lock pool; locks are released if a worker dies."""
    directory: str
    slots: int
    owned: bool = True

    def cleanup(self):
        if self.owned:
            shutil.rmtree(self.directory, ignore_errors=True)


def create_provider_slot_pool(slots, *, shared=False, directory=None):
    if (isinstance(slots, bool) or not isinstance(slots, int)
            or not 1 <= slots <= 6):
        raise ValueError("provider slot count outside policy")
    if not isinstance(shared, bool):
        raise ValueError("shared pool flag must be boolean")
    owned = not shared
    if shared:
        directory = directory or os.getenv(
            "OLA_PROVIDER_SLOT_POOL_DIR",
            os.path.join(tempfile.gettempdir(), "ola-provider-slots"),
        )
        if not isinstance(directory, str) or not os.path.isabs(directory):
            raise ValueError("shared provider slot directory must be an absolute path")
        os.makedirs(directory, mode=0o700, exist_ok=True)
        if os.path.islink(directory):
            raise ValueError("shared provider slot directory cannot be a symlink")
        if os.name != "nt":
            os.chmod(directory, 0o700)
    else:
        directory = tempfile.mkdtemp(prefix="ola-provider-slots-")
    try:
        for index in range(slots):
            path = os.path.join(directory, f"slot-{index}.lock")
            if os.path.islink(path):
                raise ValueError("provider slot lock cannot be a symlink")
            try:
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                descriptor = None
            if descriptor is not None:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(b"\\0")
            if os.name != "nt":
                os.chmod(path, 0o600)
    except Exception:
        if owned:
            shutil.rmtree(directory, ignore_errors=True)
        raise
    return ProviderSlotPool(directory=directory, slots=slots, owned=owned)


def _try_lock_slot(stream):
    stream.seek(0)
    if os.name == "nt":
        import msvcrt
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _release_slot(stream):
    try:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        stream.close()


def _acquire_provider_slot(directory, slots):
    if not directory or not isinstance(slots, int) or not 1 <= slots <= 6:
        raise RuntimeError("provider slot pool is unavailable")
    paths = [os.path.join(directory, f"slot-{index}.lock") for index in range(slots)]
    while True:
        for path in paths:
            try:
                stream = open(path, "r+b", buffering=0)
            except OSError:
                raise RuntimeError("provider slot lock file unavailable") from None
            if _try_lock_slot(stream):
                return stream
            stream.close()
        time.sleep(0.01)


class ProcessBoundaryError(RuntimeError):
    def __init__(self, code, *, error_type="ProcessBoundaryError",
                 error_module=__name__, retryable=False, worker_pid=None,
                 worker_parent_pid=None, http_status=None,
                 exit_code=None, termination_signal=None, provider=None):
        super().__init__(code)
        self.diagnostic = {
            "error_code": code,
            "error_type": error_type,
            "error_module": error_module,
            "retryable": bool(retryable),
            "provider": provider if provider is not None else os.getenv("OLA_LLM_PROVIDER"),
            "http_status": http_status,
            "worker_pid": worker_pid,
            "worker_parent_pid": worker_parent_pid,
            "execution_boundary": "process" if worker_pid else None,
            "exit_code": exit_code,
            "termination_signal": termination_signal,
        }


def _error_envelope(exc):
    error_type = type(exc).__name__
    error_module = type(exc).__module__
    code = "WORKER_EXECUTION_ERROR"
    retryable = False
    http_status = None

    supplied = getattr(exc, "diagnostic", None)
    provider = os.getenv("OLA_LLM_PROVIDER")
    if isinstance(supplied, dict):
        code = supplied.get("error_code", code)
        retryable = supplied.get("retryable") is True
        status = supplied.get("http_status")
        supplied_provider = supplied.get("provider")
        if isinstance(supplied_provider, str) and supplied_provider:
            provider = supplied_provider
        if isinstance(status, int) and not isinstance(status, bool):
            http_status = status
    elif error_module.startswith("httpx"):
        if "Timeout" in error_type:
            code, retryable = "PROVIDER_TIMEOUT", True
        elif error_type == "HTTPStatusError":
            code, retryable = "PROVIDER_HTTP_ERROR", True
            response = getattr(exc, "response", None)
            status = getattr(response, "status_code", None)
            if isinstance(status, int) and not isinstance(status, bool):
                http_status = status
        elif error_type.endswith("Error"):
            code, retryable = "PROVIDER_TRANSPORT_ERROR", True

    return {
        "ok": False,
        "error_code": code,
        "error_type": error_type,
        "error_module": error_module,
        "retryable": retryable,
        "http_status": http_status,
        "provider": provider,
    }


def _child_entry(connection, target, args, slot_directory, slot_count, max_result_bytes):
    process_started_ns = time.perf_counter_ns()
    slot_handle = None
    started_ns = None
    finished_ns = None
    try:
        if slot_directory is not None:
            slot_handle = _acquire_provider_slot(slot_directory, slot_count)
        started_ns = time.perf_counter_ns()
        try:
            result = target(*args)
            try:
                encoded = json.dumps(
                    result, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"), allow_nan=False,
                ).encode("utf-8")
            except (TypeError, ValueError, OverflowError):
                envelope = {
                    "ok": False,
                    "error_code": "WORKER_RESULT_NOT_JSON",
                    "error_type": "WorkerResultNotJSON",
                    "error_module": __name__,
                    "retryable": False,
                    "http_status": None,
                }
            else:
                if len(encoded) > max_result_bytes:
                    envelope = {
                        "ok": False,
                        "error_code": "WORKER_RESULT_TOO_LARGE",
                        "error_type": "WorkerResultTooLarge",
                        "error_module": __name__,
                        "retryable": False,
                        "http_status": None,
                    }
                else:
                    envelope = {"ok": True, "result": result}
        except BaseException as exc:
            envelope = _error_envelope(exc)
        finished_ns = time.perf_counter_ns()
        envelope.update({
            "pid": os.getpid(),
            "parent_pid": os.getppid(),
            "started_ns": started_ns,
            "finished_ns": finished_ns,
            "process_started_ns": process_started_ns,
        })
        connection.send(envelope)
    finally:
        if slot_handle is not None:
            _release_slot(slot_handle)
        connection.close()


def run_in_fresh_process(target, args=(), *, timeout_seconds=300,
                         max_result_bytes=MAX_PROCESS_RESULT_BYTES,
                         slot_pool=None):
    """Run exactly one target invocation in a new OS process.

    An optional OS file-lock pool limits active provider calls without
    reducing the number of distinct worker processes. The kernel releases a
    lock if its owner exits unexpectedly, so timeouts cannot leak provider
    capacity. The execution interval excludes slot wait; process lifetime
    includes it. Both intervals are independently reported.
    """
    if not callable(target):
        raise TypeError("process target must be callable")
    if not isinstance(args, tuple):
        raise TypeError("process arguments must be a tuple")
    try:
        encoded_args = json.dumps(
            args, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        raise ProcessBoundaryError(
            "WORKER_INPUT_NOT_JSON", error_type="WorkerInputNotJSON"
        ) from None
    if len(encoded_args) > MAX_PROCESS_INPUT_BYTES:
        raise ProcessBoundaryError(
            "WORKER_INPUT_TOO_LARGE", error_type="WorkerInputTooLarge"
        )
    if (isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds <= 0
            or timeout_seconds > MAX_PROCESS_TIMEOUT_SECONDS):
        raise ValueError("process timeout outside policy")
    if (isinstance(max_result_bytes, bool) or not isinstance(max_result_bytes, int)
            or not 1 <= max_result_bytes <= MAX_PROCESS_RESULT_BYTES):
        raise ValueError("process result limit outside policy")
    if slot_pool is not None:
        if (not isinstance(slot_pool, ProviderSlotPool)
                or not isinstance(slot_pool.directory, str)
                or not os.path.isdir(slot_pool.directory)
                or isinstance(slot_pool.slots, bool)
                or not isinstance(slot_pool.slots, int)
                or not 1 <= slot_pool.slots <= 6):
            raise ValueError("provider slot pool outside policy")
        slot_directory, slot_count = slot_pool.directory, slot_pool.slots
    else:
        slot_directory, slot_count = None, 0

    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_child_entry,
        args=(send, target, args, slot_directory, slot_count, max_result_bytes),
        name="ola-isolated-worker",
        daemon=True,
    )
    try:
        process.start()
    except Exception as exc:
        receive.close()
        send.close()
        raise ProcessBoundaryError(
            "WORKER_SPAWN_FAILED", error_type=type(exc).__name__,
            error_module=type(exc).__module__,
        ) from None
    send.close()
    worker_pid = process.pid
    coordinator_pid = os.getpid()
    deadline = time.monotonic() + float(timeout_seconds)
    envelope = None
    while time.monotonic() < deadline:
        if receive.poll(min(0.05, max(0.0, deadline - time.monotonic()))):
            try:
                envelope = receive.recv()
            except (EOFError, OSError):
                envelope = None
            break
        if not process.is_alive():
            break

    if envelope is None:
        timed_out = process.is_alive()
        if timed_out:
            process.terminate()
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
        else:
            process.join(timeout=0.1)
        receive.close()
        exit_code = process.exitcode
        termination_signal = None
        if isinstance(exit_code, int) and exit_code < 0:
            try:
                termination_signal = signal.Signals(-exit_code).name
            except ValueError:
                termination_signal = f"SIG{abs(exit_code)}"
        code = (
            "WORKER_PROCESS_TIMEOUT" if timed_out
            else "WORKER_PROCESS_TERMINATED" if termination_signal
            else "WORKER_PROCESS_EXIT"
        )
        error_type = (
            "TimeoutError" if timed_out
            else "WorkerTerminated" if termination_signal
            else "WorkerExited"
        )
        raise ProcessBoundaryError(
            code, error_type=error_type,
            retryable=timed_out, worker_pid=worker_pid,
            worker_parent_pid=coordinator_pid,
            exit_code=exit_code,
            termination_signal=termination_signal,
        )

    receive.close()
    process.join(timeout=2)
    if process.is_alive():
        process.terminate()
        process.join(timeout=2)
    process_finished_ns = time.perf_counter_ns()
    if process.exitcode != 0:
        raise ProcessBoundaryError(
            "WORKER_PROCESS_EXIT", error_type="WorkerExited",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        )
    if not isinstance(envelope, dict) or envelope.get("pid") != worker_pid:
        raise ProcessBoundaryError(
            "WORKER_PROCESS_IDENTITY_MISMATCH", error_type="WorkerIdentityMismatch",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        )
    if envelope.get("parent_pid") != coordinator_pid:
        raise ProcessBoundaryError(
            "WORKER_PARENT_IDENTITY_MISMATCH", error_type="WorkerParentMismatch",
            worker_pid=worker_pid, worker_parent_pid=envelope.get("parent_pid"),
        )
    if envelope.get("ok") is not True:
        raise ProcessBoundaryError(
            envelope.get("error_code", "WORKER_EXECUTION_ERROR"),
            error_type=envelope.get("error_type", "WorkerExecutionError"),
            error_module=envelope.get("error_module", __name__),
            retryable=envelope.get("retryable") is True,
            worker_pid=worker_pid,
            worker_parent_pid=coordinator_pid,
            http_status=envelope.get("http_status"),
            provider=envelope.get("provider"),
        )

    intervals = (
        envelope.get("started_ns"), envelope.get("finished_ns"),
        envelope.get("process_started_ns"),
    )
    if any(not isinstance(value, int) or isinstance(value, bool) for value in intervals):
        raise ProcessBoundaryError(
            "WORKER_TIMING_INVALID", error_type="WorkerTimingInvalid",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        )
    started_ns, finished_ns, process_started_ns = intervals
    if not (process_started_ns <= started_ns < finished_ns <= process_finished_ns):
        raise ProcessBoundaryError(
            "WORKER_TIMING_INVALID", error_type="WorkerTimingInvalid",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        )
    try:
        encoded = json.dumps(
            envelope.get("result"), ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        raise ProcessBoundaryError(
            "WORKER_RESULT_NOT_JSON", error_type="WorkerResultNotJSON",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        ) from None
    if len(encoded) > max_result_bytes:
        raise ProcessBoundaryError(
            "WORKER_RESULT_TOO_LARGE", error_type="WorkerResultTooLarge",
            worker_pid=worker_pid, worker_parent_pid=coordinator_pid,
        )
    return ProcessResult(
        result=envelope["result"],
        pid=worker_pid,
        parent_pid=coordinator_pid,
        started_ns=started_ns,
        finished_ns=finished_ns,
        process_started_ns=process_started_ns,
        process_finished_ns=process_finished_ns,
        exit_code=process.exitcode,
    )
