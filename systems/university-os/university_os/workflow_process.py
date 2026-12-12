"""Contained process execution for University OS workflows.

This is intentionally workflow-specific, not a general job runtime.  It gives
long-running workflow children four properties the old ``subprocess.run`` path
did not have:

* one owned process tree;
* a real deadline;
* bounded stdout/stderr buffering;
* explicit termination verification.

On Windows the child is assigned to a Job Object with
``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``.  Other platforms use a new process
session/process group.  If containment cannot be established, the result says
so instead of claiming the descendants were stopped.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
from collections import deque
from ctypes import wintypes

DEFAULT_OUTPUT_LIMIT = 256 * 1024
DEFAULT_GRACE_SEC = 1.0


class WorkflowProcessError(RuntimeError):
    def __init__(self, message: str, *, failure_code: str = "PROCESS_CRASH",
                 process: dict | None = None):
        super().__init__(message)
        self.failure_code = failure_code
        self.process = process or {}


class _WindowsJob:
    """Small Win32 Job Object wrapper used only for owned workflow processes."""

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        pass

    _ExtendedLimits._fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]

    def __init__(self):
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        self.handle = self.kernel32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        info = self._ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = self.kernel32.SetInformationJobObject(
            self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)  # ExtendedLimitInformation
        )
        if not ok:
            self.close()
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")

    def assign(self, process: subprocess.Popen) -> bool:
        handle = getattr(process, "_handle", None)
        if not handle:
            return False
        return bool(self.kernel32.AssignProcessToJobObject(
            self.handle, wintypes.HANDLE(int(handle))
        ))

    def process_ids(self) -> list[int]:
        size = 64 * 1024
        buf = ctypes.create_string_buffer(size)
        returned = wintypes.DWORD()
        ok = self.kernel32.QueryInformationJobObject(
            self.handle, self.JOB_OBJECT_BASIC_PROCESS_ID_LIST,
            ctypes.byref(buf), size, ctypes.byref(returned),
        )
        if not ok:
            return []
        count = ctypes.c_ulong.from_buffer(buf, 4).value
        offset = 8
        step = ctypes.sizeof(ctypes.c_size_t)
        out = []
        for i in range(min(int(count), 4096)):
            value = ctypes.c_size_t.from_buffer(buf, offset + i * step).value
            if value:
                out.append(int(value))
        return out

    def terminate(self, exit_code: int = 1) -> bool:
        return bool(self.kernel32.TerminateJobObject(self.handle, int(exit_code)))

    def close(self) -> None:
        if getattr(self, "handle", None):
            try:
                self.kernel32.CloseHandle(self.handle)
            finally:
                self.handle = None


def _creation_time_windows(pid: int) -> float | None:
    if os.name != "nt" or not pid:
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        class FILETIME(ctypes.Structure):
            _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]
        created = FILETIME()
        exited = FILETIME()
        kernel = FILETIME()
        user = FILETIME()
        if not kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited),
            ctypes.byref(kernel), ctypes.byref(user),
        ):
            return None
        ticks = (int(created.high) << 32) | int(created.low)
        return ticks / 10_000_000.0
    finally:
        kernel32.CloseHandle(handle)


def process_identity(pid: int) -> dict:
    return {
        "pid": int(pid or 0),
        "creation_time": _creation_time_windows(int(pid or 0)),
    }


def process_alive(pid: int, creation_time: float | None = None) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                code = wintypes.DWORD()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                if code.value != 259:  # STILL_ACTIVE
                    return False
            finally:
                kernel32.CloseHandle(handle)
        except OSError:
            return False
        if creation_time is not None:
            actual = _creation_time_windows(int(pid))
            return actual is not None and abs(actual - float(creation_time)) < 0.01
        return True
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


class _BoundedReader(threading.Thread):
    def __init__(self, stream, limit: int):
        super().__init__(daemon=True)
        self.stream = stream
        self.limit = max(1024, int(limit))
        self.chunks = deque()
        self.size = 0
        self.truncated = False

    def run(self) -> None:
        try:
            while True:
                chunk = self.stream.readline()
                if not chunk:
                    break
                data = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8", "replace")
                if self.size >= self.limit:
                    self.truncated = True
                    continue
                room = self.limit - self.size
                if len(data) > room:
                    data = data[:room]
                    self.truncated = True
                self.chunks.append(data)
                self.size += len(data)
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        return b"".join(self.chunks).decode("utf-8", "replace")


def _taskkill_tree(pid: int) -> bool:
    if os.name != "nt" or not pid:
        return False
    try:
        result = subprocess.run(
            ["taskkill.exe", "/PID", str(int(pid)), "/T", "/F"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_managed_process(
    argv: list[str],
    *,
    cwd: str,
    timeout_sec: int = 900,
    on_start=None,
    on_heartbeat=None,
    heartbeat_sec: float = 10.0,
    output_limit: int = DEFAULT_OUTPUT_LIMIT,
    cancel_event=None,
) -> dict:
    """Run one contained process and return a verifiable terminal record."""
    job = None
    creationflags = 0
    startupinfo = None
    kwargs = {}
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        creationflags = (
            getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
        )
        kwargs.update(startupinfo=startupinfo, creationflags=creationflags)
    else:
        kwargs["start_new_session"] = True

    proc = subprocess.Popen(
        argv, cwd=cwd, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        **kwargs,
    )
    started = time.time()
    owned = process_identity(proc.pid)
    containment = "process_group"
    job_assigned = False
    if os.name == "nt":
        try:
            job = _WindowsJob()
            job_assigned = job.assign(proc)
            containment = "windows_job_object" if job_assigned else "taskkill_fallback"
        except OSError:
            job = None
            containment = "taskkill_fallback"
    if on_start:
        on_start({**owned, "containment": containment,
                  "deadline_at": started + max(1, int(timeout_sec))})

    out_reader = _BoundedReader(proc.stdout, output_limit)
    err_reader = _BoundedReader(proc.stderr, output_limit)
    out_reader.start()
    err_reader.start()
    next_beat = time.monotonic() + max(1.0, float(heartbeat_sec))
    deadline = time.monotonic() + max(1, int(timeout_sec))
    termination_intent = ""
    graceful = False
    force = False
    while True:
        code = proc.poll()
        if code is not None:
            break
        now = time.monotonic()
        if on_heartbeat and now >= next_beat:
            on_heartbeat()
            next_beat = now + max(1.0, float(heartbeat_sec))
        if cancel_event is not None and cancel_event.is_set():
            termination_intent = "cancelled"
            break
        if now >= deadline:
            termination_intent = "timeout"
            break
        time.sleep(0.05)

    if termination_intent:
        graceful = True
        try:
            proc.terminate()
        except OSError:
            pass
        try:
            proc.wait(timeout=DEFAULT_GRACE_SEC)
        except subprocess.TimeoutExpired:
            force = True
            if job and job_assigned:
                job.terminate(1)
            elif os.name == "nt":
                _taskkill_tree(proc.pid)
            else:
                try:
                    os.killpg(os.getpgid(proc.pid), 9)
                except OSError:
                    try:
                        proc.kill()
                    except OSError:
                        pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass

    # Any descendant left after the parent exits is still owned by this attempt.
    owned_before = list(job.process_ids()) if job and job_assigned else []
    if job and job_assigned:
        remaining = job.process_ids()
        if remaining:
            force = True
            job.terminate(1)
            time.sleep(0.2)
        after = job.process_ids()
        confirmed = len(after) == 0
    else:
        remaining = []
        after = owned_before
        if os.name == "nt":
            _taskkill_tree(proc.pid)
            confirmed = not process_alive(proc.pid, owned.get("creation_time"))
        else:
            try:
                os.killpg(os.getpgid(proc.pid), 9)
            except OSError:
                pass
            confirmed = not process_alive(proc.pid, owned.get("creation_time"))

    out_reader.join(timeout=2)
    err_reader.join(timeout=2)
    proc.stdout.close()
    proc.stderr.close()
    if job:
        job.close()
    exit_code = proc.returncode
    if termination_intent:
        termination_state = (
            "force_terminated_verified" if confirmed else "termination_unconfirmed"
        )
    elif confirmed:
        termination_state = "exited_verified"
    else:
        termination_state = "termination_unconfirmed"
    return {
        "pid": proc.pid,
        "parent_pid": os.getpid(),
        "creation_time": owned.get("creation_time"),
        "containment": containment,
        "containment_verified": bool(confirmed),
        "owned_pids_before_cleanup": owned_before,
        "owned_pids_after_cleanup": after,
        "remaining_pids": remaining,
        "termination_intent": termination_intent,
        "graceful_attempted": graceful,
        "forced": force,
        "termination_state": termination_state,
        "termination_confirmed": bool(confirmed),
        "exit_code": exit_code,
        "timed_out": termination_intent == "timeout",
        "cancelled": termination_intent == "cancelled",
        "stdout": out_reader.text(),
        "stderr": err_reader.text(),
        "stdout_truncated": out_reader.truncated,
        "stderr_truncated": err_reader.truncated,
        "output_limit_bytes": int(output_limit),
        "elapsed_ms": int((time.time() - started) * 1000),
    }
