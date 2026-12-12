"""Bounded child-process execution with process-tree cancellation."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import Any


def windows_creation_flags() -> int:
    if os.name != "nt":
        return 0
    return subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW


def kill_process_tree(pid: int) -> dict[str, Any]:
    if os.name == "nt":
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return {
            "method": "taskkill_tree",
            "exit_code": result.returncode,
            "stdout": result.stdout[-2000:],
            "stderr": result.stderr[-2000:],
        }
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except ProcessLookupError:
        pass
    return {"method": "killpg", "exit_code": 0}


def run_bounded_process(
    argv: list[str],
    *,
    cwd: Path,
    stdout_path: Path,
    stderr_path: Path,
    timeout: int,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    with stdout_path.open("w", encoding="utf-8") as stdout_handle, (
        stderr_path.open("w", encoding="utf-8")
    ) as stderr_handle:
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=stdout_handle,
            stderr=stderr_handle,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            shell=False,
            start_new_session=os.name != "nt",
            creationflags=windows_creation_flags(),
        )
        terminated = False
        termination = None
        try:
            process.communicate(input=input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            terminated = True
            termination = kill_process_tree(process.pid)
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
    return {
        "pid": process.pid,
        "exit_code": process.returncode,
        "timed_out": terminated,
        "termination": termination,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
