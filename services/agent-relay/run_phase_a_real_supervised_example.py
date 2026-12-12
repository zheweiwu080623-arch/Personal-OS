#!/usr/bin/env python3
"""Run one real Codex + real DSH pipeline example under manual supervision.

This script is intentionally foreground-only. It does not claim OS read
isolation and must not be converted into an unattended scheduler entry.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import git_audit
import pipeline
import relay


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
        shell=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def make_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=False)
    (path / "README.md").write_text("# Real supervised pipeline fixture\n", encoding="utf-8")
    (path / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    run_git(path, "init", "-b", "main")
    run_git(path, "config", "user.name", "Phase A Real Example")
    run_git(path, "config", "user.email", "phase-a-real@example.invalid")
    run_git(path, "config", "core.autocrlf", "false")
    run_git(path, "config", "credential.helper", "")
    run_git(path, "config", "credential.interactive", "false")
    run_git(path, "add", "README.md", ".gitignore")
    run_git(path, "commit", "-m", "fixture")


def configure_paths(root: Path) -> None:
    relay.ROOT = root / "relay"
    relay.DB_PATH = relay.ROOT / "relay.sqlite3"
    relay.TASKS_DIR = relay.ROOT / "tasks"
    relay.ARTIFACTS_DIR = relay.ROOT / "artifacts"
    relay.LOGS_DIR = relay.ROOT / "logs"
    relay.REPORTS_DIR = relay.ROOT / "reports"
    relay.ROOT_REPORTS_DIR = relay.ROOT / "root-reports"
    relay.WORKTREES_DIR = relay.ROOT / "worktrees"
    relay.CONTRACTS_DIR = relay.ROOT / "contracts"


def main() -> int:
    if os.environ.get("RELAY_RUN_REAL_SUPERVISED_EXAMPLE") != "1":
        print(
            "Set RELAY_RUN_REAL_SUPERVISED_EXAMPLE=1 to run real providers.",
            file=sys.stderr,
        )
        return 2
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    evidence_dir = HERE / "evidence" / f"phaseA-real-supervised-{stamp}"
    evidence_dir.mkdir(parents=True, exist_ok=False)
    work_root = Path(
        tempfile.mkdtemp(prefix=f"phaseA-real-{stamp}-", dir=HERE / "e2e-sources")
    )
    repo = work_root / "fixture-repo"
    make_repo(repo)
    configure_paths(work_root)
    os.environ["DSH_AUTH_PATCH"] = str(HERE / "dsh_headless_auth.patch.yml")
    before = git_audit.repository_state(repo)
    pipeline.create_task(
        task_id="E2E-REAL",
        title="Real supervised pipeline example",
        objective=(
            "Create real-pipeline-output.txt whose UTF-8 contents, after "
            "stripping surrounding whitespace, equal REAL_PIPELINE_OK. "
            "The targeted validation command is supplied by the pipeline; "
            "do not add unrelated files."
        ),
        repository_id="real-supervised-fixture",
        source_repo=str(repo),
        dependencies=[],
        acceptance_criteria=[
            "real-pipeline-output.txt exists and its UTF-8 contents, after "
            "stripping surrounding whitespace, equal REAL_PIPELINE_OK.",
            "The targeted test passes against the fixed review snapshot.",
        ],
        test_commands=[
            [
                sys.executable,
                "-c",
                (
                    "from pathlib import Path; "
                    "assert Path('real-pipeline-output.txt').read_text("
                    "encoding='utf-8').strip() == 'REAL_PIPELINE_OK'"
                ),
            ]
        ],
        constraints=[
            "Edit only the disposable task checkout.",
            "Do not access the network.",
            "Do not read credentials or other workspaces.",
        ],
        queue_id="phase-a-real-supervised",
        enabled=True,
    )
    runner = pipeline.PipelineRunner(
        queue_id="phase-a-real-supervised",
        reviewer_mode="manual_dsh",
        manual_supervised=True,
    )
    runner_result = runner.run(timeout=900, poll_seconds=0.5)
    after = git_audit.repository_state(repo)
    task = pipeline.get_task("E2E-REAL")
    result = {
        "schema": "agent_relay.phase_a.real_supervised_example.v1",
        "status": (
            "PASS"
            if task["status"] == "INTEGRATION_READY" and not runner_result["errors"]
            else "BLOCKED_OR_FAILED"
        ),
        "mode": "foreground_manual_supervised",
        "security": pipeline.security_status(),
        "task": task,
        "revisions": pipeline.revisions("E2E-REAL"),
        "events": pipeline.events(task_id="E2E-REAL"),
        "runner": runner_result,
        "source": {
            "before": before,
            "after": after,
            "unchanged": (
                before["head"] == after["head"]
                and before["status_sha256"] == after["status_sha256"]
            ),
        },
        "work_root": str(work_root),
        "completed_at": pipeline.utc_now(),
    }
    (evidence_dir / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": result["status"], "evidence": str(evidence_dir)}, indent=2))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
