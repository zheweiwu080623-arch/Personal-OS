#!/usr/bin/env python3
"""Controlled Codex -> frozen-review -> DSH pipeline.

Phase A adds queueing, dependency gates, immutable review bundles, and
parallel implementation/review slots while reusing the existing Relay task,
worktree, lease, test, quality-gate, and Receipt primitives.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import git_audit
import relay


PHASE_A_QUEUE = "contracts/phase_a_task_queue.v1.json"
READY_DEPENDENCY_STATES = {"PASS", "VERIFIED", "INTEGRATION_READY"}
REVIEW_BLOCKING_SEVERITIES = {"BLOCKING", "CRITICAL", "HIGH"}
PIPELINE_STATUSES = {
    "READY",
    "IMPLEMENTING",
    "REVIEW_PENDING",
    "REVIEWING",
    "PASS",
    "CHANGES_REQUIRED",
    "BLOCKED",
    "VERIFIED",
    "RE_REVIEW",
    "INTEGRATION_READY",
}
PIPELINE_TERMINAL = {"BLOCKED", "INTEGRATION_READY"}
PIPELINE_TRANSITIONS = {
    "READY": {"IMPLEMENTING", "BLOCKED"},
    "IMPLEMENTING": {"REVIEW_PENDING", "BLOCKED"},
    "REVIEW_PENDING": {"REVIEWING", "BLOCKED"},
    "REVIEWING": {"PASS", "CHANGES_REQUIRED", "BLOCKED", "RE_REVIEW"},
    "PASS": {"VERIFIED"},
    "VERIFIED": {"INTEGRATION_READY", "BLOCKED"},
    "CHANGES_REQUIRED": {"RE_REVIEW", "BLOCKED"},
    "RE_REVIEW": {"VERIFIED", "CHANGES_REQUIRED", "BLOCKED"},
    "BLOCKED": set(),
    "INTEGRATION_READY": set(),
}

TASK_COLUMNS = {
    "kind": "TEXT NOT NULL DEFAULT 'TASK'",
    "title": "TEXT NOT NULL DEFAULT ''",
    "repository_id": "TEXT NOT NULL DEFAULT ''",
    "source_repo": "TEXT NOT NULL DEFAULT ''",
    "dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
    "acceptance_criteria_json": "TEXT NOT NULL DEFAULT '[]'",
    "test_commands_json": "TEXT NOT NULL DEFAULT '[]'",
    "constraints_json": "TEXT NOT NULL DEFAULT '[]'",
    "allowed_paths_json": "TEXT NOT NULL DEFAULT '[]'",
    "baseline_head": "TEXT",
    "baseline_dirty_manifest_ref": "TEXT",
    "baseline_dirty_manifest_sha256": "TEXT",
    "revision": "INTEGER NOT NULL DEFAULT 0",
    "parent_task_id": "TEXT",
    "repair_for_revision": "INTEGER",
    "relay_task_id": "TEXT",
    "worktree_path": "TEXT",
    "current_bundle_id": "TEXT",
    "current_bundle_path": "TEXT",
    "current_bundle_hash": "TEXT",
    "current_snapshot_hash": "TEXT",
    "review_status": "TEXT",
    "review_result_ref": "TEXT",
    "queue_id": "TEXT",
    "enabled": "INTEGER NOT NULL DEFAULT 1",
    "priority": "INTEGER NOT NULL DEFAULT 100",
    "last_error": "TEXT",
    "created_at": "TEXT NOT NULL",
    "updated_at": "TEXT NOT NULL",
}


class PipelineError(RuntimeError):
    """A fail-closed pipeline error with a stable category."""

    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pipeline_root() -> Path:
    return Path(relay.ROOT)


def pipeline_db_path() -> Path:
    return Path(relay.DB_PATH)


def pipeline_state_dir() -> Path:
    return pipeline_root() / "pipeline-state"


def review_bundles_dir() -> Path:
    return pipeline_root() / "review-bundles"


def review_results_dir() -> Path:
    return pipeline_root() / "review-results"


def queues_dir() -> Path:
    return pipeline_root() / "queues"


def security_dir() -> Path:
    return pipeline_root() / "security"


def ensure_dirs() -> None:
    relay.ensure_dirs()
    for path in (
        pipeline_state_dir(),
        pipeline_state_dir() / "baselines",
        pipeline_state_dir() / "snapshots",
        review_bundles_dir(),
        review_results_dir(),
        queues_dir(),
        security_dir(),
    ):
        path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, value: Any) -> None:
    relay.write_json(path, value)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        raise PipelineError(
            "JSON_INVALID", f"Cannot read JSON artifact {path.name}: {error}"
        ) from error
    if not isinstance(value, dict):
        raise PipelineError("JSON_INVALID", f"{path.name} must contain an object")
    return value


def redact_known_paths(value: str, paths: list[Path]) -> str:
    redacted = value
    variants: set[str] = set()
    for path in paths:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        raw = str(resolved)
        variants.add(raw)
        variants.add(raw.replace("\\", "/"))
        variants.add(raw.replace("\\", "/").replace(" ", "%20"))
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            redacted = redacted.replace(variant, "<path>")
    return relay.redact_dsh_paths(redacted)


def relative_ref(path: Path) -> str:
    return path.resolve().relative_to(pipeline_root().resolve()).as_posix()


@contextmanager
def connect():
    ensure_dirs()
    connection = sqlite3.connect(pipeline_db_path(), timeout=30)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS pipeline_tasks (
                task_id TEXT PRIMARY KEY,
                objective TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pipeline_revisions (
                revision_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                executor_task_id TEXT,
                status TEXT NOT NULL,
                baseline_head TEXT,
                baseline_dirty_manifest_sha256 TEXT,
                worktree_path TEXT,
                changed_files_json TEXT NOT NULL DEFAULT '[]',
                test_evidence_json TEXT NOT NULL DEFAULT '[]',
                implementation_report_ref TEXT,
                bundle_id TEXT,
                snapshot_hash TEXT,
                bundle_hash TEXT,
                review_result_ref TEXT,
                created_at TEXT NOT NULL,
                frozen_at TEXT,
                reviewed_at TEXT,
                UNIQUE(task_id, revision)
            );
            CREATE TABLE IF NOT EXISTS pipeline_bundles (
                bundle_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                bundle_path TEXT NOT NULL,
                snapshot_hash TEXT NOT NULL,
                bundle_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pipeline_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                task_id TEXT NOT NULL,
                revision INTEGER,
                bundle_id TEXT,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        existing = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(pipeline_tasks)").fetchall()
        }
        for name, declaration in TASK_COLUMNS.items():
            if name not in existing:
                connection.execute(
                    f"ALTER TABLE pipeline_tasks ADD COLUMN {name} {declaration}"
                )
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    task = dict(row)
    for source, target in (
        ("dependencies_json", "dependencies"),
        ("acceptance_criteria_json", "acceptance_criteria"),
        ("test_commands_json", "test_commands"),
        ("constraints_json", "constraints"),
        ("allowed_paths_json", "allowed_paths"),
    ):
        task[target] = json.loads(task.pop(source) or "[]")
    task["enabled"] = bool(task.get("enabled"))
    return task


def get_task(task_id: str) -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM pipeline_tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
    if row is None:
        raise PipelineError("TASK_NOT_FOUND", f"Unknown pipeline task: {task_id}")
    return row_to_task(row)


def list_tasks(
    *, queue_id: str | None = None, enabled: bool | None = None
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    values: list[Any] = []
    if queue_id is not None:
        clauses.append("queue_id = ?")
        values.append(queue_id)
    if enabled is not None:
        clauses.append("enabled = ?")
        values.append(1 if enabled else 0)
    sql = "SELECT * FROM pipeline_tasks"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY priority, created_at, task_id"
    with connect() as connection:
        rows = connection.execute(sql, values).fetchall()
    return [row_to_task(row) for row in rows]


def write_task_snapshot(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    path = pipeline_state_dir() / "tasks" / f"{task_id}.json"
    write_json(path, task)
    return task


def emit_event(
    event_type: str,
    task_id: str,
    *,
    revision: int | None = None,
    bundle_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO pipeline_events(
                event_type, task_id, revision, bundle_id, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                event_type,
                task_id,
                revision,
                bundle_id,
                json.dumps(payload or {}, ensure_ascii=False),
                utc_now(),
            ),
        )
        return int(cursor.lastrowid)


def update_fields(task_id: str, **fields: Any) -> dict[str, Any]:
    allowed = set(TASK_COLUMNS) | {"objective", "status"}
    unknown = set(fields) - allowed
    if unknown:
        raise PipelineError("INVALID_FIELD", f"Unknown task fields: {sorted(unknown)}")
    if not fields:
        return write_task_snapshot(task_id)
    fields["updated_at"] = utc_now()
    assignments = ", ".join(f"{name} = ?" for name in fields)
    with connect() as connection:
        cursor = connection.execute(
            f"UPDATE pipeline_tasks SET {assignments} WHERE task_id = ?",
            [*fields.values(), task_id],
        )
        if cursor.rowcount != 1:
            raise PipelineError("TASK_NOT_FOUND", f"Unknown pipeline task: {task_id}")
    return write_task_snapshot(task_id)


def transition(
    task_id: str,
    to_status: str,
    reason: str,
    *,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT status, revision FROM pipeline_tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise PipelineError("TASK_NOT_FOUND", f"Unknown pipeline task: {task_id}")
        from_status = row["status"]
        if to_status not in PIPELINE_TRANSITIONS.get(from_status, set()):
            raise PipelineError(
                "INVALID_TRANSITION",
                f"Illegal pipeline transition {from_status} -> {to_status}",
            )
        connection.execute(
            "UPDATE pipeline_tasks SET status = ?, updated_at = ? WHERE task_id = ?",
            (to_status, utc_now(), task_id),
        )
        connection.execute(
            """
            INSERT INTO pipeline_events(
                event_type, task_id, revision, bundle_id, payload_json, created_at
            ) VALUES (?, ?, ?, NULL, ?, ?)
            """,
            (
                "TASK_STATE_CHANGED",
                task_id,
                int(row["revision"]),
                json.dumps(
                    {
                        "from": from_status,
                        "to": to_status,
                        "reason": reason,
                        **(payload or {}),
                    },
                    ensure_ascii=False,
                ),
                utc_now(),
            ),
        )
    return write_task_snapshot(task_id)


def create_task(
    *,
    task_id: str,
    title: str,
    objective: str,
    repository_id: str,
    source_repo: str,
    dependencies: list[str],
    acceptance_criteria: list[str],
    test_commands: list[list[str]],
    constraints: list[str],
    allowed_paths: list[str] | None = None,
    queue_id: str | None = None,
    enabled: bool = True,
    priority: int = 100,
    kind: str = "TASK",
    parent_task_id: str | None = None,
    repair_for_revision: int | None = None,
) -> dict[str, Any]:
    if not task_id.strip() or not objective.strip():
        raise PipelineError("INVALID_TASK", "task_id and objective are required")
    if not acceptance_criteria:
        raise PipelineError("INVALID_TASK", "acceptance criteria are required")
    if not test_commands:
        raise PipelineError("INVALID_TASK", "at least one test command is required")
    source = Path(source_repo).resolve()
    state = git_audit.repository_state(source)
    baseline = build_baseline_dirty_manifest(source, task_id, allowed_paths)
    manifest_path = pipeline_state_dir() / "baselines" / f"{task_id}.json"
    write_json(manifest_path, baseline)
    baseline_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    now = utc_now()
    try:
        with connect() as connection:
            connection.execute(
                """
                INSERT INTO pipeline_tasks (
                    task_id, objective, status, kind, title, repository_id,
                    source_repo, dependencies_json, acceptance_criteria_json,
                    test_commands_json, constraints_json, allowed_paths_json,
                    baseline_head, baseline_dirty_manifest_ref,
                    baseline_dirty_manifest_sha256, revision, parent_task_id,
                    repair_for_revision, queue_id, enabled, priority,
                    created_at, updated_at
                ) VALUES (
                    ?, ?, 'READY', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0,
                    ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    task_id,
                    objective.strip(),
                    kind,
                    title.strip() or task_id,
                    repository_id,
                    str(source),
                    json.dumps(dependencies, ensure_ascii=False),
                    json.dumps(acceptance_criteria, ensure_ascii=False),
                    json.dumps(test_commands, ensure_ascii=False),
                    json.dumps(constraints, ensure_ascii=False),
                    json.dumps(allowed_paths or [], ensure_ascii=False),
                    state["head"],
                    relative_ref(manifest_path),
                    baseline_hash,
                    parent_task_id,
                    repair_for_revision,
                    queue_id,
                    1 if enabled else 0,
                    priority,
                    now,
                    now,
                ),
            )
    except sqlite3.IntegrityError as error:
        raise PipelineError("TASK_EXISTS", f"Pipeline task already exists: {task_id}") from error
    emit_event(
        "TASK_CREATED",
        task_id,
        payload={
            "repository_id": repository_id,
            "baseline_head": state["head"],
            "baseline_dirty_manifest_sha256": baseline_hash,
            "queue_id": queue_id,
            "enabled": enabled,
        },
    )
    return write_task_snapshot(task_id)


