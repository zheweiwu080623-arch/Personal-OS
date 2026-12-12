#!/usr/bin/env python3
"""Deterministic Phase 4 background, audit, receipt, and recovery checks."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
RELAY = HERE / "relay.py"
PYTHON = sys.executable
TERMINAL = {"PASSED", "BLOCKED", "FAILED", "NEEDS_USER"}


def run(
    args: list[str],
    *,
    cwd: Path = HERE,
    timeout: int = 120,
    check: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        shell=False,
        env=env,
    )


def git(repo: Path, *args: str) -> str:
    result = run(["git", *args], cwd=repo, check=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def make_repo(root: Path, name: str, *, ignored: str = "") -> Path:
    repo = root / name
    repo.mkdir(parents=True, exist_ok=False)
    (repo / "README.md").write_text("# Phase 4 fixture\n", encoding="utf-8")
    gitignore = "__pycache__/\n*.pyc\n"
    if ignored:
        gitignore += ignored + "\n"
    (repo / ".gitignore").write_text(gitignore, encoding="utf-8")
    run(["git", "init", "-b", "main"], cwd=repo)
    run(["git", "config", "user.name", "Relay Phase 4 Test"], cwd=repo)
    run(["git", "config", "user.email", "redacted-1@example.invalid"], cwd=repo)
    run(["git", "config", "credential.helper", ""], cwd=repo)
    run(["git", "config", "credential.interactive", "false"], cwd=repo)
    run(["git", "add", "README.md", ".gitignore"], cwd=repo)
    run(["git", "commit", "-m", "fixture"], cwd=repo)
    return repo


def create_task(repo: Path, name: str, test_code: str = "raise SystemExit(0)") -> dict:
    result = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "create",
            "--objective",
            f"Phase 4 deterministic E2E: {name}",
            "--project",
            "agent-relay-phase4",
            "--repo",
            str(repo),
            "--constraint",
            "Codex may edit only the disposable task checkout.",
            "--acceptance",
            "The isolated task must reach a terminal state.",
            "--test",
            PYTHON,
            "-c",
            test_code,
        ]
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def status(task_id: str) -> dict:
    result = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "status",
            "--task-id",
            task_id,
        ]
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def source_state(repo: Path) -> dict:
    return {
        "head": git(repo, "rev-parse", "HEAD"),
        "status": git(repo, "status", "--porcelain=v1"),
    }


def wait_terminal(task_id: str, timeout_seconds: int = 240) -> tuple[dict, list[str]]:
    observed: list[str] = []
    last = None
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        current = status(task_id)
        value = current["task"]["status"]
        if value != last:
            observed.append(value)
            last = value
        if value in TERMINAL and not current["process_alive"]:
            return current, observed
        time.sleep(2)
    raise RuntimeError(f"Task {task_id} did not reach a terminal state")


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(tempfile.mkdtemp(prefix=f"relay-phase4-{stamp}-"))
    evidence = HERE / "evidence" / f"phase4-{stamp}"
    evidence.mkdir(parents=True, exist_ok=False)
    env = os.environ.copy()
    env["RELAY_FAKE_PYTHON"] = PYTHON
    env["CODEX_BIN"] = str(HERE / "test_faults" / "fake_codex.cmd")
    env["DSH_BIN"] = str(HERE / "test_faults" / "fake_dsh_valid.cmd")
    env["RELAY_CODEX_TIMEOUT"] = "60"
    env["RELAY_TEST_TIMEOUT"] = "30"
    env["RELAY_DSH_TIMEOUT"] = "30"

    results: dict[str, object] = {}
    repo = make_repo(root, "pass-source")
    before = source_state(repo)
    task = create_task(repo, "background pass")
    start = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "start",
            "--task-id",
            task["task_id"],
            "--repo",
            str(repo),
            "--background",
            "--max-revisions",
            "0",
        ],
        env=env,
        timeout=60,
    )
    if start.returncode:
        raise RuntimeError(start.stderr)
    launch = json.loads(start.stdout)
    current, observed = wait_terminal(task["task_id"])
    after = source_state(repo)
    final_task = current["task"]
    artifact_dir = HERE / "artifacts" / task["task_id"]
    worker_exit = json.loads(
        (HERE / "logs" / task["task_id"] / "worker-exit.json").read_text(
            encoding="utf-8"
        )
    )
    receipt_path = artifact_dir / "agent_relay.receipt.v1.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt_hash_before = hashlib.sha256(receipt_path.read_bytes()).hexdigest()

    exporters = [
        subprocess.Popen(
            [
                PYTHON,
                "-X",
                "utf8",
                str(RELAY),
                "export-receipt",
                "--task-id",
                task["task_id"],
            ],
            cwd=str(HERE),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            shell=False,
            env=env,
        )
        for _ in range(2)
    ]
    export_results = []
    for process in exporters:
        stdout, stderr = process.communicate(timeout=60)
        export_results.append(
            {"returncode": process.returncode, "stdout": stdout, "stderr": stderr}
        )
    receipt_hash_after = hashlib.sha256(receipt_path.read_bytes()).hexdigest()
    scope_paths = sorted(artifact_dir.glob("dsh-scope-iter-*.json"))
    results["background_pass"] = {
        "task_id": task["task_id"],
        "launch": launch,
        "observed_states": observed,
        "final_status": final_task["status"],
        "process_exit_code": final_task.get("process_exit_code"),
        "worker_exit_code": worker_exit.get("exit_code"),
        "receipt_status": receipt.get("status"),
        "receipt_process_exit_code": receipt.get("process_exit_code"),
        "receipt_hash_unchanged_after_concurrent_export": (
            receipt_hash_before == receipt_hash_after
        ),
        "concurrent_export_results": export_results,
        "source_unchanged": before == after,
        "scope_artifacts": [str(path) for path in scope_paths],
        "dsh_bundle_audit_input_refs": [
            json.loads(path.read_text(encoding="utf-8")).get("scope")
            for path in sorted(
                (Path(final_task["worktree_path"]) / ".git" / "relay-audit").glob(
                    "iter-*/audit-input.json"
                )
            )
        ],
    }

    ignored_repo = make_repo(root, "ignored-source", ignored="secret_data.txt")
    ignored_env = env | {"RELAY_FAKE_IGNORED_FILE": "secret_data.txt"}
    ignored_task = create_task(ignored_repo, "unexpected ignored file")
    ignored_run = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "start",
            "--task-id",
            ignored_task["task_id"],
            "--repo",
            str(ignored_repo),
            "--max-revisions",
            "0",
        ],
        env=ignored_env,
        timeout=180,
    )
    ignored_status = status(ignored_task["task_id"])["task"]
    ignored_manifest = json.loads(
        (
            HERE
            / "artifacts"
            / ignored_task["task_id"]
            / "FILE_MANIFEST.json"
        ).read_text(encoding="utf-8")
    )
    ignored_audit_inputs = sorted(
        (
            Path(ignored_status["worktree_path"])
            / ".git"
            / "relay-audit"
        ).glob("iter-*/audit-input.json")
    )
    results["ignored_file_blocks_pass"] = {
        "task_id": ignored_task["task_id"],
        "cli_exit_code": ignored_run.returncode,
        "state": ignored_status["status"],
        "process_exit_code": ignored_status.get("process_exit_code"),
        "ignored_files": [
            item["path"] for item in ignored_manifest.get("ignored_files") or []
        ],
        "audit_input_available": bool(ignored_audit_inputs),
    }

    failure_repo = make_repo(root, "failure-source")
    failure_before = source_state(failure_repo)
    failure_task = create_task(
        failure_repo,
        "background test failure",
        test_code="raise SystemExit(1)",
    )
    failure_start = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "start",
            "--task-id",
            failure_task["task_id"],
            "--repo",
            str(failure_repo),
            "--background",
            "--max-revisions",
            "0",
        ],
        env=env,
        timeout=60,
    )
    if failure_start.returncode:
        raise RuntimeError(failure_start.stderr)
    failure_current, failure_states = wait_terminal(failure_task["task_id"])
    failure_result = failure_current["task"]
    failure_worker_exit = json.loads(
        (
            HERE
            / "logs"
            / failure_task["task_id"]
            / "worker-exit.json"
        ).read_text(encoding="utf-8")
    )
    failure_receipt_path = (
        HERE
        / "artifacts"
        / failure_task["task_id"]
        / "agent_relay.receipt.v1.json"
    )
    failure_receipt = json.loads(
        failure_receipt_path.read_text(encoding="utf-8")
    )
    results["background_failure"] = {
        "task_id": failure_task["task_id"],
        "observed_states": failure_states,
        "final_status": failure_result["status"],
        "process_exit_code": failure_result.get("process_exit_code"),
        "worker_exit_code": failure_worker_exit.get("exit_code"),
        "receipt_status": failure_receipt.get("status"),
        "receipt_process_exit_code": failure_receipt.get(
            "process_exit_code"
        ),
        "source_unchanged": failure_before == source_state(failure_repo),
    }

    cancel_repo = make_repo(root, "cancel-source")
    cancel_task_data = create_task(cancel_repo, "background cancellation")
    cancel_env = env | {"RELAY_FAKE_CODEX_SLEEP_SECONDS": "120"}
    cancel_start = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "start",
            "--task-id",
            cancel_task_data["task_id"],
            "--repo",
            str(cancel_repo),
            "--background",
            "--max-revisions",
            "0",
        ],
        env=cancel_env,
        timeout=30,
    )
    if cancel_start.returncode:
        raise RuntimeError(cancel_start.stderr)
    cancel_deadline = time.monotonic() + 30
    while time.monotonic() < cancel_deadline:
        cancel_status = status(cancel_task_data["task_id"])
        if (
            cancel_status["process_alive"]
            and cancel_status["task"].get("worker_pid")
            and cancel_status["task"]["status"] in {"PLANNING", "IMPLEMENTING"}
        ):
            break
        time.sleep(1)
    else:
        raise RuntimeError("Cancellation fixture did not become active")
    cancelled = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "cancel",
            "--task-id",
            cancel_task_data["task_id"],
        ],
        env=cancel_env,
        timeout=60,
    )
    if cancelled.returncode:
        raise RuntimeError(cancelled.stderr)
    cancelled_result = json.loads(cancelled.stdout)
    cancelled_status = status(cancel_task_data["task_id"])
    results["worker_cancellation"] = {
        "task_id": cancel_task_data["task_id"],
        "cancel_result": cancelled_result,
        "final_status": cancelled_status["task"]["status"],
        "process_exit_code": cancelled_status["task"].get(
            "process_exit_code"
        ),
        "process_alive": cancelled_status.get("process_alive"),
    }

    recovery_repo = make_repo(root, "recovery-source")
    sys.path.insert(0, str(HERE))
    import relay as relay_module

    recovery_task = relay_module.create_task(
        "Phase 4 recovery fixture",
        "agent-relay-phase4",
        ["Do not modify the source repository."],
        ["Recovery must never create PASS."],
        [PYTHON, "-c", "raise SystemExit(0)"],
        source_repo=str(recovery_repo),
    )
    relay_module.prepare_worktree(recovery_task["task_id"], recovery_repo)
    relay_module.transition(recovery_task["task_id"], "PLANNING", "fixture interruption")
    relay_module.update_task_fields(
        recovery_task["task_id"],
        worker_pid=999999999,
        process_status="RUNNING",
        last_heartbeat_at="2000-01-01T00:00:00+00:00",
    )
    relay_module.task_snapshot_path(recovery_task["task_id"]).write_text(
        "{}\n",
        encoding="utf-8",
    )
    recover = run(
        [
            PYTHON,
            "-X",
            "utf8",
            str(RELAY),
            "recover",
            "--task-id",
            recovery_task["task_id"],
            "--fix",
        ],
        env=env,
        timeout=60,
    )
    recovered = json.loads(recover.stdout)[0]
    recovered_task = status(recovery_task["task_id"])
    results["restart_recovery"] = {
        "task_id": recovery_task["task_id"],
        "recover_exit": recover.returncode,
        "action": recovered["action"],
        "current_status": recovered["current_status"],
        "snapshot_mismatch_after": recovered["snapshot_mismatch_after"],
        "process_exit_code": recovered_task["task"]["process_exit_code"],
        "receipt_present": bool(
            recovered.get("receipt")
            and Path(recovered["receipt"]).exists()
        ),
        "report_present": bool(
            recovered.get("report")
            and Path(recovered["report"]).exists()
        ),
        "never_pass": recovered["current_status"] != "PASSED",
    }

    summary = {
        "schema": "agent_relay.phase4_e2e.v1",
        "root": str(root),
        "results": results,
    }
    output = evidence / "result.json"
    output.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    checks = {
        "background_passed": results["background_pass"]["final_status"] == "PASSED",
        "exit_codes_match": (
            results["background_pass"]["process_exit_code"]
            == results["background_pass"]["worker_exit_code"]
            == results["background_pass"]["receipt_process_exit_code"]
            == 0
        ),
        "source_unchanged": results["background_pass"]["source_unchanged"],
        "receipt_stable": results["background_pass"][
            "receipt_hash_unchanged_after_concurrent_export"
        ],
        "ignored_visible_and_blocked": (
            results["ignored_file_blocks_pass"]["state"] == "BLOCKED"
            and results["ignored_file_blocks_pass"]["cli_exit_code"] != 0
            and "secret_data.txt"
            in results["ignored_file_blocks_pass"]["ignored_files"]
        ),
        "background_failure_nonzero": (
            results["background_failure"]["final_status"] == "FAILED"
            and results["background_failure"]["process_exit_code"]
            == results["background_failure"]["worker_exit_code"]
            == results["background_failure"]["receipt_process_exit_code"]
            == 1
        ),
        "worker_cancel_blocked": (
            results["worker_cancellation"]["final_status"] == "BLOCKED"
            and results["worker_cancellation"]["process_exit_code"] == 2
            and results["worker_cancellation"]["process_alive"] is False
        ),
        "recovery_never_passes": results["restart_recovery"]["never_pass"],
        "recovery_snapshot_repaired": not results["restart_recovery"][
            "snapshot_mismatch_after"
        ]["mismatch"],
        "recovery_artifacts_present": (
            results["restart_recovery"]["receipt_present"]
            and results["restart_recovery"]["report_present"]
        ),
    }
    summary["checks"] = checks
    summary["all_expected"] = all(checks.values())
    output.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["all_expected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
