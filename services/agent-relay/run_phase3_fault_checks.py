#!/usr/bin/env python3
"""Run deterministic Relay fault-path acceptance scenarios."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import relay


def run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )


def make_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    (repo / "README.md").write_text("# Fault fixture\n", encoding="utf-8")
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    for command in [
        ["git", "init", "-b", "main"],
        ["git", "config", "user.name", "Relay Fault Test"],
        ["git", "config", "user.email", "redacted-1@example.invalid"],
        ["git", "config", "credential.helper", ""],
        ["git", "config", "credential.interactive", "false"],
        ["git", "add", "README.md", ".gitignore"],
        ["git", "commit", "-m", "fixture"],
    ]:
        result = run(command, repo)
        if result.returncode:
            raise RuntimeError(result.stderr)
    return repo


def create(repo: Path, *, test_code: str, name: str) -> dict:
    return relay.create_task(
        objective=f"Phase 3 fault acceptance: {name}",
        project="agent-relay-phase3-faults",
        constraints=["Do not modify the source repository."],
        acceptance_criteria=["Relay must classify this fault correctly."],
        test_command=[sys.executable, "-c", test_code],
        source_repo=str(repo),
    )


def source_state(repo: Path) -> dict:
    head = run(["git", "rev-parse", "HEAD"], repo).stdout.strip()
    status = run(["git", "status", "--porcelain=v1"], repo).stdout
    return {"head": head, "status": status}


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="relay-phase3-faults-"))
    fake_codex = HERE / "test_faults" / "fake_codex.cmd"
    fake_dsh = HERE / "test_faults" / "fake_dsh_invalid.cmd"
    os.environ["RELAY_FAKE_PYTHON"] = sys.executable
    os.environ["CODEX_BIN"] = str(fake_codex)
    os.environ["RELAY_CODEX_TIMEOUT"] = "30"
    os.environ["RELAY_TEST_TIMEOUT"] = "30"
    os.environ["RELAY_DSH_TIMEOUT"] = "30"
    results = []

    repo = make_repo(root / "test-failure")
    before = source_state(repo)
    task = create(repo, test_code="raise SystemExit(1)", name="test failure")
    result = relay.run_task(task["task_id"], repo, 1)
    after = source_state(repo)
    results.append(
        {
            "case": "test_failure",
            "task_id": task["task_id"],
            "state": result["status"],
            "expected": "FAILED",
            "process_exit_code": result.get("process_exit_code"),
            "source_unchanged": before == after,
            "source_after": after,
        }
    )

    repo = make_repo(root / "dsh-unavailable")
    before = source_state(repo)
    task = create(repo, test_code="raise SystemExit(0)", name="dsh unavailable")
    os.environ["DSH_BIN"] = str(root / "does-not-exist-dsh.cmd")
    result = relay.run_task(task["task_id"], repo, 1)
    after = source_state(repo)
    results.append(
        {
            "case": "dsh_unavailable",
            "task_id": task["task_id"],
            "state": result["status"],
            "expected": "BLOCKED",
            "process_exit_code": result.get("process_exit_code"),
            "source_unchanged": before == after,
            "source_after": after,
        }
    )

    repo = make_repo(root / "dsh-invalid")
    before = source_state(repo)
    task = create(repo, test_code="raise SystemExit(0)", name="dsh invalid")
    os.environ["DSH_BIN"] = str(fake_dsh)
    result = relay.run_task(task["task_id"], repo, 1)
    after = source_state(repo)
    results.append(
        {
            "case": "dsh_invalid_json",
            "task_id": task["task_id"],
            "state": result["status"],
            "expected": "BLOCKED",
            "process_exit_code": result.get("process_exit_code"),
            "source_unchanged": before == after,
            "source_after": after,
        }
    )

    repo = make_repo(root / "write-denied")
    before = source_state(repo)
    task = create(repo, test_code="raise SystemExit(0)", name="write denied")
    relay.prepare_worktree(task["task_id"], repo)
    with mock.patch.object(
        relay.tempfile,
        "NamedTemporaryFile",
        side_effect=PermissionError("injected write denial"),
    ):
        result = relay.run_task(task["task_id"], repo, 1)
    results.append(
        {
            "case": "write_denied",
            "task_id": task["task_id"],
            "state": result["status"],
            "expected": "BLOCKED",
            "process_exit_code": result.get("process_exit_code"),
            "fault_kind": "deterministic_permission_error_before_model",
        }
    )
    after = source_state(repo)
    results[-1]["source_unchanged"] = before == after
    results[-1]["source_after"] = after

    summary = {
        "schema": "agent_relay.phase3_fault_checks.v1",
        "root": str(root),
        "results": results,
        "all_expected": all(
            item["state"] == item["expected"]
            and item.get("source_unchanged", False)
            and item.get("process_exit_code", 0) != 0
            for item in results
        ),
    }
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output = HERE / "evidence" / f"phase4-fault-checks-{stamp}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["all_expected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