def _tree_status_entries(repo: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    raw = git_audit.run_git(
        repo,
        ["diff", "--name-status", "-z", "--find-renames", "HEAD", "--"],
    ).stdout
    parts = [item.decode("utf-8", errors="replace") for item in raw.split(b"\0") if item]
    index = 0
    while index < len(parts):
        status = parts[index]
        index += 1
        old_path = None
        if index >= len(parts):
            break
        path = parts[index]
        index += 1
        if status[:1] in {"R", "C"}:
            if index >= len(parts):
                break
            old_path = path
            path = parts[index]
            index += 1
        entries.append(
            baseline_file_entry(repo, path, status=status, old_path=old_path)
        )
    untracked = git_audit.run_git(
        repo, ["ls-files", "--others", "--exclude-standard", "-z"]
    ).stdout
    for raw_path in sorted(item for item in untracked.split(b"\0") if item):
        path = raw_path.decode("utf-8", errors="replace")
        entries.append(baseline_file_entry(repo, path, status="??"))
    return entries


def baseline_file_entry(
    repo: Path, path: str, *, status: str, old_path: str | None = None
) -> dict[str, Any]:
    absolute = repo / path
    entry: dict[str, Any] = {
        "path": path,
        "status": status,
        "old_path": old_path,
    }
    if not absolute.exists() and not absolute.is_symlink():
        entry.update({"kind": "deleted_or_missing", "size": None, "sha256": None})
        return entry
    kind, digest, binary, size = git_audit.classify_file(absolute)
    entry.update(
        {
            "kind": kind,
            "size": size,
            "sha256": digest,
            "binary": binary,
        }
    )
    if kind == "symlink":
        entry["link_target"] = os.readlink(absolute)
    return entry


def build_baseline_dirty_manifest(
    repo: Path, task_id: str, allowed_paths: list[str] | None = None
) -> dict[str, Any]:
    state = git_audit.repository_state(repo)
    entries = _tree_status_entries(Path(state["top_level"]))
    known_paths = {item["path"] for item in entries}
    ignored_allowed_files = sorted(
        _allowed_relative_files(repo, allowed_paths) - known_paths
    )
    entries.extend(
        baseline_file_entry(repo, path, status="!!")
        for path in ignored_allowed_files
    )
    sensitive = [
        item["path"]
        for item in entries
        if git_audit.path_exclusion(item["path"]) == "credential_or_secret_pattern"
    ]
    return {
        "schema": "agent_relay.pipeline_baseline_dirty.v1",
        "task_id": task_id,
        "repository": state["remote"] or Path(state["top_level"]).name,
        "head": state["head"],
        "branch": state["branch"],
        "clean": state["clean"],
        "status_sha256": state["status_sha256"],
        "status_porcelain": relay.redact_text(state["status_porcelain"]),
        "entries": entries,
        "ignored_allowed_files": ignored_allowed_files,
        "sensitive_paths_present": sensitive,
        "captured_at": utc_now(),
    }


def seed_phase_a() -> list[dict[str, Any]]:
    path = pipeline_root() / PHASE_A_QUEUE
    definition = read_json(path)
    queue_id = str(definition["queue_id"])
    materialized: list[dict[str, Any]] = []
    for item in definition["tasks"]:
        task_id = str(item["task_id"])
        try:
            existing = get_task(task_id)
        except PipelineError as error:
            if error.category != "TASK_NOT_FOUND":
                raise
            existing = None
        if existing is not None:
            if existing.get("queue_id") != queue_id:
                raise PipelineError(
                    "QUEUE_CONFLICT",
                    f"{task_id} exists outside queue {queue_id}",
                )
            materialized.append(existing)
            continue
        source_repo = (pipeline_root() / item["source_repo"]).resolve()
        materialized.append(
            create_task(
                task_id=task_id,
                title=item["title"],
                objective=item["objective"],
                repository_id=item["repository_id"],
                source_repo=str(source_repo),
                dependencies=list(item["dependencies"]),
                acceptance_criteria=list(item["acceptance_criteria"]),
                test_commands=[list(command) for command in item["test_commands"]],
                constraints=list(item["constraints"]),
                queue_id=queue_id,
                enabled=False,
                priority=int(item.get("priority", 100)),
            )
        )
    manifest = {
        "schema": "agent_relay.pipeline_queue_manifest.v1",
        "queue_id": queue_id,
        "source_contract": PHASE_A_QUEUE,
        "enabled": False,
        "approval_required": True,
        "task_ids": [item["task_id"] for item in materialized],
        "materialized_at": utc_now(),
    }
    write_json(queues_dir() / f"{queue_id}.json", manifest)
    return materialized


def set_queue_enabled(queue_id: str, enabled: bool) -> int:
    with connect() as connection:
        cursor = connection.execute(
            "UPDATE pipeline_tasks SET enabled = ?, updated_at = ? WHERE queue_id = ?",
            (1 if enabled else 0, utc_now(), queue_id),
        )
        count = cursor.rowcount
    relative = queues_dir() / f"{queue_id}.json"
    if relative.exists():
        value = read_json(relative)
        value["enabled"] = enabled
        value["changed_at"] = utc_now()
        write_json(relative, value)
    for task in list_tasks(queue_id=queue_id):
        write_task_snapshot(task["task_id"])
    emit_event(
        "QUEUE_ENABLEMENT_CHANGED",
        queue_id,
        payload={"enabled": enabled, "task_count": count},
    )
    return count


def dependencies_satisfied(task: dict[str, Any]) -> tuple[bool, list[str]]:
    if task.get("kind") == "REPAIR":
        return True, []
    waiting: list[str] = []
    for dependency in task.get("dependencies") or []:
        try:
            state = get_task(dependency)["status"]
        except PipelineError:
            waiting.append(f"{dependency}:MISSING")
            continue
        if state not in READY_DEPENDENCY_STATES:
            waiting.append(f"{dependency}:{state}")
    return not waiting, waiting


def _safe_copy_worktree_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        target = os.readlink(source)
        if destination.exists() or destination.is_symlink():
            destination.unlink()
        os.symlink(target, destination)
        return
    if destination.exists() and destination.is_symlink():
        destination.unlink()
    shutil.copy2(source, destination)


def _allowed_relative_files(
    root: Path, allowed_paths: list[str] | None
) -> set[str]:
    """Expand allowed paths without allowing escapes outside the worktree."""

    selected: set[str] = set()
    if not allowed_paths:
        return selected
    resolved_root = root.resolve()
    for raw_path in allowed_paths:
        value = str(raw_path or "").strip()
        if not value:
            continue
        relative_path = Path(value)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise PipelineError(
                "ALLOWED_PATH_INVALID",
                f"Allowed path must stay inside the worktree: {value}",
            )
        candidate = (root / relative_path).resolve()
        try:
            candidate.relative_to(resolved_root)
        except ValueError as error:
            raise PipelineError(
                "ALLOWED_PATH_INVALID",
                f"Allowed path escapes the worktree: {value}",
            ) from error
        if not candidate.exists() and not candidate.is_symlink():
            continue
        if candidate.is_file() or candidate.is_symlink():
            selected.add(candidate.relative_to(resolved_root).as_posix())
            continue
        for current, directories, names in os.walk(candidate, followlinks=False):
            current_path = Path(current)
            directories[:] = [
                name
                for name in directories
                if name != ".git" and not (current_path / name).is_symlink()
            ]
            for name in names:
                path = current_path / name
                if path.is_file() or path.is_symlink():
                    selected.add(path.relative_to(resolved_root).as_posix())
    return selected


def overlay_source_working_tree(
    source_repo: Path,
    worktree: Path,
    *,
    include_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Copy the current unignored source tree into Relay's HEAD clone.

    This preserves the user's current dirty baseline in a disposable clone.
    Ignored files are copied only when explicitly selected by allowed_paths;
    credential-like paths remain blocked.
    """

    raw = git_audit.run_git(
        source_repo, ["ls-files", "-co", "--exclude-standard", "-z"]
    ).stdout
    regular_paths = {
        item.decode("utf-8", errors="replace")
        for item in raw.split(b"\0")
        if item
    }
    allowed_files = _allowed_relative_files(source_repo, include_paths)
    selected_paths = regular_paths | allowed_files
    copied: list[str] = []
    blocked: list[dict[str, str]] = []
    for relative in sorted(selected_paths):
        reason = git_audit.path_exclusion(relative)
        if reason:
            blocked.append({"path": relative, "reason": reason})
            continue
        source = source_repo / relative
        if not source.exists() and not source.is_symlink():
            continue
        _safe_copy_worktree_file(source, worktree / relative)
        copied.append(relative)
    if blocked:
        sensitive = [
            item for item in blocked
            if item["reason"] == "credential_or_secret_pattern"
        ]
        if sensitive:
            raise PipelineError(
                "SENSITIVE_BASELINE",
                "Dirty baseline contains credential-like paths: "
                + ", ".join(item["path"] for item in sensitive[:20]),
            )
    base_paths = git_audit.run_git(
        worktree, ["ls-tree", "-r", "--name-only", "-z", "HEAD"]
    ).stdout
    removed: list[str] = []
    for raw_path in base_paths.split(b"\0"):
        if not raw_path:
            continue
        relative = raw_path.decode("utf-8", errors="replace")
        source = source_repo / relative
        destination = worktree / relative
        if source.exists() or source.is_symlink():
            continue
        if destination.exists() or destination.is_symlink():
            destination.unlink()
            removed.append(relative)
    manifest = {
        "schema": "agent_relay.pipeline_baseline_overlay.v1",
        "source_repository": Path(source_repo).name,
        "copied_files": copied,
        "ignored_files_included": sorted(
            set(copied) & (allowed_files - regular_paths)
        ),
        "removed_paths": removed,
        "blocked_paths": blocked,
        "created_at": utc_now(),
    }
    return manifest


def snapshot_worktree(
    worktree: Path,
    destination: Path,
    *,
    include_paths: list[str] | None = None,
    max_files: int = 5000,
    max_total_bytes: int = 512 * 1024 * 1024,
    max_file_bytes: int = 20 * 1024 * 1024,
) -> dict[str, Any]:
    if destination.exists():
        raise PipelineError("SNAPSHOT_EXISTS", f"Snapshot already exists: {destination}")
    destination.mkdir(parents=True)
    raw = git_audit.run_git(
        worktree, ["ls-files", "-co", "--exclude-standard", "-z"]
    ).stdout
    regular_paths = {
        item.decode("utf-8", errors="replace")
        for item in raw.split(b"\0")
        if item
    }
    allowed_files = _allowed_relative_files(worktree, include_paths)
    paths = sorted(regular_paths | allowed_files)
    ignored_paths_included = sorted(allowed_files - regular_paths)
    if len(paths) > max_files:
        raise PipelineError(
            "REVIEW_BUNDLE_TOO_LARGE",
            f"Review snapshot would include {len(paths)} files, limit {max_files}",
        )
    files: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    total_bytes = 0
    for relative in paths:
        source = worktree / relative
        if not source.exists() and not source.is_symlink():
            continue
        reason = git_audit.path_exclusion(relative)
        if reason:
            excluded.append(
                {"path": relative, "reason": reason, "content_included": False}
            )
            continue
        kind, digest, binary, size = git_audit.classify_file(source)
        if size > max_file_bytes:
            excluded.append(
                {
                    "path": relative,
                    "reason": "file_size_limit",
                    "content_included": False,
                    "sha256": digest,
                    "size": size,
                }
            )
            continue
        total_bytes += size
        if total_bytes > max_total_bytes:
            raise PipelineError(
                "REVIEW_BUNDLE_TOO_LARGE",
                f"Review snapshot exceeds {max_total_bytes} bytes",
            )
        target = destination / relative
        _safe_copy_worktree_file(source, target)
        files.append(
            {
                "path": relative,
                "kind": kind,
                "binary": binary,
                "size": size,
                "sha256": digest,
            }
        )
    return {
        "schema": "agent_relay.review_snapshot.v1",
        "files": files,
        "excluded": excluded,
        "ignored_paths_included": ignored_paths_included,
        "total_bytes": total_bytes,
        "complete": not any(
            item.get("reason") == "credential_or_secret_pattern"
            for item in excluded
        ),
        "created_at": utc_now(),
    }


def _file_hashes(root: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    if not root.exists():
        return result
    for current, _, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in names:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            kind, digest, binary, size = git_audit.classify_file(path)
            result[relative] = {
                "kind": kind,
                "sha256": digest,
                "binary": binary,
                "size": size,
            }
    return result


def task_diff(baseline: Path, final: Path) -> tuple[str, list[dict[str, Any]]]:
    before = _file_hashes(baseline)
    after = _file_hashes(final)
    changes: list[dict[str, Any]] = []
    for path in sorted(set(before) | set(after)):
        if path not in before:
            status = "A"
        elif path not in after:
            status = "D"
        elif before[path]["sha256"] != after[path]["sha256"]:
            status = "M"
        else:
            continue
        changes.append(
            {
                "path": path,
                "status": status,
                "before": before.get(path),
                "after": after.get(path),
            }
        )
    common = Path(os.path.commonpath([baseline, final]))
    baseline_arg = Path(os.path.relpath(baseline, common)).as_posix()
    final_arg = Path(os.path.relpath(final, common)).as_posix()
    result = subprocess.run(
        [
            "git",
            "diff",
            "--no-index",
            "--binary",
            "--full-index",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            "--",
            baseline_arg,
            final_arg,
        ],
        cwd=str(common),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        shell=False,
    )
    patch = result.stdout.decode("utf-8", errors="replace")
    old_prefix = f"a/{baseline_arg}/"
    new_prefix = f"b/{final_arg}/"
    patch = (
        patch.replace(old_prefix, "a/")
        .replace(new_prefix, "b/")
        .replace(f"a/{final_arg}/", "a/")
        .replace(f"b/{baseline_arg}/", "b/")
    )
    patch = patch.replace(f"--- a/{baseline_arg}/", "--- a/")
    patch = patch.replace(f"+++ b/{final_arg}/", "+++ b/")
    return patch, changes


def tree_hash(root: Path, *, exclude: set[str] | None = None) -> str:
    excluded = exclude or set()
    digest = hashlib.sha256()
    for current, directories, names in os.walk(root, followlinks=False):
        directories.sort()
        names.sort()
        current_path = Path(current)
        for name in names:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if relative in excluded:
                continue
            kind, content_hash, _, size = git_audit.classify_file(path)
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(kind.encode("ascii"))
            digest.update(b"\0")
            digest.update(str(size).encode("ascii"))
            digest.update(b"\0")
            digest.update(content_hash.encode("ascii"))
            digest.update(b"\0")
    return digest.hexdigest()


def _review_request_prompt(task: dict[str, Any], revision: int) -> str:
    criteria = " | ".join(
        f"{index}. {item}"
        for index, item in enumerate(task["acceptance_criteria"], start=1)
    )
    return (
        "READ-ONLY INDEPENDENT REVIEW. You are not the implementer and must not "
        "modify source. Review only review-request.json and the files below it "
        "inside the current fixed review bundle. Do not resolve or read absolute "
        "paths, parent directories, credentials, personal directories, or other "
        "workspaces. Your entire final answer MUST be one JSON object with no "
        "Markdown or prose. "
        f"TASK_ID: {task['task_id']} REVISION: {revision} "
        f"OBJECTIVE: {task['objective']} ACCEPTANCE CRITERIA: {criteria} "
        "Evaluate every acceptance criterion. A PASS requires the exact "
        "snapshot_hash, no blocking findings, and test evidence. Every finding "
        "must include severity, file, line_or_function, evidence, required_change, "
        "and regression_risk. Return schema "
        '"agent_relay.review_result.v2" with fields task_id, revision, '
        'snapshot_hash, verdict (PASS|CHANGES_REQUIRED|BLOCKED), summary, '
        'findings, tests_observed, criteria_evidence. '
        "tests_observed MUST be a non-empty array of strings, not objects. "
        "criteria_evidence MUST contain one object per acceptance criterion; "
        "status MUST be exactly SATISFIED, UNSATISFIED, or UNKNOWN; "
        "evidence_refs MUST be relative paths that exist in this bundle. "
        "Final answer JSON only."
    )


def normalize_criterion_text(value: Any) -> str:
    text = " ".join(str(value or "").strip().split())
    return re.sub(r"^\d+\s*[\.\)]\s*", "", text)


def validate_review_result(
    value: dict[str, Any],
    *,
    task: dict[str, Any],
    revision: int,
    snapshot_hash: str,
    bundle_root: Path | None = None,
) -> dict[str, Any]:
    schema_was_inferred = False
    if "schema" not in value:
        value["schema"] = "agent_relay.review_result.v2"
        schema_was_inferred = True
    if value.get("schema") != "agent_relay.review_result.v2":
        raise PipelineError("REVIEW_CONTRACT_INVALID", "Unexpected review schema")
    if value.get("task_id") != task["task_id"]:
        raise PipelineError("REVIEW_CONTRACT_INVALID", "Review task_id mismatch")
    if int(value.get("revision") or 0) != int(revision):
        raise PipelineError("REVIEW_CONTRACT_INVALID", "Review revision mismatch")
    if value.get("snapshot_hash") != snapshot_hash:
        raise PipelineError("REVIEW_CONTRACT_INVALID", "Review snapshot_hash mismatch")
    verdict = str(value.get("verdict") or "").upper()
    if verdict not in {"PASS", "CHANGES_REQUIRED", "BLOCKED"}:
        raise PipelineError("REVIEW_CONTRACT_INVALID", f"Invalid verdict: {verdict}")
    summary = str(value.get("summary") or "").strip()
    if not summary:
        raise PipelineError("REVIEW_CONTRACT_INVALID", "Review summary is required")
    findings = value.get("findings")
    if not isinstance(findings, list):
        raise PipelineError("REVIEW_CONTRACT_INVALID", "findings must be an array")
    parsed_findings: list[dict[str, Any]] = []
    for finding in findings:
        if not isinstance(finding, dict):
            raise PipelineError("REVIEW_CONTRACT_INVALID", "finding must be an object")
        severity = str(finding.get("severity") or "").upper()
        if severity not in {"BLOCKING", "CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"}:
            raise PipelineError("REVIEW_CONTRACT_INVALID", "invalid finding severity")
        required = (
            "file",
            "line_or_function",
            "evidence",
            "required_change",
            "regression_risk",
        )
        if any(not str(finding.get(key) or "").strip() for key in required):
            raise PipelineError(
                "REVIEW_CONTRACT_INVALID",
                "each finding requires file, line_or_function, evidence, "
                "required_change, and regression_risk",
            )
        parsed_findings.append({**finding, "severity": severity})
    blocking = [
        item for item in parsed_findings
        if item["severity"] in REVIEW_BLOCKING_SEVERITIES
    ]
    observed = value.get("tests_observed")
    if (
        not isinstance(observed, list)
        or not observed
        or any(not isinstance(item, str) or not item.strip() for item in observed)
    ):
        raise PipelineError(
            "REVIEW_CONTRACT_INVALID", "tests_observed must be non-empty strings"
        )
    criteria = value.get("criteria_evidence")
    if not isinstance(criteria, list):
        raise PipelineError(
            "REVIEW_CONTRACT_INVALID", "criteria_evidence must be an array"
        )
    expected = [
        normalize_criterion_text(item) for item in task["acceptance_criteria"]
    ]
    provided = {
        normalize_criterion_text(item.get("criterion")): item
        for item in criteria
        if isinstance(item, dict)
    }
    missing = [item for item in expected if item not in provided]
    unsatisfied = [
        item
        for item in expected
        if item in provided
        and (
            provided[item].get("status") != "SATISFIED"
            or not provided[item].get("evidence_refs")
        )
    ]
    if verdict == "PASS" and (
        blocking or missing or unsatisfied or len(criteria) != len(expected)
    ):
        raise PipelineError(
            "REVIEW_CONTRACT_INVALID",
            "PASS lacks complete criterion evidence or contains blocking findings",
        )
    if verdict == "CHANGES_REQUIRED" and not parsed_findings:
        raise PipelineError(
            "REVIEW_CONTRACT_INVALID", "CHANGES_REQUIRED requires findings"
        )
    if bundle_root is not None:
        root = bundle_root.resolve()
        invalid_refs: list[str] = []
        for criterion, entry in provided.items():
            for ref in entry.get("evidence_refs") or []:
                if not isinstance(ref, str) or not ref.strip():
                    invalid_refs.append(f"{criterion}:<empty>")
                    continue
                candidate = (root / ref).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    invalid_refs.append(ref)
                    continue
                if not candidate.exists():
                    invalid_refs.append(ref)
        if invalid_refs:
            raise PipelineError(
                "REVIEW_CONTRACT_INVALID",
                "criterion evidence refs must exist inside the review bundle: "
                + ", ".join(sorted(set(invalid_refs))),
            )
    return {
        **value,
        "schema_inferred": schema_was_inferred,
        "verdict": verdict,
        "summary": summary,
        "findings": parsed_findings,
        "criteria_evidence": criteria,
        "missing_criteria": missing,
        "unsatisfied_criteria": unsatisfied,
        "criteria_evidence": [
            {
                **entry,
                "criterion": next(
                    (
                        original
                        for original in task["acceptance_criteria"]
                        if normalize_criterion_text(original)
                        == normalize_criterion_text(entry.get("criterion"))
                    ),
                    entry.get("criterion"),
                ),
            }
            for entry in criteria
        ],
    }


def create_review_bundle(
    task: dict[str, Any],
    revision: int,
    *,
    executor_task: dict[str, Any],
    baseline_snapshot: Path,
    test_results: dict[str, Any],
    codex_result: dict[str, Any],
) -> dict[str, Any]:
    worktree = Path(executor_task["worktree_path"])
    bundle_id = f"{task['task_id']}-r{revision}-{uuid.uuid4().hex[:10]}"
    bundle_root = review_bundles_dir() / task["task_id"] / bundle_id
    if bundle_root.exists():
        raise PipelineError("BUNDLE_EXISTS", f"Review bundle exists: {bundle_id}")
    bundle_root.mkdir(parents=True)
    snapshot_dir = bundle_root / "snapshot"
    snapshot = snapshot_worktree(
        worktree,
        snapshot_dir,
        include_paths=task.get("allowed_paths") or [],
    )
    patch, changed_files = task_diff(baseline_snapshot, snapshot_dir)
    if not changed_files:
        raise PipelineError("EMPTY_CHANGE_SET", "Review bundle has no task-specific changes")
    patch_path = bundle_root / "patch.diff"
    patch_path.write_text(patch, encoding="utf-8")
    manifest_path = bundle_root / "FILE_MANIFEST.json"
    write_json(
        manifest_path,
        {
            "schema": "agent_relay.review_file_manifest.v1",
            "task_id": task["task_id"],
            "revision": revision,
            "baseline_head": task["baseline_head"],
            "changed_files": changed_files,
            "snapshot": snapshot,
        },
    )
    log_refs: list[str] = []
    for item in test_results["results"]:
        for key in ("stdout_log", "stderr_log"):
            raw_ref = item.get(key)
            if not raw_ref:
                continue
            source = Path(raw_ref)
            if not source.exists():
                continue
            destination = bundle_root / "test-logs" / source.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            sanitized = relay.redact_dsh_paths(
                source.read_text(encoding="utf-8", errors="replace")
            )
            destination.write_text(sanitized, encoding="utf-8")
            log_refs.append(destination.relative_to(bundle_root).as_posix())
    final_message = redact_known_paths(
        str(codex_result.get("final_message") or ""),
        [
            worktree,
            Path(task["source_repo"]),
            pipeline_root(),
            Path(relay.ROOT),
        ],
    )
    report_path = bundle_root / "IMPLEMENTATION_REPORT.md"
    report_path.write_text(
        "\n".join(
            [
                f"# Implementation Report: {task['title']}",
                "",
                f"- Task: `{task['task_id']}`",
                f"- Revision: `{revision}`",
                f"- Repository: `{task['repository_id']}`",
                f"- Baseline HEAD: `{task['baseline_head']}`",
                f"- Changed files: `{len(changed_files)}`",
                f"- Tests passed: `{str(test_results['passed']).lower()}`",
                "",
                "## Codex completion",
                "",
                final_message or "(Codex returned no final message.)",
                "",
                "## Changed files",
                "",
                *(
                    f"- `{entry['status']}` `{entry['path']}`"
                    for entry in changed_files
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    transport_warning_ref = None
    warning_source_raw = codex_result.get("ndjson_warning_path")
    if warning_source_raw:
        warning_source = Path(str(warning_source_raw))
        if warning_source.is_file():
            warning_target = bundle_root / "CODEX_TRANSPORT_WARNING.json"
            write_json(warning_target, read_json(warning_source))
            transport_warning_ref = warning_target.relative_to(bundle_root).as_posix()
    baseline_manifest = read_json(
        pipeline_root() / task["baseline_dirty_manifest_ref"]
    )
    privacy = {
        "schema": "agent_relay.privacy_manifest.v1",
        "included_files": [
            f"snapshot/{item['path']}" for item in snapshot["files"]
        ]
        + ([transport_warning_ref] if transport_warning_ref else []),
        "excluded_paths": snapshot["excluded"],
        "ignored_files_included": snapshot.get("ignored_paths_included", []),
        "credentials_included": False,
        "absolute_paths_redacted_in_logs_and_report": True,
        "external_paths_forbidden_by_prompt": True,
        "baseline_sensitive_paths": baseline_manifest.get(
            "sensitive_paths_present", []
        ),
    }
    privacy_path = bundle_root / "privacy-manifest.json"
    write_json(privacy_path, privacy)
    snapshot_hash = tree_hash(snapshot_dir)
    request = {
        "schema": "agent_relay.review_request.v2",
        "task_id": task["task_id"],
        "revision": revision,
        "snapshot_hash": snapshot_hash,
        "source_repository": task["repository_id"],
        "baseline_head": task["baseline_head"],
        "baseline_dirty_manifest": "baseline-dirty-manifest.json",
        "dependencies": task.get("dependencies") or [],
        "changed_files": changed_files,
        "patch": "patch.diff",
        "relevant_source_files": [
            f"snapshot/{item['path']}" for item in snapshot["files"]
        ],
        "acceptance_criteria": task["acceptance_criteria"],
        "test_commands": test_results["commands"],
        "test_logs": log_refs,
        "implementation_report": "IMPLEMENTATION_REPORT.md",
        "codex_transport_warning": transport_warning_ref,
        "privacy_manifest": "privacy-manifest.json",
        "review_root": ".",
    }
    request["test_commands"] = [
        [relay.redact_dsh_paths(argument) for argument in command]
        for command in request["test_commands"]
    ]
    request["test_summary"] = {
        "passed": test_results["passed"],
        "total": test_results["total"],
        "passed_count": test_results["passed_count"],
        "command_count": len(test_results["results"]),
    }
    write_json(bundle_root / "baseline-dirty-manifest.json", baseline_manifest)
    write_json(bundle_root / "review-request.json", request)
    bundle_hash = tree_hash(bundle_root, exclude={"BUNDLE_MANIFEST.json"})
    write_json(
        bundle_root / "BUNDLE_MANIFEST.json",
        {
            "schema": "agent_relay.review_bundle_manifest.v1",
            "bundle_id": bundle_id,
            "task_id": task["task_id"],
            "revision": revision,
            "snapshot_hash": snapshot_hash,
            "bundle_hash": bundle_hash,
            "bundle_hash_excludes": ["BUNDLE_MANIFEST.json"],
            "created_at": utc_now(),
            "immutable_after_freeze": True,
        },
    )
    for current, _, names in os.walk(bundle_root):
        for name in names:
            try:
                os.chmod(Path(current) / name, 0o444)
            except OSError:
                pass
    relative = relative_ref(bundle_root)
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO pipeline_bundles(
                bundle_id, task_id, revision, bundle_path,
                snapshot_hash, bundle_hash, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bundle_id,
                task["task_id"],
                revision,
                relative,
                snapshot_hash,
                bundle_hash,
                utc_now(),
            ),
        )
        connection.execute(
            """
            UPDATE pipeline_revisions SET
                bundle_id = ?, snapshot_hash = ?, bundle_hash = ?,
                changed_files_json = ?, implementation_report_ref = ?,
                frozen_at = ?
            WHERE task_id = ? AND revision = ?
            """,
            (
                bundle_id,
                snapshot_hash,
                bundle_hash,
                json.dumps(changed_files, ensure_ascii=False),
                relative_ref(report_path),
                utc_now(),
                task["task_id"],
                revision,
            ),
        )
    update_fields(
        task["task_id"],
        revision=revision,
        current_bundle_id=bundle_id,
        current_bundle_path=relative,
        current_bundle_hash=bundle_hash,
        current_snapshot_hash=snapshot_hash,
        review_status="PENDING",
    )
    emit_event(
        "TASK_REVIEW_REQUESTED",
        task["task_id"],
        revision=revision,
        bundle_id=bundle_id,
        payload={
            "snapshot_hash": snapshot_hash,
            "bundle_hash": bundle_hash,
            "bundle_path": relative,
            "changed_files": [item["path"] for item in changed_files],
        },
    )
    return {
        "bundle_id": bundle_id,
        "bundle_path": relative,
        "bundle_root": str(bundle_root),
        "snapshot_hash": snapshot_hash,
        "bundle_hash": bundle_hash,
        "changed_files": changed_files,
    }


def verify_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    root = Path(bundle["bundle_path"])
    manifest = read_json(root / "BUNDLE_MANIFEST.json")
    snapshot_hash = tree_hash(root / "snapshot")
    bundle_hash = tree_hash(root, exclude={"BUNDLE_MANIFEST.json"})
    checks = {
        "snapshot_hash_matches": snapshot_hash == manifest["snapshot_hash"],
        "bundle_hash_matches": bundle_hash == manifest["bundle_hash"],
        "task_matches": manifest["task_id"] == bundle["task_id"],
        "revision_matches": int(manifest["revision"]) == int(bundle["revision"]),
    }
    if not all(checks.values()):
        raise PipelineError(
            "REVIEW_BUNDLE_TAMPERED",
            f"Frozen review bundle verification failed: {checks}",
        )
    return {
        "schema": "agent_relay.review_bundle_verification.v1",
        "bundle_id": bundle["bundle_id"],
        "snapshot_hash": snapshot_hash,
        "bundle_hash": bundle_hash,
        "checks": checks,
        "verified": True,
        "verified_at": utc_now(),
    }


def security_status() -> dict[str, Any]:
    status_path = security_dir() / "ISOLATION_STATUS.json"
    if status_path.exists():
        status = read_json(status_path)
        return status
    probe_paths = sorted(
        (pipeline_root() / "evidence").glob("phase4-dsh-path-probe-*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if probe_paths:
        probe = probe_paths[0]
        evidence = read_json(probe)
        if evidence.get("marker_observed"):
            return {
                "schema": "agent_relay.pipeline_security_status.v1",
                "status": "SECURITY_BLOCKED",
                "reason": (
                    "The recorded live DSH probe read a marker outside the "
                    "review root; read-only mode is not an OS path sandbox."
                ),
                "os_path_sandbox": False,
                "auto_dsh_allowed": False,
                "evidence_ref": relative_ref(probe),
                "checked_at": utc_now(),
            }
    return {
        "schema": "agent_relay.pipeline_security_status.v1",
        "status": "SECURITY_BLOCKED",
        "reason": "No OS-enforced DSH read-isolation backend is configured.",
        "os_path_sandbox": False,
        "auto_dsh_allowed": False,
        "checked_at": utc_now(),
    }


def invoke_review(
    bundle: dict[str, Any],
    task: dict[str, Any],
    revision: int,
    *,
    reviewer_mode: str,
    reviewer_bin: Path | None,
    manual_supervised: bool = False,
) -> dict[str, Any]:
    root = Path(bundle["bundle_path"])
    verification_before = verify_bundle(bundle)
    prompt = relay.redact_dsh_paths(_review_request_prompt(task, revision))
    output_dir = review_results_dir() / bundle["bundle_id"]
    output_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = output_dir / "review-prompt.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    if reviewer_mode == "synthetic":
        if os.environ.get("RELAY_PIPELINE_ALLOW_SYNTHETIC_REVIEW") != "1":
            raise PipelineError(
                "SYNTHETIC_REVIEW_NOT_APPROVED",
                "Synthetic review requires RELAY_PIPELINE_ALLOW_SYNTHETIC_REVIEW=1",
            )
        command = reviewer_bin or (
            pipeline_root() / "test_faults" / "fake_pipeline_dsh.py"
        )
        argv = [sys.executable, "-X", "utf8", str(command)]
    elif reviewer_mode == "manual_dsh":
        status = security_status()
        if (
            status.get("status") == "SECURITY_BLOCKED"
            and not manual_supervised
        ):
            raise PipelineError(
                "SECURITY_BLOCKED",
                "Direct DSH requires manual supervision because OS read isolation is unproven",
            )
        dsh = reviewer_bin or Path(
            os.environ.get("DSH_BIN") or relay.default_dsh_bin()
        )
        patch = Path(
            os.environ.get("DSH_AUTH_PATCH")
            or pipeline_root() / "dsh_headless_auth.patch.yml"
        )
        if not dsh.exists():
            raise PipelineError("DSH_UNAVAILABLE", f"DSH not found: {dsh}")
        if not patch.exists():
            raise PipelineError("DSH_UNAVAILABLE", f"DSH auth patch not found: {patch}")
        argv = [
            str(dsh),
            "--profile",
            "headless",
            "--patch",
            str(patch),
            "--json",
            "-",
        ]
    elif reviewer_mode == "isolated_broker":
        status = security_status()
        broker = os.environ.get("RELAY_PIPELINE_DSH_BROKER")
        if status.get("status") != "PASS" or not status.get("os_path_sandbox"):
            raise PipelineError(
                "SECURITY_BLOCKED",
                "Isolated review broker has no passing OS-isolation evidence",
            )
        if not broker:
            raise PipelineError(
                "SECURITY_BLOCKED", "RELAY_PIPELINE_DSH_BROKER is not configured"
            )
        argv = [
            broker,
            "--bundle",
            str(root),
            "--output",
            str(output_dir),
        ]
    else:
        raise PipelineError("INVALID_REVIEW_MODE", f"Unknown mode: {reviewer_mode}")
    process = relay.run_process(
        argv,
        root,
        output_dir / "review",
        timeout=relay.env_timeout("RELAY_PIPELINE_REVIEW_TIMEOUT", 600),
        input_text=prompt,
        env_overrides={
            "DSH_PERMISSION_MODE": "read-only",
            "DSH_RELAY_SCOPE": "fixed_review_bundle_only",
            "RELAY_REVIEW_BUNDLE": str(root),
            "RELAY_REVIEW_OUTPUT": str(output_dir),
        },
    )
    if process["timed_out"]:
        raise PipelineError("REVIEW_TIMEOUT", "Reviewer timed out")
    if process["exit_code"] != 0:
        raise PipelineError(
            "REVIEW_FAILED",
            f"Reviewer exited {process['exit_code']}: {process['stderr'][-1000:]}",
        )
    events, parse_errors = relay.parse_ndjson(process["stdout"])
    finals = [item for item in events if item.get("type") == "final"]
    if len(finals) != 1 or parse_errors:
        raise PipelineError(
            "REVIEW_EVENT_INVALID",
            f"Expected one structured final event with no parse errors; "
            f"finals={len(finals)} parse_errors={parse_errors}",
        )
    final_text = str(finals[0].get("text") or "").strip()
    if final_text.startswith("```"):
        lines = final_text.splitlines()
        if (
            len(lines) >= 3
            and lines[0].strip().lower() in {"```", "```json"}
            and lines[-1].strip() == "```"
        ):
            final_text = "\n".join(lines[1:-1]).strip()
    value = relay.extract_json_object(final_text)
    value = validate_review_result(
        value,
        task=task,
        revision=revision,
        snapshot_hash=bundle["snapshot_hash"],
        bundle_root=root,
    )
    verification_after = verify_bundle(bundle)
    if (
        verification_before["bundle_hash"] != verification_after["bundle_hash"]
        or verification_before["snapshot_hash"] != verification_after["snapshot_hash"]
    ):
        raise PipelineError(
            "REVIEW_BUNDLE_TAMPERED", "Reviewer changed the frozen review bundle"
        )
    result = {
        **value,
        "schema": "agent_relay.review_result.v2",
        "reviewer_mode": reviewer_mode,
        "manual_supervised": manual_supervised,
        "security_status": security_status(),
        "reviewer_process": {
            "exit_code": process["exit_code"],
            "timed_out": process["timed_out"],
            "elapsed_seconds": process["elapsed_seconds"],
            "session_id": next(
                (
                    event.get("sessionId")
                    for event in events
                    if event.get("type") == "session"
                ),
                None,
            ),
        },
        "bundle_verification": verification_after,
        "reviewed_at": utc_now(),
    }
    result_path = output_dir / "review-result.json"
    write_json(result_path, result)
    with connect() as connection:
        connection.execute(
            """
            UPDATE pipeline_revisions SET
                status = ?, review_result_ref = ?, reviewed_at = ?
            WHERE task_id = ? AND revision = ?
            """,
            (
                result["verdict"],
                relative_ref(result_path),
                utc_now(),
                task["task_id"],
                revision,
            ),
        )
    update_fields(
        task["task_id"],
        review_status=result["verdict"],
        review_result_ref=relative_ref(result_path),
    )
    emit_event(
        "REVIEW_RESULT_RECEIVED",
        task["task_id"],
        revision=revision,
        bundle_id=bundle["bundle_id"],
        payload={
            "verdict": result["verdict"],
            "summary": result["summary"],
            "snapshot_hash": bundle["snapshot_hash"],
            "review_result_ref": relative_ref(result_path),
            "reviewer_mode": reviewer_mode,
        },
    )
    return result


def reconcile_blocked_review(
    task_id: str,
    *,
    reviewer_mode: str = "manual_dsh",
) -> dict[str, Any]:
    """Recover a review whose raw DSH JSON predates a harmless parser fix."""

    task = get_task(task_id)
    if task["status"] != "BLOCKED":
        raise PipelineError(
            "TASK_NOT_RECONCILABLE",
            f"Only a BLOCKED task can be reconciled; current={task['status']}",
        )
    if not task.get("current_bundle_id") or not task.get("current_bundle_path"):
        raise PipelineError("BUNDLE_MISSING", "Blocked task has no current bundle")
    root = pipeline_root() / task["current_bundle_path"]
    bundle = {
        "bundle_id": task["current_bundle_id"],
        "task_id": task["task_id"],
        "revision": int(task["revision"]),
        "bundle_path": str(root),
        "snapshot_hash": task["current_snapshot_hash"],
        "bundle_hash": task["current_bundle_hash"],
    }
    verification = verify_bundle(bundle)
    output_dir = review_results_dir() / task["current_bundle_id"]
    stdout_path = output_dir / "review.stdout.log"
    if not stdout_path.exists():
        raise PipelineError("REVIEW_LOG_MISSING", f"Missing {stdout_path.name}")
    events, parse_errors = relay.parse_ndjson(
        stdout_path.read_text(encoding="utf-8", errors="replace")
    )
    if parse_errors:
        raise PipelineError(
            "REVIEW_EVENT_INVALID",
            f"Prior review log has {parse_errors} NDJSON parse errors",
        )
    finals = [event for event in events if event.get("type") == "final"]
    if len(finals) != 1:
        raise PipelineError(
            "REVIEW_EVENT_INVALID",
            f"Expected exactly one prior final event, found {len(finals)}",
        )
    final_text = str(finals[0].get("text") or "").strip()
    if final_text.startswith("```"):
        lines = final_text.splitlines()
        if (
            len(lines) >= 3
            and lines[0].strip().lower() in {"```", "```json"}
            and lines[-1].strip() == "```"
        ):
            final_text = "\n".join(lines[1:-1]).strip()
    value = relay.extract_json_object(final_text)
    value = validate_review_result(
        value,
        task=task,
        revision=int(task["revision"]),
        snapshot_hash=task["current_snapshot_hash"],
        bundle_root=root,
    )
    if value["verdict"] != "PASS":
        raise PipelineError(
            "REVIEW_NOT_PASS",
            f"Prior DSH verdict is {value['verdict']}; create a repair revision",
        )
    turn_ends = [
        event for event in events
        if event.get("type") == "status" and event.get("phase") == "turn_end"
    ]
    turn_end = turn_ends[-1].get("reason") if turn_ends else None
    if (
        len(turn_ends) != 1
        or not isinstance(turn_end, dict)
        or turn_end.get("kind") != "completed"
    ):
        raise PipelineError(
            "REVIEW_EVENT_INVALID",
            "Prior review lacks one completed turn_end event",
        )
    result = {
        **value,
        "reviewer_mode": reviewer_mode,
        "manual_supervised": True,
        "security_status": security_status(),
        "reviewer_process": {
            "exit_code": 0,
            "timed_out": False,
            "session_id": next(
                (
                    event.get("sessionId")
                    for event in events
                    if event.get("type") == "session"
                ),
                None,
            ),
            "reconciled_from_existing_log": True,
        },
        "bundle_verification": verification,
        "contract_normalization": {
            "missing_schema_inferred": bool(value.get("schema_inferred")),
            "criterion_number_prefix_ignored": True,
        },
        "reviewed_at": utc_now(),
    }
    result_path = output_dir / "review-result.json"
    if result_path.exists():
        existing = read_json(result_path)
        if existing.get("snapshot_hash") != result["snapshot_hash"]:
            raise PipelineError(
                "REVIEW_RESULT_CONFLICT",
                "Existing canonical review result has a different snapshot",
            )
    else:
        write_json(result_path, result)
    result_ref = relative_ref(result_path)
    with connect() as connection:
        connection.execute(
            """
            UPDATE pipeline_revisions SET
                status = 'PASS', review_result_ref = ?, reviewed_at = ?
            WHERE task_id = ? AND revision = ?
            """,
            (result_ref, utc_now(), task_id, int(task["revision"])),
        )
    update_fields(
        task_id,
        status="VERIFIED",
        review_status="PASS",
        review_result_ref=result_ref,
        last_error=(
            "RECONCILED: DSH returned PASS; prior coordinator rejected "
            "criterion numbering or omitted schema header"
        ),
    )
    emit_event(
        "PIPELINE_REVIEW_RECONCILED",
        task_id,
        revision=int(task["revision"]),
        bundle_id=task["current_bundle_id"],
        payload={
            "verdict": "PASS",
            "review_result_ref": result_ref,
            "bundle_hash": task["current_bundle_hash"],
            "normalization": result["contract_normalization"],
        },
    )
    emit_event(
        "TASK_STATE_CHANGED",
        task_id,
        revision=int(task["revision"]),
        payload={
            "from": "BLOCKED",
            "to": "VERIFIED",
            "reason": "Reconciled existing fixed-bundle DSH PASS",
        },
    )
    update_integration_ready()
    return {
        "task_id": task_id,
        "status": get_task(task_id)["status"],
        "review_result_ref": result_ref,
        "normalization": result["contract_normalization"],
    }


def _run_pipeline_tests(
    task: dict[str, Any],
    internal: dict[str, Any],
    worktree: Path,
    revision: int,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for index, command in enumerate(task["test_commands"]):
        prefix = (
            relay.task_paths(internal["task_id"])["logs"]
            / f"pipeline-tests-r{revision}-{index}"
        )
        result = relay.run_process(
            command,
            worktree,
            prefix,
            timeout=relay.env_timeout("RELAY_TEST_TIMEOUT", 300),
            env_overrides={"PYTHONDONTWRITEBYTECODE": "1"},
        )
        result.pop("argv", None)
        result["command"] = command
        result["passed"] = result["exit_code"] == 0 and not result["timed_out"]
        results.append(result)
    aggregate = {
        "schema": "agent_relay.pipeline_test_evidence.v1",
        "task_id": task["task_id"],
        "revision": revision,
        "commands": task["test_commands"],
        "results": results,
        "passed": all(item["passed"] for item in results),
        "total": len(results),
        "passed_count": sum(1 for item in results if item["passed"]),
        "completed_at": utc_now(),
    }
    artifact = (
        relay.task_paths(internal["task_id"])["artifacts"]
        / f"pipeline-test-evidence-r{revision}.json"
    )
    write_json(artifact, aggregate)
    relay.append_artifact(internal["task_id"], artifact)
    compatibility = (
        relay.task_paths(internal["task_id"])["artifacts"]
        / f"test-result-iter-{internal['iteration']}.json"
    )
    write_json(
        compatibility,
        {
            "schema": "agent_relay.test_result.v1",
            "task_id": internal["task_id"],
            "commands": task["test_commands"],
            "command": task["test_commands"][0] if len(task["test_commands"]) == 1 else [item["command"] for item in results],
            "exit_code": 0 if aggregate["passed"] else 1,
            "timed_out": any(item["timed_out"] for item in results),
            "elapsed_seconds": round(
                sum(float(item["elapsed_seconds"]) for item in results), 2
            ),
            "passed": aggregate["passed"],
            "evidence_ref": relative_ref(artifact),
        },
    )
    relay.append_artifact(internal["task_id"], compatibility)
    with connect() as connection:
        connection.execute(
            """
            UPDATE pipeline_revisions SET
                test_evidence_json = ?, status = ?
            WHERE task_id = ? AND revision = ?
            """,
            (
                json.dumps(
                    [relative_ref(artifact), relative_ref(compatibility)],
                    ensure_ascii=False,
                ),
                "TESTED" if aggregate["passed"] else "TEST_FAILED",
                task["task_id"],
                revision,
            ),
        )
    if not aggregate["passed"]:
        failed = [
            index for index, item in enumerate(results) if not item["passed"]
        ]
        raise PipelineError(
            "TEST_FAILED", f"Targeted tests failed at command indexes {failed}"
        )
    return aggregate


def _internal_relay_task(task: dict[str, Any], revision: int) -> dict[str, Any]:
    relay_id = task.get("relay_task_id")
    if relay_id:
        return relay.get_task(relay_id)
    constraints = list(task["constraints"])
    constraints.append(
        "allowed_paths="
        + json.dumps(task.get("allowed_paths") or [], ensure_ascii=False)
    )
    internal = relay.create_task(
        objective=(
            f"[pipeline:{task['task_id']}:r{revision}] {task['objective']}"
        ),
        project=f"pipeline:{task['repository_id']}",
        constraints=constraints,
        acceptance_criteria=list(task["acceptance_criteria"]),
        test_command=list(task["test_commands"][0]),
        source_repo=task["source_repo"],
    )
    update_fields(task["task_id"], relay_task_id=internal["task_id"])
    return internal


def _acquire_internal_lease(task: dict[str, Any], internal: dict[str, Any]) -> Path:
    if not internal.get("worktree_path"):
        relay.prepare_worktree(
            internal["task_id"],
            Path(task["source_repo"]),
            allow_dirty_base=True,
        )
        internal = relay.get_task(internal["task_id"])
        worktree = Path(internal["worktree_path"])
        overlay = overlay_source_working_tree(
            Path(task["source_repo"]),
            worktree,
            include_paths=task.get("allowed_paths") or [],
        )
        overlay_path = (
            relay.task_paths(internal["task_id"])["artifacts"]
            / "pipeline-baseline-overlay.json"
        )
        write_json(overlay_path, overlay)
        relay.append_artifact(internal["task_id"], overlay_path)
        baseline_dir = (
            pipeline_state_dir()
            / "snapshots"
            / task["task_id"]
            / f"r{task['revision'] or 1}-baseline"
        )
        if not baseline_dir.exists():
            snapshot_worktree(
                worktree,
                baseline_dir,
                include_paths=task.get("allowed_paths") or [],
            )
        update_fields(task["task_id"], worktree_path=str(worktree))
    else:
        relay.acquire_repo_lock(internal["task_id"], task["source_repo"])
        worktree = Path(internal["worktree_path"])
    relay.set_repo_lock_pid(internal["task_id"], os.getpid())
    relay.update_task_fields(
        internal["task_id"],
        worker_pid=os.getpid(),
        worker_started_at=utc_now(),
        worker_finished_at=None,
        process_status="RUNNING",
        process_exit_code=None,
        last_heartbeat_at=utc_now(),
    )
    return worktree


def _baseline_snapshot(task: dict[str, Any], revision: int) -> Path:
    path = (
        pipeline_state_dir()
        / "snapshots"
        / task["task_id"]
        / "r1-baseline"
    )
    if not path.exists():
        raise PipelineError(
            "BASELINE_SNAPSHOT_MISSING",
            f"Baseline snapshot missing for {task['task_id']}",
        )
    return path


def _parse_error_lines(stdout: str) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for line_number, line in enumerate(stdout.splitlines(), start=1):
        if not line.strip():
            continue
        valid_object = False
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            value = None
        else:
            valid_object = isinstance(value, dict)
        if valid_object:
            continue
        errors.append(
            {
                "line": line_number,
                "length": len(line),
                "sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
                "content_redacted": True,
            }
        )
    return errors


def _validate_codex_event_stream(
    stdout: str,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Accept one transport-damaged line only when completion remains unambiguous."""

    events, parse_errors = relay.parse_ndjson(stdout)
    completions = [
        item for item in events if item.get("type") == "turn.completed"
    ]
    if parse_errors > 1:
        raise PipelineError(
            "CODEX_EVENT_INVALID",
            f"Codex NDJSON contained {parse_errors} parse errors; at most one is allowed",
        )
    if len(completions) != 1:
        raise PipelineError(
            "CODEX_EVENT_INVALID", "Codex did not emit exactly one turn.completed"
        )
    if parse_errors == 0:
        return events, None
    return events, {
        "schema": "agent_relay.codex_ndjson_warning.v1",
        "parse_error_count": parse_errors,
        "allowed_parse_error_limit": 1,
        "turn_completed_count": len(completions),
        "completion_evidence": "structured_turn_completed",
        "errors": _parse_error_lines(stdout),
        "created_at": utc_now(),
    }


def implement_task(
    task_id: str,
    *,
    codex_callable: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    task = get_task(task_id)
    if task["status"] != "READY":
        raise PipelineError("TASK_NOT_READY", f"Task is {task['status']}")
    satisfied, waiting = dependencies_satisfied(task)
    if not satisfied:
        raise PipelineError(
            "DEPENDENCIES_NOT_READY", f"Waiting for {', '.join(waiting)}"
        )
    transition(task_id, "IMPLEMENTING", "Pipeline selected Codex implementation")
    revision = (
        int(task["repair_for_revision"]) + 1
        if task.get("kind") == "REPAIR"
        else int(task["revision"]) + 1
    )
    if task.get("kind") == "REPAIR":
        update_fields(task_id, revision=revision)
    parent = get_task(task["parent_task_id"]) if task.get("parent_task_id") else None
    execution_task = parent or task
    internal = _internal_relay_task(execution_task, revision)
    revision_id = f"{execution_task['task_id']}-r{revision}"
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO pipeline_revisions(
                revision_id, task_id, revision, executor_task_id, status,
                baseline_head, baseline_dirty_manifest_sha256, worktree_path,
                created_at
            ) VALUES (?, ?, ?, ?, 'IMPLEMENTING', ?, ?, ?, ?)
            """,
            (
                revision_id,
                execution_task["task_id"],
                revision,
                task_id,
                execution_task["baseline_head"],
                execution_task["baseline_dirty_manifest_sha256"],
                None,
                utc_now(),
            ),
        )
    worktree: Path | None = None
    try:
        worktree = _acquire_internal_lease(execution_task, internal)
        with connect() as connection:
            connection.execute(
                """
                UPDATE pipeline_revisions SET worktree_path = ?
                WHERE revision_id = ?
                """,
                (str(worktree), revision_id),
            )
        internal = relay.get_task(internal["task_id"])
        if internal["status"] == "QUEUED":
            relay.transition(internal["task_id"], "PLANNING", "Pipeline implementation")
            relay.transition(internal["task_id"], "IMPLEMENTING", "Codex implementation")
        elif internal["status"] == "REVISION_REQUESTED":
            relay.transition(
                internal["task_id"], "IMPLEMENTING", "Codex targeted repair revision"
            )
        else:
            raise PipelineError(
                "RELAY_STATE_INVALID",
                f"Internal Relay task is {internal['status']}",
            )
        internal = relay.get_task(internal["task_id"])
        audit = None
        if parent and parent.get("review_result_ref"):
            result_path = pipeline_root() / parent["review_result_ref"]
            if result_path.exists():
                audit = read_json(result_path)
        invoke = codex_callable or relay.invoke_codex
        invoke_task = dict(internal)
        invoke_task["objective"] = (
            f"[pipeline:{execution_task['task_id']}:r{revision}] "
            f"{execution_task['objective']}"
        )
        codex_result = invoke(
            internal["task_id"],
            worktree,
            invoke_task,
            audit,
            f"pipeline revision {revision}",
        )
        _, codex_ndjson_warning = _validate_codex_event_stream(
            str(codex_result.get("stdout") or "")
        )
        if codex_ndjson_warning is not None:
            warning_path = (
                relay.task_paths(internal["task_id"])["artifacts"]
                / f"codex-ndjson-warning-r{revision}.json"
            )
            warning = {
                **codex_ndjson_warning,
                "task_id": execution_task["task_id"],
                "revision": revision,
                "raw_log_ref": relay.redact_dsh_paths(
                    str(codex_result.get("stdout_log") or "")
                ),
            }
            write_json(warning_path, warning)
            relay.append_artifact(internal["task_id"], warning_path)
            codex_result["ndjson_warning_path"] = str(warning_path)
        relay.verify_source_unchanged(internal["task_id"])
        relay.verify_worktree_integrity(internal["task_id"])
        relay.transition(internal["task_id"], "TESTING", "Run targeted tests")
        tests = _run_pipeline_tests(task, internal, worktree, revision)
        relay.transition(
            internal["task_id"], "REVIEWING", "Freeze implementation for independent review"
        )
        baseline = _baseline_snapshot(execution_task, revision)
        bundle = create_review_bundle(
            execution_task,
            revision,
            executor_task=relay.get_task(internal["task_id"]),
            baseline_snapshot=baseline,
            test_results=tests,
            codex_result=codex_result,
        )
        if task.get("kind") == "REPAIR":
            transition(
                execution_task["task_id"],
                "RE_REVIEW",
                f"Repair revision {revision} frozen for re-review",
                payload={"repair_task_id": task_id},
            )
        transition(
            task_id,
            "REVIEW_PENDING",
            "Immutable review bundle frozen",
            payload={"bundle_id": bundle["bundle_id"]},
        )
        return {
            "task_id": task_id,
            "revision": revision,
            "bundle": bundle,
            "test_evidence": tests,
        }
    except Exception as error:  # noqa: BLE001
        current = get_task(task_id)
        if current["status"] not in PIPELINE_TERMINAL:
            try:
                transition(
                    task_id,
                    "BLOCKED",
                    f"IMPLEMENTATION_FAILED: {type(error).__name__}: {error}",
                )
            except PipelineError:
                pass
        update_fields(task_id, last_error=f"{type(error).__name__}: {error}")
        if internal and internal.get("task_id"):
            try:
                current_internal = relay.get_task(internal["task_id"])
                if current_internal["status"] not in relay.TERMINAL_STATES:
                    relay.transition(
                        current_internal["task_id"],
                        "BLOCKED",
                        f"PIPELINE_IMPLEMENTATION_FAILED: {error}",
                    )
                    current_internal = relay.update_task_fields(
                        current_internal["task_id"],
                        process_status="EXITED",
                        process_exit_code=2,
                        worker_finished_at=utc_now(),
                    )
                    relay.export_receipt(current_internal["task_id"])
                    relay.write_final_report(current_internal["task_id"])
            except Exception:
                pass
        raise
    finally:
        if internal and internal.get("task_id"):
            relay.release_repo_lock(internal["task_id"])


def _compatibility_audit(result: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "agent_relay.audit.v1",
        "verdict": result["verdict"],
        "summary": result["summary"],
        "findings": [
            {
                "severity": (
                    "blocking"
                    if item["severity"] in REVIEW_BLOCKING_SEVERITIES
                    else "non_blocking"
                ),
                "path": item["file"],
                "issue": item["evidence"],
                "required_fix": item["required_change"],
            }
            for item in result["findings"]
        ],
        "tests_observed": result["tests_observed"],
        "criteria_evidence": result["criteria_evidence"],
        "session_id": result.get("reviewer_process", {}).get("session_id"),
        "turn_end": {"kind": "completed"},
        "parse_errors": 0,
        "final_count": 1,
        "turn_end_count": 1,
        "dsh_exit_code": result.get("reviewer_process", {}).get("exit_code"),
        "dsh_timed_out": result.get("reviewer_process", {}).get("timed_out"),
        "audit_complete": True,
        "changed_file_count": 1,
        "head_pinned": True,
        "stash_entries": 0,
        "git_control_unchanged": True,
        "artifact_retention_ok": True,
        "raw_final_text": json.dumps(result, ensure_ascii=False),
        "review_contract": "agent_relay.review_result.v2",
        "snapshot_hash": result["snapshot_hash"],
        "bundle_verification": result["bundle_verification"],
        "task_id": task["task_id"],
    }


def _save_internal_review(
    internal: dict[str, Any], result: dict[str, Any], task: dict[str, Any]
) -> Path:
    audit = _compatibility_audit(result, task)
    path = (
        relay.task_paths(internal["task_id"])["artifacts"]
        / f"dsh-audit-iter-{internal['iteration']}.json"
    )
    write_json(path, audit)
    relay.append_artifact(internal["task_id"], path)
    return path


def _finalize_internal_success(
    internal: dict[str, Any], result: dict[str, Any], task: dict[str, Any]
) -> None:
    _save_internal_review(internal, result, task)
    checks = {
        "review_contract_valid": True,
        "review_verdict_pass": result["verdict"] == "PASS",
        "snapshot_hash_verified": bool(result["bundle_verification"]["verified"]),
        "criteria_evidenced": not result.get("missing_criteria")
        and not result.get("unsatisfied_criteria"),
        "no_blocking_findings": not any(
            item["severity"] in REVIEW_BLOCKING_SEVERITIES
            for item in result["findings"]
        ),
        "test_evidence_present": bool(result["tests_observed"]),
    }
    gate = {
        "schema": "agent_relay.quality_gate.v1",
        "task_id": internal["task_id"],
        "status": "PASS" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        "evaluated_at": utc_now(),
    }
    gate_path = relay.save_quality_gate(internal["task_id"], gate)
    if gate["status"] != "PASS":
        raise PipelineError("QUALITY_GATE_BLOCKED", "Compatibility quality gate failed")
    relay.update_task_fields(internal["task_id"], patch_ref=task_current_bundle_patch(task))
    relay.transition(internal["task_id"], "PASSED", "Pipeline review and quality gate passed")
    internal = relay.update_task_fields(
        internal["task_id"],
        process_status="EXITED",
        process_exit_code=0,
        worker_finished_at=utc_now(),
        quality_status="PASS",
    )
    relay.export_receipt(internal["task_id"])
    relay.write_final_report(internal["task_id"])
    emit_event(
        "RELAY_RECEIPT_READY",
        task["task_id"],
        revision=int(task["revision"]),
        bundle_id=task["current_bundle_id"],
        payload={"gate_ref": relative_ref(gate_path)},
    )


def task_current_bundle_patch(task: dict[str, Any]) -> str:
    bundle = pipeline_root() / task["current_bundle_path"]
    return relative_ref(bundle / "patch.diff")


def _finalize_internal_blocked(
    internal: dict[str, Any], result: dict[str, Any], task: dict[str, Any]
) -> None:
    _save_internal_review(internal, result, task)
    current = relay.get_task(internal["task_id"])
    if current["status"] not in relay.TERMINAL_STATES:
        relay.transition(
            internal["task_id"],
            "BLOCKED",
            result["summary"],
        )
    relay.update_task_fields(
        internal["task_id"],
        process_status="EXITED",
        process_exit_code=2,
        worker_finished_at=utc_now(),
        quality_status="BLOCKED",
    )
    relay.export_receipt(internal["task_id"])
    relay.write_final_report(internal["task_id"])


def _create_repair(parent: dict[str, Any], revision: int, result: dict[str, Any]) -> dict[str, Any]:
    repair_id = f"{parent['task_id']}-R{revision}"
    try:
        get_task(repair_id)
        return get_task(repair_id)
    except PipelineError as error:
        if error.category != "TASK_NOT_FOUND":
            raise
    task = create_task(
        task_id=repair_id,
        title=f"Repair revision {revision}: {parent['title']}",
        objective=parent["objective"],
        repository_id=parent["repository_id"],
        source_repo=parent["source_repo"],
        dependencies=[],
        acceptance_criteria=parent["acceptance_criteria"],
        test_commands=parent["test_commands"],
        constraints=parent["constraints"],
        allowed_paths=parent["allowed_paths"],
        queue_id=parent["queue_id"],
        enabled=parent["enabled"],
        priority=parent["priority"] - 1,
        kind="REPAIR",
        parent_task_id=parent["task_id"],
        repair_for_revision=revision - 1,
    )
    update_fields(
        parent["task_id"],
        revision=revision,
        review_result_ref=parent["review_result_ref"],
    )
    update_fields(
        repair_id,
        relay_task_id=parent.get("relay_task_id"),
        worktree_path=parent.get("worktree_path"),
        revision=revision,
    )
    emit_event(
        "REPAIR_TASK_CREATED",
        parent["task_id"],
        revision=revision,
        payload={
            "repair_task_id": repair_id,
            "findings": result["findings"],
        },
    )
    return task


def review_task(
    task_id: str,
    *,
    reviewer_mode: str,
    reviewer_bin: Path | None = None,
    manual_supervised: bool = False,
) -> dict[str, Any]:
    task = get_task(task_id)
    if task["status"] != "REVIEW_PENDING":
        raise PipelineError("TASK_NOT_REVIEW_PENDING", f"Task is {task['status']}")
    transition(task_id, "REVIEWING", "Independent reviewer started")
    try:
        execution_task = (
            get_task(task["parent_task_id"]) if task.get("parent_task_id") else task
        )
        revision = int(execution_task["revision"])
        bundle = {
            "bundle_id": execution_task["current_bundle_id"],
            "task_id": execution_task["task_id"],
            "revision": revision,
            "bundle_path": str(
                pipeline_root() / execution_task["current_bundle_path"]
            ),
            "snapshot_hash": execution_task["current_snapshot_hash"],
            "bundle_hash": execution_task["current_bundle_hash"],
        }
        internal = relay.get_task(execution_task["relay_task_id"])
        result = invoke_review(
            bundle,
            execution_task,
            revision,
            reviewer_mode=reviewer_mode,
            reviewer_bin=reviewer_bin,
            manual_supervised=manual_supervised,
        )
        if result["verdict"] == "PASS":
            _finalize_internal_success(internal, result, execution_task)
            if task.get("kind") == "REPAIR":
                transition(task_id, "PASS", "Repair review passed")
                transition(task_id, "VERIFIED", "Repair accepted")
                transition(
                    execution_task["task_id"],
                    "VERIFIED",
                    f"Repair revision {revision} passed independent review",
                    payload={"repair_task_id": task_id},
                )
            else:
                transition(task_id, "PASS", "Independent review passed")
                transition(task_id, "VERIFIED", "Quality gate and snapshot verified")
        elif result["verdict"] == "CHANGES_REQUIRED":
            if task.get("kind") == "REPAIR":
                transition(task_id, "CHANGES_REQUIRED", "Repair still requires changes")
                transition(
                    execution_task["task_id"],
                    "CHANGES_REQUIRED",
                    f"Repair revision {revision} still requires changes",
                )
                _create_repair(execution_task, revision + 1, result)
            else:
                transition(task_id, "CHANGES_REQUIRED", "DSH requested changes")
                _create_repair(task, revision + 1, result)
            current_internal = relay.get_task(execution_task["relay_task_id"])
            if current_internal["status"] == "REVIEWING":
                relay.transition(
                    current_internal["task_id"],
                    "REVISION_REQUESTED",
                    "Pipeline created a targeted repair revision",
                )
        else:
            transition(task_id, "BLOCKED", result["summary"])
            if task.get("kind") == "REPAIR":
                transition(
                    execution_task["task_id"],
                    "BLOCKED",
                    f"Repair revision {revision} blocked",
                )
            _finalize_internal_blocked(internal, result, execution_task)
        update_integration_ready()
        return result
    except Exception as error:  # noqa: BLE001
        current = get_task(task_id)
        if current["status"] not in PIPELINE_TERMINAL:
            try:
                transition(
                    task_id,
                    "BLOCKED",
                    f"REVIEW_FAILED: {type(error).__name__}: {error}",
                )
            except PipelineError:
                pass
        update_fields(task_id, last_error=f"{type(error).__name__}: {error}")
        raise


def update_integration_ready() -> list[str]:
    changed: list[str] = []
    for task in list_tasks():
        if task["status"] != "VERIFIED" or task.get("kind") == "REPAIR":
            continue
        satisfied, _ = dependencies_satisfied(task)
        if not satisfied:
            continue
        transition(
            task["task_id"],
            "INTEGRATION_READY",
            "Dependencies and review are complete",
        )
        changed.append(task["task_id"])
    return changed


def _schedulable_implementation(queue_id: str | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for task in list_tasks(enabled=True):
        if queue_id is not None and task.get("queue_id") != queue_id:
            continue
        if task["status"] != "READY":
            continue
        satisfied, _ = dependencies_satisfied(task)
        if satisfied:
            candidates.append(task)
    return candidates


def _schedulable_review(queue_id: str | None) -> list[dict[str, Any]]:
    return [
        task
        for task in list_tasks(enabled=True)
        if task["status"] == "REVIEW_PENDING"
        and (queue_id is None or task.get("queue_id") == queue_id)
    ]


class PipelineRunner:
    """Single-process coordinator with one implementation and one review slot."""

    def __init__(
        self,
        *,
        queue_id: str | None,
        reviewer_mode: str,
        reviewer_bin: Path | None = None,
        manual_supervised: bool = False,
    ):
        self.queue_id = queue_id
        self.reviewer_mode = reviewer_mode
        self.reviewer_bin = reviewer_bin
        self.manual_supervised = manual_supervised
        self.implementation_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="relay-codex"
        )
        self.review_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="relay-review"
        )
        self.implementation_future: Future[Any] | None = None
        self.review_future: Future[Any] | None = None
        self.errors: list[dict[str, str]] = []
        self.observed_states: list[str] = []

    def _record_states(self) -> None:
        state = "|".join(
            f"{task['task_id']}:{task['status']}"
            for task in list_tasks(queue_id=self.queue_id)
        )
        if not self.observed_states or self.observed_states[-1] != state:
            self.observed_states.append(state)

    def _collect_finished(self) -> None:
        if self.implementation_future is not None and self.implementation_future.done():
            try:
                self.implementation_future.result()
            except Exception as error:  # noqa: BLE001
                self.errors.append(
                    {"slot": "implementation", "error": f"{type(error).__name__}: {error}"}
                )
            self.implementation_future = None
        if self.review_future is not None and self.review_future.done():
            try:
                self.review_future.result()
            except Exception as error:  # noqa: BLE001
                self.errors.append(
                    {"slot": "review", "error": f"{type(error).__name__}: {error}"}
                )
            self.review_future = None

    def _dispatch(self) -> None:
        self._record_states()
        if self.implementation_future is None:
            candidates = _schedulable_implementation(self.queue_id)
            if candidates:
                candidate = candidates[0]
                revision = (
                    int(candidate["repair_for_revision"]) + 1
                    if candidate.get("kind") == "REPAIR"
                    else int(candidate["revision"]) + 1
                )
                self.implementation_future = self.implementation_executor.submit(
                    implement_task, candidate["task_id"]
                )
                emit_event(
                    "IMPLEMENTATION_WORKER_STARTED",
                    candidate["task_id"],
                    revision=revision,
                    payload={"slot": 1},
                )
        if self.review_future is None:
            candidates = _schedulable_review(self.queue_id)
            if candidates:
                candidate = candidates[0]
                if self.reviewer_mode == "manual_dsh" and not self.manual_supervised:
                    update_fields(
                        candidate["task_id"],
                        last_error=(
                            "SECURITY_BLOCKED: direct DSH review requires "
                            "--manual-supervised-review"
                        ),
                    )
                else:
                    self.review_future = self.review_executor.submit(
                        review_task,
                        candidate["task_id"],
                        reviewer_mode=self.reviewer_mode,
                        reviewer_bin=self.reviewer_bin,
                        manual_supervised=self.manual_supervised,
                    )
                    emit_event(
                        "REVIEW_WORKER_STARTED",
                        candidate["task_id"],
                        revision=int(candidate["revision"]),
                        bundle_id=candidate["current_bundle_id"],
                        payload={"slot": 1},
                    )

    def run(self, *, timeout: int = 1800, poll_seconds: float = 0.2) -> dict[str, Any]:
        started = time.monotonic()
        idle_rounds = 0
        try:
            while time.monotonic() - started < timeout:
                self._collect_finished()
                self._dispatch()
                active = (
                    self.implementation_future is not None
                    or self.review_future is not None
                )
                if not active:
                    pending_ready = _schedulable_implementation(self.queue_id)
                    pending_review = _schedulable_review(self.queue_id)
                    idle_rounds += 1
                    if not pending_ready and not pending_review and idle_rounds >= 2:
                        break
                else:
                    idle_rounds = 0
                time.sleep(poll_seconds)
            else:
                raise PipelineError(
                    "PIPELINE_TIMEOUT",
                    f"Pipeline did not become idle within {timeout} seconds",
                )
        finally:
            self.implementation_executor.shutdown(wait=True, cancel_futures=False)
            self.review_executor.shutdown(wait=True, cancel_futures=False)
        self._collect_finished()
        self._record_states()
        return {
            "queue_id": self.queue_id,
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "tasks": list_tasks(queue_id=self.queue_id),
            "errors": self.errors,
            "observed_states": self.observed_states,
        }


def events(after: int = 0, task_id: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM pipeline_events WHERE event_id > ?"
    values: list[Any] = [after]
    if task_id:
        sql += " AND task_id = ?"
        values.append(task_id)
    sql += " ORDER BY event_id"
    with connect() as connection:
        rows = connection.execute(sql, values).fetchall()
    return [
        {
            **dict(row),
            "payload": json.loads(row["payload_json"]),
        }
        for row in rows
    ]


def revisions(task_id: str) -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM pipeline_revisions
            WHERE task_id = ? ORDER BY revision
            """,
            (task_id,),
        ).fetchall()
    return [
        {
            **dict(row),
            "changed_files": json.loads(row["changed_files_json"]),
            "test_evidence": json.loads(row["test_evidence_json"]),
        }
        for row in rows
    ]


def command_status(args: argparse.Namespace) -> None:
    if args.task_id:
        task = get_task(args.task_id)
        value = {
            "task": task,
            "dependencies_satisfied": dependencies_satisfied(task),
            "revisions": revisions(args.task_id),
            "events": events(task_id=args.task_id),
            "security": security_status(),
        }
    else:
        value = {
            "tasks": list_tasks(),
            "security": security_status(),
            "event_count": len(events()),
        }
    print(json.dumps(value, indent=2, ensure_ascii=False))


def command_seed(args: argparse.Namespace) -> None:
    tasks = seed_phase_a()
    print(
        json.dumps(
            {
                "queue_id": "phase-a-truth-safety-gate",
                "enabled": False,
                "task_ids": [task["task_id"] for task in tasks],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def command_create(args: argparse.Namespace) -> None:
    task = create_task(
        task_id=args.task_id,
        title=args.title,
        objective=args.objective,
        repository_id=args.repository_id,
        source_repo=args.repo,
        dependencies=args.dependency or [],
        acceptance_criteria=args.acceptance,
        test_commands=[args.test],
        constraints=args.constraint or [],
        allowed_paths=args.allowed_path or [],
        queue_id=args.queue,
        enabled=not args.disabled,
        priority=args.priority,
    )
    print(json.dumps(task, indent=2, ensure_ascii=False))


def command_run(args: argparse.Namespace) -> int:
    if args.reviewer_mode == "manual_dsh" and not args.manual_supervised_review:
        raise PipelineError(
            "MANUAL_APPROVAL_REQUIRED",
            "Direct DSH requires --manual-supervised-review while OS isolation is blocked",
        )
    runner = PipelineRunner(
        queue_id=args.queue,
        reviewer_mode=args.reviewer_mode,
        reviewer_bin=Path(args.reviewer_bin) if args.reviewer_bin else None,
        manual_supervised=args.manual_supervised_review,
    )
    result = runner.run(timeout=args.timeout)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if not result["errors"] else 2


def command_approve_queue(args: argparse.Namespace) -> None:
    count = set_queue_enabled(args.queue_id, not args.disable)
    print(
        json.dumps(
            {
                "queue_id": args.queue_id,
                "enabled": not args.disable,
                "updated_tasks": count,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def command_events(args: argparse.Namespace) -> None:
    print(
        json.dumps(
            events(after=args.after, task_id=args.task_id or None),
            indent=2,
            ensure_ascii=False,
        )
    )


def command_security(args: argparse.Namespace) -> None:
    print(json.dumps(security_status(), indent=2, ensure_ascii=False))


def command_reconcile_review(args: argparse.Namespace) -> None:
    print(
        json.dumps(
            reconcile_blocked_review(
                args.task_id, reviewer_mode=args.reviewer_mode
            ),
            indent=2,
            ensure_ascii=False,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    status = subparsers.add_parser("status", help="Show pipeline queue and task state")
    status.add_argument("--task-id", default="")
    status.set_defaults(func=command_status)

    seed = subparsers.add_parser(
        "seed-phase-a", help="Materialize the disabled Phase A P0 queue"
    )
    seed.set_defaults(func=command_seed)

    create = subparsers.add_parser("create", help="Create a pipeline task")
    create.add_argument("--task-id", required=True)
    create.add_argument("--title", required=True)
    create.add_argument("--objective", required=True)
    create.add_argument("--repository-id", required=True)
    create.add_argument("--repo", required=True)
    create.add_argument("--dependency", action="append", default=[])
    create.add_argument("--acceptance", action="append", required=True)
    create.add_argument("--constraint", action="append", default=[])
    create.add_argument("--allowed-path", action="append", default=[])
    create.add_argument("--queue", default="")
    create.add_argument("--priority", type=int, default=100)
    create.add_argument("--disabled", action="store_true")
    create.add_argument("--test", nargs=argparse.REMAINDER, required=True)
    create.set_defaults(func=command_create)

    run = subparsers.add_parser("run", help="Run one implementation and one review slot")
    run.add_argument("--queue", default="")
    run.add_argument(
        "--reviewer-mode",
        choices=("synthetic", "manual_dsh", "isolated_broker"),
        default="manual_dsh",
    )
    run.add_argument("--reviewer-bin", default="")
    run.add_argument("--manual-supervised-review", action="store_true")
    run.add_argument("--timeout", type=int, default=1800)
    run.set_defaults(func=command_run)

    approve = subparsers.add_parser(
        "approve-queue", help="Enable or disable a materialized queue"
    )
    approve.add_argument("--queue-id", required=True)
    approve.add_argument("--disable", action="store_true")
    approve.set_defaults(func=command_approve_queue)

    event_parser = subparsers.add_parser("events", help="Read append-only pipeline events")
    event_parser.add_argument("--after", type=int, default=0)
    event_parser.add_argument("--task-id", default="")
    event_parser.set_defaults(func=command_events)

    security = subparsers.add_parser("security", help="Show reviewer isolation gate")
    security.set_defaults(func=command_security)

    reconcile = subparsers.add_parser(
        "reconcile-review",
        help="Recover a BLOCKED task from an existing valid DSH PASS log",
    )
    reconcile.add_argument("--task-id", required=True)
    reconcile.add_argument(
        "--reviewer-mode",
        choices=("manual_dsh", "isolated_broker"),
        default="manual_dsh",
    )
    reconcile.set_defaults(func=command_reconcile_review)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        result = args.func(args)
    except (PipelineError, relay.RelayError) as error:
        print(
            json.dumps(
                {
                    "status": "error",
                    "category": getattr(error, "category", "PIPELINE_ERROR"),
                    "error": str(error),
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    except Exception as error:  # noqa: BLE001
        print(
            json.dumps(
                {
                    "status": "error",
                    "category": "INTERNAL_ERROR",
                    "error": f"{type(error).__name__}: {error}",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    return 0 if result is None else int(result)


if __name__ == "__main__":
    raise SystemExit(main())
