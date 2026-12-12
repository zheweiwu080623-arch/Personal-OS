#!/usr/bin/env python3
"""Deterministic Phase A pipeline acceptance E2E.

The test exercises the real pipeline, Relay state machine, isolated clones,
leases, test evidence, immutable bundles, dependency gates, and Receipt path.
Codex and DSH are deterministic protocol shims. Real DSH is not run here
because the current OS read-isolation gate is SECURITY_BLOCKED.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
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
    (path / "README.md").write_text("# Phase A pipeline fixture\n", encoding="utf-8")
    (path / ".gitignore").write_text(
        "__pycache__/\n*.pyc\nreview-runtime/\n",
        encoding="utf-8",
    )
    run_git(path, "init", "-b", "main")
    run_git(path, "config", "user.name", "Phase A E2E")
    run_git(path, "config", "user.email", "phase-a@example.invalid")
    run_git(path, "config", "core.autocrlf", "false")
    run_git(path, "config", "credential.helper", "")
    run_git(path, "config", "credential.interactive", "false")
    run_git(path, "add", "README.md", ".gitignore")
    run_git(path, "commit", "-m", "fixture")
    # Deliberately preserve a dirty baseline to exercise overlay + task diff.
    (path / "dirty-baseline.txt").write_text(
        "pre-existing uncommitted baseline\n", encoding="utf-8"
    )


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


def create_task(
    repo: Path,
    task_id: str,
    dependencies: list[str],
    marker: str,
) -> None:
    command = [
        sys.executable,
        "-c",
        f"from pathlib import Path; assert Path({marker!r}).exists(), {marker!r}",
    ]
    pipeline.create_task(
        task_id=task_id,
        title=f"Synthetic {task_id}",
        objective=f"Create {marker} for synthetic task {task_id}.",
        repository_id="synthetic-fixture",
        source_repo=str(repo),
        dependencies=dependencies,
        acceptance_criteria=[
            f"{marker} exists after implementation.",
            "The final revision has an independent reviewed fixed snapshot.",
        ],
        test_commands=[command],
        constraints=[
            "Edit only the disposable task checkout.",
            "Do not access the network.",
        ],
        queue_id="phase-a-synthetic",
        enabled=True,
        priority={"E2E-A": 10, "E2E-B": 20, "E2E-C": 30}[task_id],
    )


def source_snapshot(repo: Path) -> dict[str, str]:
    state = git_audit.repository_state(repo)
    return {
        "head": state["head"],
        "status_sha256": state["status_sha256"],
        "status": state["status_porcelain"],
    }


def trace_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    evidence_dir = HERE / "evidence" / f"phaseA-pipeline-{stamp}"
    evidence_dir.mkdir(parents=True, exist_ok=False)
    work_root = Path(
        tempfile.mkdtemp(prefix=f"phaseA-pipeline-{stamp}-", dir=HERE / "e2e-sources")
    )
    repo = work_root / "fixture-repo"
    make_repo(repo)
    configure_paths(work_root)
    trace_path = work_root / "pipeline-trace.jsonl"
    codex_wrapper = HERE / "test_faults" / "fake_pipeline_codex.cmd"
    reviewer = HERE / "test_faults" / "fake_pipeline_dsh.py"
    os.environ["RELAY_FAKE_PYTHON"] = sys.executable
    os.environ["CODEX_BIN"] = str(codex_wrapper)
    os.environ["CODEX_BIN_COMMAND_JSON"] = json.dumps(
        [sys.executable, str(HERE / "test_faults" / "fake_pipeline_codex.py")]
    )
    os.environ["DSH_BIN"] = str(reviewer)
    os.environ["RELAY_PIPELINE_ALLOW_SYNTHETIC_REVIEW"] = "1"
    os.environ["RELAY_PIPELINE_E2E_TRACE"] = str(trace_path)
    os.environ["RELAY_FAKE_PIPELINE_CODEX_SLEEP"] = "0.6"
    os.environ["RELAY_FAKE_PIPELINE_DSH_SLEEP"] = "4.0"
    os.environ["RELAY_PIPELINE_REVIEW_TIMEOUT"] = "60"
    os.environ["RELAY_TEST_TIMEOUT"] = "60"
    os.environ["RELAY_CODEX_TIMEOUT"] = "60"

    before = source_snapshot(repo)
    create_task(repo, "E2E-A", [], "pipeline-a.txt")
    create_task(repo, "E2E-B", [], "pipeline-b.txt")
    create_task(repo, "E2E-C", ["E2E-A", "E2E-B"], "pipeline-c.txt")

    runner = pipeline.PipelineRunner(
        queue_id="phase-a-synthetic",
        reviewer_mode="synthetic",
        reviewer_bin=reviewer,
    )
    runner_result = runner.run(timeout=120, poll_seconds=0.1)
    after = source_snapshot(repo)
    tasks = {item["task_id"]: item for item in pipeline.list_tasks()}
    trace = trace_records(trace_path)
    all_events = pipeline.events()
    revisions = {
        task_id: pipeline.revisions(task_id)
        for task_id in ("E2E-A", "E2E-B", "E2E-C")
    }
    bundle_checks = []
    patch_refs = []
    with pipeline.connect() as connection:
        bundle_rows = connection.execute(
            "SELECT * FROM pipeline_bundles ORDER BY created_at, bundle_id"
        ).fetchall()
    for row in bundle_rows:
        bundle = {
            "bundle_id": row["bundle_id"],
            "task_id": row["task_id"],
            "revision": row["revision"],
            "bundle_path": str(relay.ROOT / row["bundle_path"]),
            "snapshot_hash": row["snapshot_hash"],
            "bundle_hash": row["bundle_hash"],
        }
        bundle_checks.append(pipeline.verify_bundle(bundle))
        patch_text = (Path(bundle["bundle_path"]) / "patch.diff").read_text(
            encoding="utf-8", errors="replace"
        )
        patch_refs.append(
            {
                "bundle_id": bundle["bundle_id"],
                "relative_headers": (
                    "review-bundles" not in patch_text
                    and "pipeline-state" not in patch_text
                    and str(work_root) not in patch_text
                ),
            }
        )
    if runner_result["errors"]:
        partial = {
            "schema": "agent_relay.phase_a_pipeline_e2e.v1",
            "status": "FAIL",
            "runner": runner_result,
            "tasks": tasks,
            "events": all_events,
            "trace": trace,
            "work_root": str(work_root),
        }
        (evidence_dir / "result.json").write_text(
            json.dumps(partial, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(partial, indent=2, ensure_ascii=False))
        return 2

    def trace_time(task_id: str, actor: str, event: str, revision: int | None = None) -> str:
        matches = [
            item
            for item in trace
            if item.get("task_id") == task_id
            and item.get("actor") == actor
            and item.get("event") == event
            and (revision is None or int(item.get("revision")) == revision)
        ]
        if len(matches) != 1:
            raise AssertionError(
                f"Expected one trace for {task_id}/{actor}/{event}/{revision}, got {matches}"
            )
        return matches[0]["timestamp"]

    b_start = trace_time("E2E-B", "codex-shim", "start")
    a_review_start = trace_time("E2E-A", "dsh-shim", "start", 1)
    a_review_end = trace_time("E2E-A", "dsh-shim", "end", 1)
    a_repair_end = trace_time("E2E-A", "codex-shim", "end", 2)
    a_review2_end = trace_time("E2E-A", "dsh-shim", "end", 2)
    c_start = trace_time("E2E-C", "codex-shim", "start", 1)
    event_types = Counter(item["event_type"] for item in all_events)
    requested = [
        item for item in all_events
        if item["event_type"] == "TASK_REVIEW_REQUESTED"
    ]
    received = [
        item for item in all_events
        if item["event_type"] == "REVIEW_RESULT_RECEIVED"
    ]
    checks = {
        "A_integration_ready": tasks["E2E-A"]["status"] == "INTEGRATION_READY",
        "B_integration_ready": tasks["E2E-B"]["status"] == "INTEGRATION_READY",
        "C_integration_ready": tasks["E2E-C"]["status"] == "INTEGRATION_READY",
        "A_has_two_revisions": len(revisions["E2E-A"]) == 2,
        "A_first_review_changes_required": any(
            item["event_type"] == "REVIEW_RESULT_RECEIVED"
            and item["task_id"] == "E2E-A"
            and item["revision"] == 1
            and item["payload"]["verdict"] == "CHANGES_REQUIRED"
            for item in all_events
        ),
        "A_second_review_pass": any(
            item["event_type"] == "REVIEW_RESULT_RECEIVED"
            and item["task_id"] == "E2E-A"
            and item["revision"] == 2
            and item["payload"]["verdict"] == "PASS"
            for item in all_events
        ),
        "B_ran_while_A_reviewed": a_review_start < b_start < a_review_end,
        "A_repair_finished_before_its_second_review": a_repair_end < a_review2_end,
        "C_started_after_A_PASS": a_review2_end < c_start,
        "review_requests_emitted": len(requested) == 4,
        "review_results_emitted": len(received) == 4,
        "source_head_unchanged": before["head"] == after["head"],
        "source_status_unchanged": before["status_sha256"] == after["status_sha256"],
        "all_bundle_hashes_verified": len(bundle_checks) == 4
        and all(item["verified"] for item in bundle_checks),
        "all_patch_headers_relative": all(
            item["relative_headers"] for item in patch_refs
        ),
        "dirty_baseline_manifest_present": all(
            task["baseline_dirty_manifest_sha256"] for task in tasks.values()
        ),
        "no_runner_errors": not runner_result["errors"],
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    result = {
        "schema": "agent_relay.phase_a_pipeline_e2e.v1",
        "status": status,
        "synthetic_providers": {
            "codex": "test_faults/fake_pipeline_codex.py",
            "dsh_review_contract_shim": "test_faults/fake_pipeline_dsh.py",
            "real_dsh_run": False,
        },
        "security": pipeline.security_status(),
        "checks": checks,
        "event_counts": dict(event_types),
        "tasks": tasks,
        "revisions": revisions,
        "bundle_checks": bundle_checks,
        "patch_refs": patch_refs,
        "source": {
            "before": before,
            "after": after,
            "unchanged": before == after,
        },
        "runner": runner_result,
        "trace": trace,
        "work_root": str(work_root),
        "completed_at": pipeline.utc_now(),
    }
    (evidence_dir / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": status, "checks": checks, "evidence": str(evidence_dir)}, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
