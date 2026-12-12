#!/usr/bin/env python3
"""Exercise Phase 2 through the real background CLI and DSH headless review."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
RELAY = HERE / "relay.py"


def run(args: list[str], *, cwd: Path = HERE, timeout: int = 60) -> subprocess.CompletedProcess:
    result = subprocess.run(
        args,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {args}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def git(repo: Path, *args: str) -> str:
    return run(["git", *args], cwd=repo).stdout.strip()


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    source_root = HERE / "e2e-sources"
    source_root.mkdir(parents=True, exist_ok=True)
    source_repo = source_root / f"phase2-source-{stamp}"
    evidence = HERE / "evidence" / f"phase2-background-{stamp}"
    source_repo.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=False)

    (source_repo / "calculator.py").write_text(
        "def add(a, b):\n"
        "    return a - b\n\n\n"
        "def divide(a, b):\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    (source_repo / "test_calculator.py").write_text(
        "import unittest\n\n"
        "from calculator import add\n\n\n"
        "class CalculatorTests(unittest.TestCase):\n"
        "    def test_add_positive(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )
    (source_repo / "README.md").write_text(
        "# Arithmetic fixture\n\n"
        "This repository is an isolated Phase 2 Relay source fixture.\n",
        encoding="utf-8",
    )
    (source_repo / ".gitignore").write_text(
        "__pycache__/\n*.pyc\n", encoding="utf-8"
    )
    run(["git", "init", "-b", "main"], cwd=source_repo)
    run(["git", "config", "user.name", "Relay Phase 2 Test"], cwd=source_repo)
    run(["git", "config", "user.email", "redacted-1@example.invalid"], cwd=source_repo)
    run(["git", "config", "credential.helper", ""], cwd=source_repo)
    run(["git", "config", "credential.interactive", "false"], cwd=source_repo)
    run(
        ["git", "add", "calculator.py", "test_calculator.py", "README.md", ".gitignore"],
        cwd=source_repo,
    )
    run(["git", "commit", "-m", "fixture: failing calculator"], cwd=source_repo)
    base_commit = git(source_repo, "rev-parse", "HEAD")
    baseline_test = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"],
        cwd=str(source_repo),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )

    criteria = [
        "`add(a, b)` returns `a + b`.",
        "`divide(a, b)` returns `None` when `b == 0`; otherwise it returns `a / b`.",
        (
            "The unittest suite proves positive, negative, and float addition "
            "plus normal and zero-divisor division."
        ),
        "README.md documents that divide(a, 0) returns None.",
    ]
    create = run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(RELAY),
            "create",
            "--objective",
            "Repair calculator.py, add complete tests, and document zero-divisor behavior.",
            "--project",
            "agent-relay-phase2-e2e",
            "--repo",
            str(source_repo),
            "--constraint",
            "Codex may edit only files in the task worktree.",
            "--constraint",
            "Do not commit, push, merge, publish, use the network, or read credentials.",
            "--acceptance",
            criteria[0],
            "--acceptance",
            criteria[1],
            "--acceptance",
            criteria[2],
            "--acceptance",
            criteria[3],
            "--test",
            sys.executable,
            "-m",
            "unittest",
            "-v",
        ]
    )
    task = json.loads(create.stdout)
    task_id = task["task_id"]
    started_at = time.monotonic()
    start = run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(RELAY),
            "start",
            "--task-id",
            task_id,
            "--repo",
            str(source_repo),
            "--background",
            "--max-revisions",
            "2",
        ],
        timeout=60,
    )
    launch = json.loads(start.stdout)
    launch_elapsed = round(time.monotonic() - started_at, 2)

    last_status = None
    observed_statuses: list[str] = []
    status_payload = None
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        status_payload = json.loads(
            run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(RELAY),
                    "status",
                    "--task-id",
                    task_id,
                ],
                timeout=60,
            ).stdout
        )
        current = status_payload["task"]["status"]
        if current != last_status:
            observed_statuses.append(current)
            print(f"{current} {status_payload['task'].get('iteration')}", flush=True)
            last_status = current
        if (
            current in {"PASSED", "BLOCKED", "FAILED", "NEEDS_USER"}
            and not status_payload.get("process_alive")
        ):
            break
        time.sleep(5)
    else:
        raise RuntimeError("Phase 2 E2E timed out while polling status")

    final_task = status_payload["task"]
    report = run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(RELAY),
            "report",
            "--task-id",
            task_id,
        ],
        timeout=60,
    ).stdout
    source_after = {
        "head": git(source_repo, "rev-parse", "HEAD"),
        "status": git(source_repo, "status", "--porcelain=v1"),
        "calculator": (source_repo / "calculator.py").read_text(encoding="utf-8"),
    }
    worktree = Path(final_task["worktree_path"])
    worktree_test = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"],
        cwd=str(worktree),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    artifact_dir = HERE / "artifacts" / task_id
    quality_paths = sorted(artifact_dir.glob("quality-gate-iter-*.json"))
    audit_paths = sorted(artifact_dir.glob("dsh-audit-iter-*.json"))
    manifest_path = artifact_dir / "FILE_MANIFEST.json"
    patch_paths = sorted(artifact_dir.glob("patch-iter-*.diff"))
    receipt_path = artifact_dir / "agent_relay.receipt.v1.json"
    worker_exit_path = HERE / "logs" / task_id / "worker-exit.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    worker_exit = json.loads(worker_exit_path.read_text(encoding="utf-8"))
    gate = json.loads(
        quality_paths[-1].read_text(encoding="utf-8")
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scope_paths = sorted(artifact_dir.glob("dsh-scope-iter-*.json"))
    scope = (
        json.loads(scope_paths[-1].read_text(encoding="utf-8"))
        if scope_paths
        else {}
    )
    result = {
        "schema": "agent_relay.phase2_e2e.v1",
        "task_id": task_id,
        "state": final_task["status"],
        "background_launch": launch,
        "background_launch_elapsed_seconds": launch_elapsed,
        "status_transitions_observed": observed_statuses,
        "source_repo": str(source_repo),
        "source_base_commit": base_commit,
        "source_after": source_after,
        "worktree": str(worktree),
        "branch": final_task.get("branch_name"),
        "baseline_test_exit_code": baseline_test.returncode,
        "final_test_exit_code": worktree_test.returncode,
        "final_test_stdout": worktree_test.stdout,
        "quality_gate_refs": [str(p) for p in quality_paths],
        "audit_refs": [str(p) for p in audit_paths],
        "manifest_ref": str(manifest_path),
        "patch_refs": [str(p) for p in patch_paths],
        "receipt_ref": str(receipt_path),
        "worker_exit_ref": str(worker_exit_path),
        "receipt_status": receipt.get("status"),
        "receipt_process_exit_code": receipt.get("process_exit_code"),
        "worker_exit_code": worker_exit.get("exit_code"),
        "ignored_files": manifest.get("ignored_files") or [],
        "ignored_files_policy": manifest.get("ignored_files_policy"),
        "dsh_scope": scope,
        "report_ref": str(HERE / "reports" / f"{task_id}.md"),
        "checks": {
            "source_head_unchanged": source_after["head"] == base_commit,
            "source_clean": source_after["status"] == "",
            "source_still_contains_bug": "return a - b" in source_after["calculator"],
            "final_test_passed": worktree_test.returncode == 0,
            "quality_gate_present": bool(quality_paths),
            "audit_present": bool(audit_paths),
            "manifest_present": manifest_path.exists(),
            "patch_present": bool(patch_paths),
            "receipt_present": receipt_path.exists(),
            "report_present": bool(report),
            "process_exit_codes_match": (
                final_task.get("process_exit_code")
                == worker_exit.get("exit_code")
                == receipt.get("process_exit_code")
                == 0
            ),
            "receipt_terminal": (
                receipt.get("status") == "PASSED"
                and gate.get("status") == "PASS"
            ),
            "artifact_retention_ok": gate.get("checks", {}).get(
                "artifact_retention_ok"
            )
            is True,
            "dsh_scope_explicit": (
                scope.get("os_path_sandbox") is False
                and scope.get("input_mode")
                == "relative_paths_inside_disposable_checkout"
            ),
        },
    }
    (evidence / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (evidence / "final-report.md").write_text(report, encoding="utf-8")
    if final_task["status"] != "PASSED" or not all(result["checks"].values()):
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
