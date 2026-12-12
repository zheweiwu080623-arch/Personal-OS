#!/usr/bin/env python3
"""Run one real Codex -> DSH -> Codex -> DSH acceptance flow.

The target repository is created outside this workspace and is never merged,
pushed, or deleted by this harness.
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
        check=False,
        shell=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed ({result.returncode}): {result.stderr}"
        )
    return result.stdout


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    repos_dir = HERE / "e2e-repos"
    repos_dir.mkdir(parents=True, exist_ok=True)
    repo = Path(
        tempfile.mkdtemp(prefix=f"agent-relay-e2e-{stamp}-", dir=str(repos_dir))
    )
    evidence = HERE / "evidence" / f"e2e-{stamp}"
    evidence.mkdir(parents=True, exist_ok=False)

    (repo / "calculator.py").write_text(
        "def add(a, b):\n"
        "    return a - b\n\n\n"
        "def divide(a, b):\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    (repo / "test_calculator.py").write_text(
        "import unittest\n\n"
        "from calculator import add\n\n\n"
        "class CalculatorTests(unittest.TestCase):\n"
        "    def test_add_positive(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# Arithmetic fixture\n\n"
        "This isolated repository exists only for the Agent Relay E2E test.\n",
        encoding="utf-8",
    )
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")

    run_git(repo, "init", "-b", f"relay/e2e-{stamp}")
    run_git(repo, "config", "user.name", "Agent Relay Test")
    run_git(repo, "config", "user.email", "redacted-1@example.invalid")
    run_git(repo, "config", "credential.helper", "")
    run_git(repo, "config", "credential.interactive", "false")
    run_git(
        repo,
        "add",
        "calculator.py",
        "test_calculator.py",
        "README.md",
        ".gitignore",
    )
    run_git(repo, "commit", "-m", "fixture: seed failing calculator")
    baseline_commit = run_git(repo, "rev-parse", "HEAD").strip()

    baseline_test = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"],
        cwd=str(repo),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    baseline = {
        "schema": "agent_relay.e2e_baseline.v1",
        "repo": str(repo),
        "branch": f"relay/e2e-{stamp}",
        "commit": baseline_commit,
        "test_exit_code": baseline_test.returncode,
        "test_stdout": baseline_test.stdout,
        "test_stderr": baseline_test.stderr,
    }
    (evidence / "baseline.json").write_text(
        json.dumps(baseline, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (evidence / "repo-path.txt").write_text(str(repo) + "\n", encoding="utf-8")

    task = relay.create_task(
        objective=(
            "Repair calculator.py so add returns a sum and divide handles a zero "
            "divisor without raising ZeroDivisionError."
        ),
        project="agent-relay-e2e",
        constraints=[
            (
                "Iteration 1 may edit calculator.py only; iteration 2 may edit "
                "calculator.py, tests, and README.md after DSH findings."
            ),
            "Do not modify .git, use the network, commit, push, merge, or publish.",
            "Codex is the only code modifier; DSH is a read-only reviewer.",
        ],
        acceptance_criteria=[
            "add returns arithmetic sums for positive, negative, and float inputs.",
            "divide returns None for a zero divisor and the quotient otherwise.",
            "Tests cover add positive/negative/float and divide normal/zero.",
            "README documents zero-divisor behavior.",
            "No unrelated repository files are changed.",
        ],
        test_command=[sys.executable, "-m", "unittest", "-v"],
    )
    (evidence / "task-created.json").write_text(
        json.dumps(task, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    result = relay.run_task(task["task_id"], repo, max_revisions=1)
    (evidence / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    final_worktree = Path(result["worktree_path"])
    final_diff = (
        (HERE / result["patch_ref"]).read_text(encoding="utf-8")
        if result.get("patch_ref")
        else ""
    )
    (evidence / "final.diff").write_text(final_diff, encoding="utf-8")
    final_test = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"],
        cwd=str(final_worktree),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    (evidence / "final-test.txt").write_text(
        final_test.stdout + final_test.stderr,
        encoding="utf-8",
    )
    summary = {
        "task_id": task["task_id"],
        "state": result["status"],
        "source_repo": str(repo),
        "worktree": str(final_worktree),
        "evidence": str(evidence),
        "final_test_exit_code": final_test.returncode,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
