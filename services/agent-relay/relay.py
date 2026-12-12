#!/usr/bin/env python3
"""Minimal, auditable Codex -> DSH -> Codex relay.

The relay owns only engineering task state. It does not write Cairn,
University OS, or Pigeon data. Codex is the sole code modifier; DSH runs in its
default read-only headless profile and acts as an independent review gate.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import git_audit
from process_runner import kill_process_tree, run_bounded_process


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "relay.sqlite3"
TASKS_DIR = ROOT / "tasks"
ARTIFACTS_DIR = ROOT / "artifacts"
LOGS_DIR = ROOT / "logs"
REPORTS_DIR = ROOT / "reports"
ROOT_REPORTS_DIR = ROOT.parent / "reports"
WORKTREES_DIR = ROOT / "worktrees"
CONTRACTS_DIR = ROOT / "contracts"

DEFAULT_MAX_REVISIONS = 2
DEFAULT_CODEX_TIMEOUT = 600
DEFAULT_DSH_TIMEOUT = 600
DEFAULT_STALE_HEARTBEAT_SECONDS = 7200
DEFAULT_MAX_TASK_ARTIFACT_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_TASK_LOG_BYTES = 128 * 1024 * 1024
DEFAULT_MAX_TASK_ARTIFACT_FILES = 2000

TASK_STATUS_EXIT_CODES = {
    "PASSED": 0,
    "FAILED": 1,
    "BLOCKED": 2,
    "NEEDS_USER": 3,
}

SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_-]{8,}"), "sk-<redacted>"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "gh_<redacted>"),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,\"'}]+"),
        r"\1<redacted>",
    ),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|access[_-]?token|token|secret|password)"
            r"\s*[:=]\s*)[^\s,\"'}]+"
        ),
        r"\1<redacted>",
    ),
)
WINDOWS_ABSOLUTE_PATH = re.compile(
    r"(?i)\b[A-Z]:[\\/](?:[^\\/\s\"'<>|]+[\\/])*[^\\/\s\"'<>|]*"
)

TERMINAL_STATES = {"PASSED", "NEEDS_USER", "BLOCKED", "FAILED"}
ALLOWED_TRANSITIONS = {
    "QUEUED": {"PLANNING", "BLOCKED", "FAILED", "NEEDS_USER"},
    "PLANNING": {"IMPLEMENTING", "BLOCKED", "FAILED", "NEEDS_USER"},
    "IMPLEMENTING": {"TESTING", "BLOCKED", "FAILED", "NEEDS_USER"},
    "TESTING": {"REVIEWING", "BLOCKED", "FAILED", "NEEDS_USER"},
    "REVIEWING": {
        "PASSED",
        "REVISION_REQUESTED",
        "BLOCKED",
        "FAILED",
        "NEEDS_USER",
    },
    "REVISION_REQUESTED": {
        "IMPLEMENTING",
        "BLOCKED",
        "FAILED",
        "NEEDS_USER",
    },
}


class RelayError(RuntimeError):
    """A fail-closed relay error with a stable category."""

    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact_text(value: str) -> str:
    redacted = value
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def redact_dsh_paths(value: str) -> str:
    return WINDOWS_ABSOLUTE_PATH.sub("<path>", redact_text(value))


def redact_structure(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            redact_dsh_paths(str(key)): redact_structure(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_structure(item) for item in value]
    if isinstance(value, str):
        return redact_dsh_paths(value)
    return value


def redact_file(path: Path) -> None:
    if not path.exists() or not path.is_file():
        return
    raw = path.read_text(encoding="utf-8", errors="replace")
    redacted = redact_text(raw)
    if redacted != raw:
        path.write_text(redacted, encoding="utf-8")


def status_exit_code(status: str) -> int:
    return TASK_STATUS_EXIT_CODES.get(status, 2)


def timestamp_age_seconds(value: str | None) -> int | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - parsed).total_seconds()))
    except (TypeError, ValueError):
        return None


def parse_csv(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        for item in value.split("|"):
            item = item.strip()
            if item:
                result.append(item)
    return result


def ensure_dirs() -> None:
    for path in (
        ROOT,
        TASKS_DIR,
        ARTIFACTS_DIR,
        LOGS_DIR,
        REPORTS_DIR,
        ROOT_REPORTS_DIR,
        WORKTREES_DIR,
        CONTRACTS_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


TASK_COLUMNS = {
    "source_repo": "TEXT",
    "worktree_path": "TEXT",
    "branch_name": "TEXT",
    "base_commit": "TEXT",
    "source_status_sha256": "TEXT",
    "git_control_sha256": "TEXT",
    "worker_pid": "INTEGER",
    "worker_started_at": "TEXT",
    "worker_finished_at": "TEXT",
    "worker_log": "TEXT",
    "process_status": "TEXT",
    "process_exit_code": "INTEGER",
    "quality_status": "TEXT",
    "patch_ref": "TEXT",
    "resulting_commit": "TEXT",
    "receipt_ref": "TEXT",
    "last_heartbeat_at": "TEXT",
}


def _migrate_schema(connection: sqlite3.Connection) -> None:
    existing = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
    }
    for name, sql_type in TASK_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE tasks ADD COLUMN {name} {sql_type}")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS repo_locks (
            repo_key TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            pid INTEGER,
            acquired_at TEXT NOT NULL,
            released_at TEXT
        );
        CREATE TABLE IF NOT EXISTS recovery_checks (
            check_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            findings_json TEXT NOT NULL,
            action TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    lock_columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(repo_locks)").fetchall()
    }
    if "released_at" not in lock_columns:
        connection.execute("ALTER TABLE repo_locks ADD COLUMN released_at TEXT")


@contextmanager
def connect():
    ensure_dirs()
    connection = sqlite3.connect(DB_PATH, timeout=30)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(
            """
        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            objective TEXT NOT NULL,
            project TEXT NOT NULL,
            constraints_json TEXT NOT NULL,
            acceptance_criteria_json TEXT NOT NULL,
            assigned_agent TEXT NOT NULL,
            status TEXT NOT NULL,
            iteration INTEGER NOT NULL DEFAULT 0,
            artifacts_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            from_status TEXT,
            to_status TEXT NOT NULL,
            iteration INTEGER NOT NULL,
            reason TEXT NOT NULL,
            artifact TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES tasks(task_id)
        );
            """
        )
        _migrate_schema(connection)
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    task = dict(row)
    task["constraints"] = json.loads(task.pop("constraints_json"))
    task["acceptance_criteria"] = json.loads(
        task.pop("acceptance_criteria_json")
    )
    task["artifacts"] = json.loads(task.pop("artifacts_json"))
    return task


def get_task(task_id: str) -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
    if row is None:
        raise RelayError("TASK_NOT_FOUND", f"Unknown task: {task_id}")
    return row_to_task(row)


def task_snapshot_path(task_id: str) -> Path:
    return TASKS_DIR / f"{task_id}.json"


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    temp_path.write_text(payload, encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(temp_path, path)
            return
        except PermissionError:
            if attempt == 4:
                # Some Windows filters block rename but allow an in-place write.
                path.write_text(payload, encoding="utf-8")
                return
            time.sleep(0.05 * (2**attempt))


def write_json_if_absent(path: Path, value: Any) -> tuple[bool, dict[str, Any]]:
    """Atomically materialize JSON once and return the winner's content."""

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp_path, path)
            return True, value
        except FileExistsError:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(existing, dict):
                raise RelayError(
                    "RECEIPT_CONFLICT",
                    "Existing Receipt is not a JSON object",
                )
            return False, existing
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def append_artifact(task_id: str, path: Path) -> None:
    relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT artifacts_json FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        if row is None:
            raise RelayError("TASK_NOT_FOUND", f"Unknown task: {task_id}")
        artifacts = json.loads(row["artifacts_json"])
        if relative not in artifacts:
            artifacts.append(relative)
            connection.execute(
                "UPDATE tasks SET artifacts_json = ?, updated_at = ? "
                "WHERE task_id = ?",
                (json.dumps(artifacts), utc_now(), task_id),
            )
    snapshot_task(task_id)


def snapshot_task(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    write_json(task_snapshot_path(task_id), task)
    return task


def update_task_fields(
    task_id: str, *, snapshot: bool = True, **fields: Any
) -> dict[str, Any]:
    allowed = set(TASK_COLUMNS) | {"status", "iteration"}
    unknown = set(fields) - allowed
    if unknown:
        raise RelayError("INVALID_FIELD", f"Unknown task fields: {sorted(unknown)}")
    if not fields:
        return get_task(task_id)
    fields["updated_at"] = utc_now()
    assignments = ", ".join(f"{name} = ?" for name in fields)
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            f"UPDATE tasks SET {assignments} WHERE task_id = ?",
            [*fields.values(), task_id],
        )
        if cursor.rowcount != 1:
            raise RelayError("TASK_NOT_FOUND", f"Unknown task: {task_id}")
    return snapshot_task(task_id) if snapshot else get_task(task_id)


def create_task(
    objective: str,
    project: str,
    constraints: list[str],
    acceptance_criteria: list[str],
    test_command: list[str],
    source_repo: str = "",
) -> dict[str, Any]:
    if not objective.strip():
        raise RelayError("INVALID_TASK", "objective must not be empty")
    if not acceptance_criteria:
        raise RelayError(
            "INVALID_TASK", "at least one acceptance criterion is required"
        )
    if not test_command:
        raise RelayError("INVALID_TASK", "at least one test command is required")

    task_id = "relay_" + uuid.uuid4().hex[:16]
    now = utc_now()
    task_constraints = list(constraints)
    task_constraints.append(f"test_command={json.dumps(test_command)}")
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO tasks (
                task_id, objective, project, constraints_json,
                acceptance_criteria_json, assigned_agent, status, iteration,
                artifacts_json, created_at, updated_at, source_repo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                objective.strip(),
                project,
                json.dumps(task_constraints, ensure_ascii=False),
                json.dumps(acceptance_criteria, ensure_ascii=False),
                "codex",
                "QUEUED",
                0,
                "[]",
                now,
                now,
                source_repo or None,
            ),
        )
        connection.execute(
            """
            INSERT INTO events (
                task_id, from_status, to_status, iteration, reason,
                artifact, created_at
            ) VALUES (?, NULL, ?, 0, ?, NULL, ?)
            """,
            (task_id, "QUEUED", "Task created", now),
        )
    task = snapshot_task(task_id)
    append_artifact(task_id, task_snapshot_path(task_id))
    return get_task(task_id)


def transition(
    task_id: str,
    to_status: str,
    reason: str,
    artifact: Path | None = None,
) -> dict[str, Any]:
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        if row is None:
            raise RelayError("TASK_NOT_FOUND", f"Unknown task: {task_id}")
        from_status = row["status"]
        if from_status in TERMINAL_STATES:
            raise RelayError(
                "TERMINAL_TASK",
                f"Task {task_id} is already terminal: {from_status}",
            )
        if to_status not in ALLOWED_TRANSITIONS.get(from_status, set()):
            raise RelayError(
                "INVALID_TRANSITION",
                f"Illegal transition {from_status} -> {to_status}",
            )
        iteration = int(row["iteration"])
        if to_status == "IMPLEMENTING" and from_status == "REVISION_REQUESTED":
            iteration += 1
        artifact_value = None
        if artifact is not None:
            artifact_value = artifact.resolve().relative_to(
                ROOT.resolve()
            ).as_posix()
        now = utc_now()
        connection.execute(
            "UPDATE tasks SET status = ?, iteration = ?, updated_at = ? "
            "WHERE task_id = ?",
            (to_status, iteration, now, task_id),
        )
        connection.execute(
            """
            INSERT INTO events (
                task_id, from_status, to_status, iteration, reason,
                artifact, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                from_status,
                to_status,
                iteration,
                reason,
                artifact_value,
                now,
            ),
        )
    return snapshot_task(task_id)


def record_heartbeat(task_id: str) -> None:
    update_task_fields(task_id, last_heartbeat_at=utc_now())


def task_paths(task_id: str) -> dict[str, Path]:
    task_artifacts = ARTIFACTS_DIR / task_id
    task_logs = LOGS_DIR / task_id
    task_artifacts.mkdir(parents=True, exist_ok=True)
    task_logs.mkdir(parents=True, exist_ok=True)
    return {"artifacts": task_artifacts, "logs": task_logs}


def _tree_size(root: Path) -> tuple[int, int]:
    files = 0
    total = 0
    if not root.exists():
        return files, total
    for current, _, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in names:
            path = current_path / name
            try:
                stat = path.lstat()
            except OSError:
                continue
            files += 1
            total += stat.st_size
    return files, total


def artifact_retention_report(
    task_id: str,
    *,
    max_total_bytes: int = DEFAULT_MAX_TASK_ARTIFACT_BYTES,
    max_log_bytes: int = DEFAULT_MAX_TASK_LOG_BYTES,
    max_files: int = DEFAULT_MAX_TASK_ARTIFACT_FILES,
) -> dict[str, Any]:
    """Record artifact growth without deleting debugging evidence."""

    paths = task_paths(task_id)
    artifact_files, artifact_bytes = _tree_size(paths["artifacts"])
    log_files, log_bytes = _tree_size(paths["logs"])
    total_files = artifact_files + log_files
    total_bytes = artifact_bytes + log_bytes
    violations = []
    if total_bytes > max_total_bytes:
        violations.append("task_total_bytes")
    if log_bytes > max_log_bytes:
        violations.append("task_log_bytes")
    if total_files > max_files:
        violations.append("task_file_count")
    report = {
        "schema": "agent_relay.artifact_retention.v1",
        "task_id": task_id,
        "policy": {
            "max_task_total_bytes": max_total_bytes,
            "max_task_log_bytes": max_log_bytes,
            "max_task_files": max_files,
            "automatic_deletion": False,
            "on_limit": "BLOCK_PASS_AND_REQUIRE_EXPLICIT_RETENTION_REVIEW",
        },
        "observed": {
            "artifact_files": artifact_files,
            "artifact_bytes": artifact_bytes,
            "log_files": log_files,
            "log_bytes": log_bytes,
            "total_files": total_files,
            "total_bytes": total_bytes,
        },
        "violations": violations,
        "within_limits": not violations,
        "checked_at": utc_now(),
    }
    path = paths["artifacts"] / "artifact-retention.json"
    write_json(path, report)
    append_artifact(task_id, path)
    return report


def executable(name: str, env_name: str) -> Path:
    override = os.environ.get(env_name)
    if override:
        candidate = Path(override)
    else:
        found = shutil.which(name)
        candidate = Path(found) if found else Path(name)
    if not candidate.exists():
        raise RelayError(
            "PROVIDER_UNAVAILABLE",
            f"{name} executable not found; set {env_name}",
        )
    return candidate


def executable_command(name: str, env_name: str) -> list[str]:
    """Return a provider command, optionally from a JSON argv override."""

    override_name = f"{env_name}_COMMAND_JSON"
    raw = os.environ.get(override_name)
    if raw:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as error:
            raise RelayError(
                "INVALID_CONFIG", f"{override_name} must be valid JSON"
            ) from error
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(item, str) or not item for item in value)
        ):
            raise RelayError(
                "INVALID_CONFIG",
                f"{override_name} must be a non-empty JSON array of strings",
            )
        return value
    return [str(executable(name, env_name))]


def env_timeout(name: str, default: int, *, maximum: int = 86400) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise RelayError(
            "INVALID_CONFIG", f"{name} must be an integer, got {raw!r}"
        ) from error
    if not 1 <= value <= maximum:
        raise RelayError(
            "INVALID_CONFIG", f"{name} must be between 1 and {maximum}"
        )
    return value


def codex_isolated_config() -> tuple[list[str], dict[str, str]]:
    """Build a minimal Codex provider config without inheriting user MCP/hooks."""

    codex_home_value = os.environ.get("CODEX_HOME")
    codex_home = (
        Path(codex_home_value)
        if codex_home_value
        else Path.home() / ".codex"
    )
    config_path = codex_home / "config.toml"
    try:
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        raise RelayError(
            "INVALID_CONFIG", f"Cannot read Codex provider config: {error}"
        ) from error
    model = str(config.get("model") or "gpt-5.2-codex")
    provider_id = str(config.get("model_provider") or "openai")
    providers = config.get("model_providers") or {}
    provider = providers.get(provider_id) or {}
    args = [
        "--ignore-user-config",
        "-c",
        f"model={json.dumps(model)}",
        "-c",
        f"model_provider={json.dumps(provider_id)}",
    ]
    env: dict[str, str] = {}
    if provider:
        provider_data = {
            key: provider[key]
            for key in ("name", "base_url", "wire_api")
            if key in provider
        }
        token = provider.get("experimental_bearer_token")
        if token:
            provider_data["env_key"] = "RELAY_CODEX_PROVIDER_TOKEN"
            env["RELAY_CODEX_PROVIDER_TOKEN"] = str(token)
        provider_text = "{"
        provider_text += ",".join(
            f"{key}={json.dumps(value)}"
            for key, value in provider_data.items()
        )
        provider_text += "}"
        args.extend(
            ["-c", f"model_providers.{provider_id}={provider_text}"]
        )
    if config.get("model_catalog_json"):
        args.extend(
            [
                "-c",
                f"model_catalog_json={json.dumps(config['model_catalog_json'])}",
            ]
        )
    if config.get("model_reasoning_effort"):
        args.extend(
            [
                "-c",
                f"model_reasoning_effort={json.dumps(config['model_reasoning_effort'])}",
            ]
        )
    return args, env


def default_dsh_bin() -> Path:
    local_appdata = os.environ.get("LOCALAPPDATA")
    if not local_appdata:
        return Path("dsh.cmd")
    return (
        Path(local_appdata)
        / "Programs"
        / "DeepSeek Harness"
        / "resources"
        / "runtime"
        / "cli"
        / "bin"
        / "dsh.cmd"
    )


def process_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def repo_lock_key(source_repo: str) -> str:
    return hashlib.sha256(
        str(Path(source_repo).resolve()).casefold().encode("utf-8")
    ).hexdigest()


def acquire_repo_lock(task_id: str, source_repo: str) -> str:
    key = repo_lock_key(source_repo)
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM repo_locks WHERE repo_key = ?", (key,)
        ).fetchone()
        if row is not None and row["released_at"] is None:
            if row["task_id"] == task_id and process_alive(row["pid"]):
                return key
            if process_alive(row["pid"]):
                raise RelayError(
                    "REPO_BUSY",
                    f"Repository already leased by {row['task_id']} (pid {row['pid']})",
                )
            raise RelayError(
                "STALE_REPO_LOCK",
                f"Repository has stale lease for {row['task_id']}; run recover",
            )
        if row is None:
            connection.execute(
                "INSERT INTO repo_locks(repo_key, task_id, pid, acquired_at, "
                "released_at) VALUES (?, ?, NULL, ?, NULL)",
                (key, task_id, utc_now()),
            )
        else:
            connection.execute(
                "UPDATE repo_locks SET task_id = ?, pid = NULL, acquired_at = ?, "
                "released_at = NULL WHERE repo_key = ?",
                (task_id, utc_now(), key),
            )
    return key


def set_repo_lock_pid(task_id: str, pid: int) -> None:
    with connect() as connection:
        cursor = connection.execute(
            "UPDATE repo_locks SET pid = ? WHERE task_id = ? AND released_at IS NULL",
            (pid, task_id),
        )
        if cursor.rowcount != 1:
            raise RelayError("LOCK_MISSING", f"No lease for {task_id}")


def release_repo_lock(task_id: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE repo_locks SET released_at = ? "
            "WHERE task_id = ? AND released_at IS NULL",
            (utc_now(), task_id),
        )


def prepare_worktree(
    task_id: str, source_repo: Path, *, allow_dirty_base: bool = False
) -> dict[str, Any]:
    try:
        state = git_audit.repository_state(source_repo)
    except Exception as error:  # noqa: BLE001
        raise RelayError("INVALID_REPO", str(error)) from error
    if not state["clean"] and not allow_dirty_base:
        raise RelayError(
            "DIRTY_SOURCE_REPO",
            "Source repository has changes. Commit/stash them, or explicitly "
            "pass --allow-dirty-base after confirming HEAD is the intended base.",
        )
    source_path = Path(state["top_level"])
    tracked = [
        item.decode("utf-8", errors="replace")
        for item in git_audit.run_git(
            source_path, ["ls-files", "-z"]
        ).stdout.split(b"\0")
        if item
    ]
    tracked_sensitive = [
        path
        for path in tracked
        if git_audit.path_exclusion(path) == "credential_or_secret_pattern"
    ]
    if tracked_sensitive:
        raise RelayError(
            "TRACKED_SENSITIVE_FILES",
            "Repository tracks credential-like files; refusing isolated execution: "
            + ", ".join(tracked_sensitive[:20]),
        )
    key = acquire_repo_lock(task_id, str(source_path))
    worktree = WORKTREES_DIR / task_id
    branch = f"relay/{task_id}"
    if worktree.exists():
        release_repo_lock(task_id)
        raise RelayError("WORKTREE_EXISTS", f"Worktree already exists: {worktree}")
    try:
        git_audit.run_git(
            source_path,
            ["clone", "--shared", "--no-hardlinks", "--no-checkout", ".", str(worktree)],
        )
        git_audit.run_git(
            worktree, ["switch", "--create", branch, state["head"]]
        )
        git_audit.run_git(worktree, ["remote", "remove", "origin"], check=False)
        git_audit.run_git(
            worktree, ["config", "--local", "credential.helper", ""]
        )
        git_audit.run_git(
            worktree, ["config", "--local", "credential.interactive", "false"]
        )
    except Exception:
        release_repo_lock(task_id)
        raise
    control = git_audit.git_control_fingerprint(worktree)
    update_task_fields(
        task_id,
        source_repo=str(source_path),
        worktree_path=str(worktree),
        branch_name=branch,
        base_commit=state["head"],
        source_status_sha256=state["status_sha256"],
        git_control_sha256=control["sha256"],
    )
    setup = {
        "schema": "agent_relay.worktree.v1",
        "task_id": task_id,
        "source_repo": str(source_path),
        "worktree_path": str(worktree),
        "branch": branch,
        "base_commit": state["head"],
        "source_was_clean": state["clean"],
        "allow_dirty_base": bool(allow_dirty_base),
        "source_status_sha256": state["status_sha256"],
        "git_control_sha256": control["sha256"],
        "isolation_mode": "local_clone_no_remote",
        "repository_ref": state["remote"] or str(source_path),
        "lock_key": key,
        "created_at": utc_now(),
    }
    setup_path = task_paths(task_id)["artifacts"] / "worktree.json"
    write_json(setup_path, setup)
    append_artifact(task_id, setup_path)
    return setup


def verify_source_unchanged(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    source_repo = task.get("source_repo")
    if not source_repo:
        raise RelayError("SOURCE_REPO_MISSING", "Task has no source repository")
    current = git_audit.repository_state(Path(source_repo))
    unchanged = (
        current["head"] == task.get("base_commit")
        and current["status_sha256"] == task.get("source_status_sha256")
    )
    result = {
        "schema": "agent_relay.source_integrity.v1",
        "task_id": task_id,
        "source_repo": source_repo,
        "base_commit": task.get("base_commit"),
        "current_head": current["head"],
        "base_status_sha256": task.get("source_status_sha256"),
        "current_status_sha256": current["status_sha256"],
        "unchanged": unchanged,
        "checked_at": utc_now(),
    }
    artifact = task_paths(task_id)["artifacts"] / "source-integrity.json"
    write_json(artifact, result)
    append_artifact(task_id, artifact)
    if not unchanged:
        raise RelayError(
            "SOURCE_REPO_MUTATED",
            "Original repository changed while worktree was active",
        )
    return result


def verify_worktree_integrity(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    worktree = Path(task.get("worktree_path") or "")
    if not task.get("worktree_path") or not worktree.exists():
        raise RelayError("WORKTREE_MISSING", "Task isolated checkout is missing")
    head = git_audit.text(git_audit.run_git(worktree, ["rev-parse", "HEAD"]).stdout)
    stash = git_audit.run_git(worktree, ["stash", "list", "--format=%H"]).stdout
    control = git_audit.git_control_fingerprint(worktree)
    checks = {
        "head_pinned": head == task.get("base_commit"),
        "stash_empty": not stash.strip(),
        "git_control_unchanged": (
            control["sha256"] == task.get("git_control_sha256")
        ),
    }
    result = {
        "schema": "agent_relay.worktree_integrity.v1",
        "task_id": task_id,
        "worktree": str(worktree),
        "base_commit": task.get("base_commit"),
        "current_head": head,
        "stash_entries": len(stash.splitlines()),
        "baseline_git_control_sha256": task.get("git_control_sha256"),
        "current_git_control_sha256": control["sha256"],
        "checks": checks,
        "unchanged": all(checks.values()),
        "checked_at": utc_now(),
    }
    artifact = task_paths(task_id)["artifacts"] / "worktree-integrity.json"
    write_json(artifact, result)
    append_artifact(task_id, artifact)
    if not result["unchanged"]:
        raise RelayError(
            "WORKTREE_INTEGRITY_FAILED",
            f"Isolated checkout integrity failed: {checks}",
        )
    return result


def preflight_workspace_write(task_id: str, repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    if not repo.is_dir():
        raise RelayError("WORKSPACE_PRECHECK_FAILED", f"Missing workspace: {repo}")
    dirs = [
        repo,
        TASKS_DIR,
        ARTIFACTS_DIR / task_id,
        LOGS_DIR / task_id,
    ]
    checks: list[dict[str, Any]] = []
    try:
        for directory in dirs:
            directory.mkdir(parents=True, exist_ok=True)
            handle = tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix=".relay-write-preflight-",
                suffix=".tmp",
                dir=directory,
                delete=False,
            )
            probe_path = Path(handle.name)
            replace_target = probe_path.with_suffix(".replaced")
            try:
                with handle:
                    handle.write("relay-write-preflight\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                value = probe_path.read_text(encoding="utf-8")
                if value != "relay-write-preflight\n":
                    raise OSError("read-back mismatch")
                os.replace(probe_path, replace_target)
                if replace_target.read_text(encoding="utf-8") != value:
                    raise OSError("atomic replace read-back mismatch")
                replace_target.unlink()
            finally:
                for candidate in (probe_path, replace_target):
                    try:
                        candidate.unlink()
                    except OSError:
                        pass
            checks.append({"path": str(directory), "status": "PASS"})
    except Exception as error:  # noqa: BLE001
        result = {
            "schema": "agent_relay.write_preflight.v1",
            "task_id": task_id,
            "workspace": str(repo),
            "status": "BLOCKED",
            "error": f"{type(error).__name__}: {error}",
            "checks": checks,
            "checked_at": utc_now(),
        }
        artifact = task_paths(task_id)["artifacts"] / "write-preflight.json"
        write_json(artifact, result)
        append_artifact(task_id, artifact)
        raise RelayError(
            "WORKSPACE_PRECHECK_FAILED",
            f"Workspace is not writable before Codex start: {error}",
        ) from error
    result = {
        "schema": "agent_relay.write_preflight.v1",
        "task_id": task_id,
        "workspace": str(repo),
        "status": "PASS",
        "operations": ["create", "write", "read", "atomic_replace", "delete"],
        "checks": checks,
        "checked_at": utc_now(),
    }
    artifact = task_paths(task_id)["artifacts"] / "write-preflight.json"
    write_json(artifact, result)
    append_artifact(task_id, artifact)
    return result


def run_process(
    argv: list[str],
    cwd: Path,
    log_prefix: Path,
    timeout: int,
    input_text: str | None = None,
    env_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    if env_overrides:
        env.update(env_overrides)
    stdout_path = log_prefix.parent / f"{log_prefix.name}.stdout.log"
    stderr_path = log_prefix.parent / f"{log_prefix.name}.stderr.log"
    result = run_bounded_process(
        argv,
        cwd=cwd,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
        timeout=timeout,
        input_text=input_text,
        env=env,
    )
    stdout_raw = stdout_path.read_text(encoding="utf-8", errors="replace")
    stderr_raw = stderr_path.read_text(encoding="utf-8", errors="replace")
    stdout = redact_text(stdout_raw)
    stderr = redact_text(stderr_raw)
    if stdout != stdout_raw:
        stdout_path.write_text(stdout, encoding="utf-8")
    if stderr != stderr_raw:
        stderr_path.write_text(stderr, encoding="utf-8")
    return {
        "argv": argv,
        "pid": result["pid"],
        "exit_code": result["exit_code"],
        "timed_out": result["timed_out"],
        "termination": result["termination"],
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "stdout": stdout,
        "stderr": stderr,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }


def git_diff(repo: Path, base_commit: str = "HEAD") -> str:
    try:
        return git_audit.run_git(
            repo,
            [
                "diff", "--no-ext-diff", "--binary", "--full-index",
                "--find-renames", base_commit, "--",
            ],
        ).stdout.decode("utf-8", errors="replace")
    except Exception as error:  # noqa: BLE001
        return f"git diff failed: {error}"


def run_tests(task_id: str, repo: Path, test_command: list[str]) -> dict[str, Any]:
    paths = task_paths(task_id)
    task = get_task(task_id)
    prefix = paths["logs"] / f"tests-iter-{task['iteration']}"
    result = run_process(
        test_command,
        repo,
        prefix,
        timeout=env_timeout("RELAY_TEST_TIMEOUT", 300),
    )
    result.pop("argv", None)
    result["command"] = test_command
    result["passed"] = result["exit_code"] == 0 and not result["timed_out"]
    artifact = paths["artifacts"] / f"test-result-iter-{task['iteration']}.json"
    write_json(artifact, result)
    append_artifact(task_id, artifact)
    return result


def require_test_pass(test_result: dict[str, Any]) -> None:
    if test_result.get("timed_out"):
        raise RelayError("TEST_TIMEOUT", "Fixed test command timed out")
    if test_result.get("exit_code") != 0 or test_result.get("passed") is not True:
        raise RelayError(
            "TEST_FAILED",
            f"Fixed test command failed with exit code {test_result.get('exit_code')}",
        )


def codex_prompt(task: dict[str, Any], stage: str, audit: dict[str, Any] | None) -> str:
    criteria = "\n".join(f"- {item}" for item in task["acceptance_criteria"])
    constraints = "\n".join(f"- {item}" for item in task["constraints"])
    audit_block = ""
    if audit is not None:
        audit_block = (
            "\nThe independent DSH reviewer requested changes. Address every "
            "required_fix finding and preserve already-correct behavior:\n"
            + json.dumps(audit, indent=2, ensure_ascii=False)
            + "\n"
        )
    return f"""You are the sole implementation agent in an isolated Git worktree.
Work only inside the current worktree at {task.get("worktree_path") or "the current directory"}.
The original repository is {task.get("source_repo") or "unknown"}; never edit it.
Do not commit, push, merge, publish, access the network, or read credentials.

Task: {task["objective"]}
Project label: {task["project"]}
Stage: {stage}

Acceptance criteria:
{criteria}

Constraints:
{constraints}

Make the required file changes. Tests and documentation are allowed when the
objective or acceptance criteria require them. Keep changes minimal and report
every changed file.
{audit_block}
Return a concise summary of files changed and checks performed.
"""


def dsh_prompt(task: dict[str, Any], audit_input_path: Path) -> str:
    criteria = " | ".join(
        f"{index}. {item}"
        for index, item in enumerate(task["acceptance_criteria"], start=1)
    )
    return (
        "READ-ONLY MACHINE AUDIT. Your entire final answer MUST be one JSON "
        "object, with no Markdown, prose, table, or code fence. "
        "Review only the current workspace and relative audit input at "
        f"{audit_input_path.as_posix()}. Do not resolve or read absolute paths "
        "or walk to parent directories. The current working directory is the "
        "designated disposable review checkout. "
        f"OBJECTIVE: {task['objective']} "
        f"ACCEPTANCE CRITERIA, which are present and must be evaluated exactly: "
        f"{criteria} "
        "Reject if any criterion lacks evidence. Tests passing do not prove "
        "missing tests or documentation. Do not edit, commit, push, network, or "
        "read credentials. Do not invoke pwsh, bash, cmd, or any shell tool; use "
        "only read/glob/list methods and the supplied audit artifacts. "
        "Required JSON schema: "
        '{"schema":"agent_relay.audit.v1","verdict":"PASS|CHANGES_REQUESTED|BLOCKED",'
        '"summary":"short evidence-based summary","findings":[{"severity":'
        '"blocking|non_blocking","path":"repository-relative path or null",'
        '"issue":"specific defect","required_fix":"specific action or null"}],'
        '"tests_observed":["what the supplied logs and repository prove"],'
        '"criteria_evidence":[{"criterion":"verbatim acceptance criterion",'
        '"status":"SATISFIED|UNSATISFIED|UNKNOWN",'
        '"evidence_refs":["audit-input, manifest, file, test, or log"]}]}. '
        "Include exactly one criteria_evidence item for every acceptance "
        "criterion. A PASS is invalid unless every item is SATISFIED with evidence. "
        "If access limits prevent evidence, return BLOCKED rather than guessing. "
        "Final answer JSON only."
    )


def invoke_codex(
    task_id: str,
    repo: Path,
    task: dict[str, Any],
    audit: dict[str, Any] | None,
    stage: str,
) -> dict[str, Any]:
    preflight_workspace_write(task_id, repo)
    paths = task_paths(task_id)
    final_path = paths["artifacts"] / f"codex-final-iter-{task['iteration']}.txt"
    prefix = paths["logs"] / f"codex-iter-{task['iteration']}"
    prompt = redact_text(codex_prompt(task, stage, audit))
    prompt_path = paths["artifacts"] / f"codex-prompt-iter-{task['iteration']}.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    append_artifact(task_id, prompt_path)

    codex_command = executable_command("codex", "CODEX_BIN")
    isolated_args, isolated_env = codex_isolated_config()
    isolated_args.extend(
        [
            "-c",
            'sandbox_mode="workspace-write"',
            "-c",
            "sandbox_workspace_write.writable_roots=["
            + json.dumps(str(repo.resolve()))
            + "]",
            "-c",
            "sandbox_workspace_write.network_access=false",
        ]
    )
    argv = [
        *codex_command,
        "exec",
        "--cd",
        str(repo),
        "--approve-for-me",
        *isolated_args,
        "-c",
        "features.hooks=false",
        "--ignore-rules",
        "--json",
        "--output-last-message",
        str(final_path),
        prompt,
    ]
    timeout = env_timeout("RELAY_CODEX_TIMEOUT", DEFAULT_CODEX_TIMEOUT)
    result = run_process(
        argv,
        repo,
        prefix,
        timeout,
        env_overrides=isolated_env,
    )
    result["final_message"] = (
        final_path.read_text(encoding="utf-8", errors="replace")
        if final_path.exists()
        else ""
    )
    result["status"] = (
        "completed"
        if result["exit_code"] == 0 and not result["timed_out"]
        else "failed"
    )
    report = paths["artifacts"] / f"codex-result-iter-{task['iteration']}.json"
    write_json(report, result)
    append_artifact(task_id, report)
    if final_path.exists():
        append_artifact(task_id, final_path)
    if result["status"] != "completed":
        raise RelayError(
            "CODEX_FAILED",
            f"Codex exited {result['exit_code']} (timeout={result['timed_out']})",
        )
    return result


def extract_json_object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text.strip())
    except json.JSONDecodeError as error:
        raise RelayError(
            "DSH_INVALID_AUDIT",
            f"DSH final output must be exactly one JSON object: {error}",
        ) from error
    if not isinstance(value, dict):
        raise RelayError("DSH_INVALID_AUDIT", "DSH final output must be a JSON object")
    return value


def validate_audit(value: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "schema",
        "verdict",
        "summary",
        "findings",
        "tests_observed",
        "criteria_evidence",
    }
    unknown = set(value) - allowed
    if unknown:
        raise RelayError(
            "DSH_INVALID_AUDIT", f"Unknown audit fields: {sorted(unknown)}"
        )
    if value.get("schema") != "agent_relay.audit.v1":
        raise RelayError("DSH_INVALID_AUDIT", "Unexpected audit schema")
    verdict = str(value.get("verdict", "")).upper()
    if verdict not in {"PASS", "CHANGES_REQUESTED", "BLOCKED"}:
        raise RelayError("DSH_INVALID_AUDIT", f"Unexpected verdict: {verdict}")
    findings = value.get("findings")
    if not isinstance(findings, list):
        raise RelayError("DSH_INVALID_AUDIT", "findings must be an array")
    for finding in findings:
        if not isinstance(finding, dict):
            raise RelayError("DSH_INVALID_AUDIT", "each finding must be an object")
        if finding.get("severity") not in {"blocking", "non_blocking"}:
            raise RelayError("DSH_INVALID_AUDIT", "invalid finding severity")
        if not str(finding.get("issue") or "").strip():
            raise RelayError("DSH_INVALID_AUDIT", "finding issue is required")
        if not str(finding.get("required_fix") or "").strip():
            raise RelayError("DSH_INVALID_AUDIT", "finding required_fix is required")
    if verdict == "PASS" and any(
        finding.get("severity") == "blocking" for finding in findings
    ):
        raise RelayError(
            "DSH_INVALID_AUDIT", "PASS cannot contain blocking findings"
        )
    if not str(value.get("summary") or "").strip():
        raise RelayError("DSH_INVALID_AUDIT", "summary is required")
    tests_observed = value.get("tests_observed")
    if (
        not isinstance(tests_observed, list)
        or not tests_observed
        or any(not isinstance(item, str) or not item.strip() for item in tests_observed)
    ):
        raise RelayError("DSH_INVALID_AUDIT", "tests_observed must be non-empty strings")
    criteria_evidence = value.get("criteria_evidence")
    if not isinstance(criteria_evidence, list):
        raise RelayError("DSH_INVALID_AUDIT", "criteria_evidence must be an array")
    for entry in criteria_evidence:
        if not isinstance(entry, dict) or not str(entry.get("criterion") or "").strip():
            raise RelayError("DSH_INVALID_AUDIT", "invalid criteria evidence item")
        if entry.get("status") not in {"SATISFIED", "UNSATISFIED", "UNKNOWN"}:
            raise RelayError("DSH_INVALID_AUDIT", "invalid criteria evidence status")
        refs = entry.get("evidence_refs")
        if (
            not isinstance(refs, list)
            or not refs
            or any(not isinstance(ref, str) or not ref.strip() for ref in refs)
        ):
            raise RelayError("DSH_INVALID_AUDIT", "criteria evidence refs are required")
    value["verdict"] = verdict
    return value


def parse_ndjson(stdout: str) -> tuple[list[dict[str, Any]], int]:
    events: list[dict[str, Any]] = []
    parse_errors = 0
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            parse_errors += 1
            continue
        if isinstance(value, dict):
            events.append(value)
        else:
            parse_errors += 1
    return events, parse_errors


def quality_gate(
    task: dict[str, Any],
    test_result: dict[str, Any],
    dsh_process: dict[str, Any],
    events: list[dict[str, Any]],
    parse_errors: int,
    audit: dict[str, Any],
) -> dict[str, Any]:
    finals = [event for event in events if event.get("type") == "final"]
    turn_ends = [
        event for event in events
        if event.get("type") == "status" and event.get("phase") == "turn_end"
    ]
    turn_end_reason = turn_ends[-1].get("reason") if turn_ends else None
    blocking = [
        finding for finding in audit.get("findings") or []
        if finding.get("severity") == "blocking"
    ]
    provided = {
        str(entry.get("criterion") or "").strip(): entry
        for entry in audit.get("criteria_evidence") or []
    }
    criterion_texts = [
        str(entry.get("criterion") or "").strip()
        for entry in audit.get("criteria_evidence") or []
    ]
    duplicate_criteria = len(criterion_texts) != len(set(criterion_texts))
    expected_criteria = {item.strip() for item in task["acceptance_criteria"]}
    extra_criteria = sorted(set(criterion_texts) - expected_criteria)
    missing = [
        criterion for criterion in task["acceptance_criteria"]
        if criterion.strip() not in provided
    ]
    unsatisfied = [
        criterion for criterion in task["acceptance_criteria"]
        if criterion.strip() in provided
        and (
            provided[criterion.strip()].get("status") != "SATISFIED"
            or not provided[criterion.strip()].get("evidence_refs")
        )
    ]
    checks = {
        "test_exit_zero": test_result.get("exit_code") == 0,
        "test_not_timed_out": not bool(test_result.get("timed_out")),
        "dsh_exit_zero": dsh_process.get("exit_code") == 0,
        "dsh_audit_schema_valid": audit.get("schema") == "agent_relay.audit.v1",
        "dsh_final_unique": len(finals) == 1,
        "dsh_session_present": bool(audit.get("session_id")),
        "dsh_turn_end_completed": (
            len(turn_ends) == 1
            and isinstance(turn_end_reason, dict)
            and turn_end_reason.get("kind") == "completed"
        ),
        "ndjson_no_parse_errors": parse_errors == 0,
        "dsh_verdict_pass": audit.get("verdict") == "PASS",
        "no_blocking_findings": not blocking,
        "all_criteria_evidenced": (
            not missing
            and not unsatisfied
            and not duplicate_criteria
            and not extra_criteria
        ),
        "audit_snapshot_complete": bool(audit.get("audit_complete")),
        "non_empty_change": (
            int(audit.get("changed_file_count") or 0) > 0
            or bool(audit.get("allow_noop"))
        ),
        "artifact_retention_ok": bool(audit.get("artifact_retention_ok")),
        "worktree_head_pinned": bool(audit.get("head_pinned")),
        "worktree_stash_empty": int(audit.get("stash_entries") or 0) == 0,
        "git_control_unchanged": bool(audit.get("git_control_unchanged")),
        "tests_observed_linked": any(
            any(token in item.lower() for token in ("test", "log", "artifact"))
            for item in audit.get("tests_observed") or []
        ),
    }
    return {
        "schema": "agent_relay.quality_gate.v1",
        "task_id": task["task_id"],
        "status": "PASS" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        "missing_criteria": missing,
        "unsatisfied_criteria": unsatisfied,
        "duplicate_criteria": duplicate_criteria,
        "extra_criteria": extra_criteria,
        "final_event_count": len(finals),
        "turn_end_count": len(turn_ends),
        "turn_end_reason": turn_end_reason,
        "ndjson_parse_errors": parse_errors,
        "blocking_findings": len(blocking),
        "evaluated_at": utc_now(),
    }


def _dsh_safe_task(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": task["task_id"],
        "objective": redact_dsh_paths(str(task.get("objective") or "")),
        "project": redact_dsh_paths(str(task.get("project") or "")),
        "constraints": [
            redact_dsh_paths(item)
            for item in task.get("constraints") or []
            if not item.startswith("test_command=")
        ],
        "acceptance_criteria": [
            redact_dsh_paths(item)
            for item in task.get("acceptance_criteria") or []
        ],
        "assigned_agent": task.get("assigned_agent"),
        "status": task.get("status"),
        "iteration": task.get("iteration"),
        "base_commit": task.get("base_commit"),
    }


def stage_dsh_review_inputs(
    task: dict[str, Any],
    repo: Path,
    snapshot: dict[str, Any],
    test_result: dict[str, Any],
) -> tuple[dict[str, Any], Path, Path]:
    """Copy a sanitized review bundle into the disposable checkout."""

    iteration = int(task.get("iteration") or 0)
    stage_dir = repo / ".git" / "relay-audit" / f"iter-{iteration}"
    stage_dir.mkdir(parents=True, exist_ok=True)

    source_manifest = Path(snapshot["file_manifest_ref"])
    manifest = json.loads(source_manifest.read_text(encoding="utf-8"))
    manifest["repository"] = "."
    manifest = redact_structure(manifest)
    manifest_path = stage_dir / "FILE_MANIFEST.json"
    write_json(manifest_path, manifest)

    source_patch = Path(snapshot["patch_ref"])
    patch_path = stage_dir / "patch.diff"
    shutil.copyfile(source_patch, patch_path)

    safe_test = {
        key: test_result.get(key)
        for key in (
            "command",
            "pid",
            "exit_code",
            "timed_out",
            "elapsed_seconds",
            "passed",
        )
    }
    safe_test["artifact_refs"] = [
        Path(item).name for item in test_result.get("artifact_refs") or []
    ]
    for key in ("stdout_log", "stderr_log"):
        value = test_result.get(key)
        if not value:
            continue
        source = Path(value)
        if not source.exists():
            continue
        destination = stage_dir / source.name
        shutil.copyfile(source, destination)
        safe_test[f"{key}_ref"] = destination.relative_to(repo).as_posix()

    safe_snapshot = {
        key: value
        for key, value in snapshot.items()
        if key not in {"file_manifest_ref", "patch_ref"}
    }
    safe_snapshot["file_manifest_ref"] = "FILE_MANIFEST.json"
    safe_snapshot["patch_ref"] = "patch.diff"
    safe_snapshot["file_manifest_sha256"] = hashlib.sha256(
        manifest_path.read_bytes()
    ).hexdigest()
    safe_snapshot["patch_sha256"] = hashlib.sha256(
        patch_path.read_bytes()
    ).hexdigest()

    audit_input = {
        "schema": "agent_relay.audit_input.v2",
        "task": _dsh_safe_task(task),
        "test_result": safe_test,
        "audit_snapshot": safe_snapshot,
        "scope": {
            "review_root": ".",
            "audit_bundle": stage_dir.relative_to(repo).as_posix(),
            "enforcement": "advisory_only_process_read_only",
            "os_path_sandbox": False,
        },
        "generated_at": utc_now(),
    }
    audit_input = redact_structure(audit_input)
    audit_input_path = stage_dir / "audit-input.json"
    write_json(audit_input_path, audit_input)
    return audit_input, audit_input_path, stage_dir


def invoke_dsh(
    task_id: str,
    repo: Path,
    task: dict[str, Any],
    test_result: dict[str, Any],
) -> dict[str, Any]:
    paths = task_paths(task_id)
    base_commit = task.get("base_commit") or git_audit.repository_state(repo)["head"]
    snapshot = git_audit.build_audit_bundle(
        repo,
        task_id=task_id,
        base_commit=base_commit,
        output_dir=paths["artifacts"],
        max_file_bytes=int(
            os.environ.get(
                "RELAY_MAX_AUDIT_FILE_BYTES",
                str(git_audit.DEFAULT_MAX_FILE_BYTES),
            )
        ),
        expected_git_control_sha256=task.get("git_control_sha256"),
    )
    manifest_path = Path(snapshot["file_manifest_ref"])
    patch_path = Path(snapshot["patch_ref"])
    append_artifact(task_id, manifest_path)
    append_artifact(task_id, patch_path)
    update_task_fields(
        task_id,
        patch_ref=patch_path.resolve().relative_to(ROOT.resolve()).as_posix(),
    )
    audit_input, audit_input_path, dsh_stage_dir = stage_dsh_review_inputs(
        task,
        repo,
        snapshot,
        test_result,
    )
    append_artifact(task_id, audit_input_path)
    scope_report = {
        "schema": "agent_relay.dsh_scope.v1",
        "task_id": task_id,
        "review_root": str(repo.resolve()),
        "review_bundle": str(dsh_stage_dir),
        "input_mode": "relative_paths_inside_disposable_checkout",
        "process_mode": "read-only",
        "os_path_sandbox": False,
        "limitation": (
            "DSH_PERMISSION_MODE=read-only prevents writes but does not enforce "
            "a filesystem read allowlist at the OS level."
        ),
        "checked_at": utc_now(),
    }
    scope_path = paths["artifacts"] / f"dsh-scope-iter-{task['iteration']}.json"
    write_json(scope_path, scope_report)
    append_artifact(task_id, scope_path)

    dsh_value = os.environ.get("DSH_BIN")
    if dsh_value:
        dsh = Path(dsh_value)
    else:
        found = shutil.which("dsh.cmd") or shutil.which("dsh")
        dsh = Path(found) if found else default_dsh_bin()
    patch_value = os.environ.get("DSH_AUTH_PATCH")
    patch = Path(patch_value) if patch_value else ROOT / "dsh_headless_auth.patch.yml"
    if not dsh.exists():
        raise RelayError("DSH_UNAVAILABLE", f"DSH executable not found: {dsh}")
    if not patch.exists():
        raise RelayError("DSH_UNAVAILABLE", f"DSH auth patch not found: {patch}")

    prompt = dsh_prompt(
        audit_input["task"],
        audit_input_path.relative_to(repo),
    )
    prompt = redact_text(prompt)
    prompt_path = paths["artifacts"] / f"dsh-prompt-iter-{task['iteration']}.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    append_artifact(task_id, prompt_path)
    argv = [
        str(dsh),
        "--profile",
        "headless",
        "--patch",
        str(patch),
        "--json",
        "-",
    ]
    prefix = paths["logs"] / f"dsh-audit-iter-{task['iteration']}"
    timeout = env_timeout("RELAY_DSH_TIMEOUT", DEFAULT_DSH_TIMEOUT)
    process = run_process(
        argv,
        repo,
        prefix,
        timeout,
        input_text=prompt,
        env_overrides={
            "DSH_PERMISSION_MODE": "read-only",
            "DSH_RELAY_SCOPE": "relative_review_checkout_only",
        },
    )
    if process["timed_out"]:
        raise RelayError("DSH_TIMEOUT", "DSH audit timed out")
    if process["exit_code"] != 0:
        raise RelayError(
            "DSH_FAILED",
            f"DSH exited {process['exit_code']}: {process['stderr'][-1000:]}",
        )

    events, parse_errors = parse_ndjson(process["stdout"])
    finals = [event for event in events if event.get("type") == "final"]
    if len(finals) != 1:
        raise RelayError(
            "DSH_FINAL_EVENT_INVALID",
            f"Expected exactly one final event, found {len(finals)}",
        )
    final_text = redact_text(next(
        (event.get("text", "") for event in finals),
        "",
    ))
    turn_ends = [
        event for event in events
        if event.get("type") == "status" and event.get("phase") == "turn_end"
    ]
    turn_end = turn_ends[-1].get("reason") if turn_ends else None
    audit = validate_audit(extract_json_object(final_text))
    audit["session_id"] = next(
        (event.get("sessionId") for event in events if event.get("type") == "session"),
        None,
    )
    audit["turn_end"] = turn_end
    audit["event_count"] = len(events)
    audit["parse_errors"] = parse_errors
    audit["final_count"] = len(finals)
    audit["turn_end_count"] = len(turn_ends)
    audit["dsh_exit_code"] = process.get("exit_code")
    audit["dsh_timed_out"] = bool(process.get("timed_out"))
    audit["audit_complete"] = bool(snapshot["audit_complete"])
    audit["changed_file_count"] = len(snapshot["changed_files"])
    audit["deleted_file_count"] = len(snapshot["deleted_files"])
    audit["allow_noop"] = any(
        item == "allow_noop=true" for item in task.get("constraints") or []
    )
    audit["head_pinned"] = bool(snapshot["head_pinned"])
    audit["stash_entries"] = int(snapshot["stash_entries"])
    audit["git_control_unchanged"] = bool(snapshot["git_control_unchanged"])
    audit["audit_omissions"] = snapshot["omissions"]
    audit["ignored_files"] = snapshot.get("ignored_files") or []
    audit["blocking_ignored_files"] = snapshot.get("blocking_ignored_files") or []
    audit["dsh_scope"] = scope_report
    retention = artifact_retention_report(task_id)
    audit["artifact_retention"] = retention
    audit["artifact_retention_ok"] = bool(retention["within_limits"])
    audit["file_manifest_ref"] = snapshot["file_manifest_ref"]
    audit["patch_ref"] = snapshot["patch_ref"]
    audit["raw_final_text"] = final_text
    audit_path = paths["artifacts"] / f"dsh-audit-iter-{task['iteration']}.json"
    write_json(audit_path, audit)
    append_artifact(task_id, audit_path)
    return audit


def write_final_report(task_id: str) -> Path:
    task = get_task(task_id)
    with connect() as connection:
        event_rows = connection.execute(
            "SELECT * FROM events WHERE task_id = ? ORDER BY event_id",
            (task_id,),
        ).fetchall()
    events = [dict(row) for row in event_rows]
    audit_artifacts = [
        item for item in task["artifacts"] if "/dsh-audit-iter-" in item
    ]
    quality_artifacts = [
        item for item in task["artifacts"] if "/quality-gate-iter-" in item
    ]
    verdicts = []
    for item in audit_artifacts:
        path = ROOT / item
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            verdicts.append(
                {
                    "artifact": item,
                    "verdict": data.get("verdict"),
                    "session_id": data.get("session_id"),
                    "summary": data.get("summary"),
                }
            )
    quality: dict[str, Any] = {}
    if quality_artifacts:
        quality_path = ROOT / quality_artifacts[-1]
        if quality_path.exists():
            quality = json.loads(quality_path.read_text(encoding="utf-8"))
    status_flow = " -> ".join(
        [events[0]["to_status"]]
        + [event["to_status"] for event in events[1:]]
    ) if events else task["status"]
    report = f"""# Agent Relay Final Report

## Result

- Task: `{task_id}`
- State: **{task["status"]}**
- Iterations: {task["iteration"]}
- State flow: `{status_flow}`
- Objective: {task["objective"]}
- Source repository: `{task.get("source_repo") or "not recorded"}`
- Worktree: `{task.get("worktree_path") or "not recorded"}`
- Branch: `{task.get("branch_name") or "not recorded"}`
- Base commit: `{task.get("base_commit") or "not recorded"}`
- Worker PID: `{task.get("worker_pid") or "not recorded"}`
- Process status: `{task.get("process_status") or "not recorded"}`
- Hard quality gate: **{task.get("quality_status") or "not evaluated"}**

## Answers

1. Existing tool reused: Codex `exec`; DSH headless CLI. No n8n or complete
   workflow engine was installed.
2. Custom work: a minimal Python/SQLite state machine and auditable file
   protocol. DSH itself was not reimplemented.
3. Codex automatic invocation: **yes**, via `codex exec --json` with a
   workspace-write sandbox and no approvals.
4. DSH automatic invocation: **yes**, via the installed DeepSeek Harness
   `headless` CLI and machine-readable NDJSON.
5. Real Agent handoff completed: **yes**, for every transition listed above;
   raw provider stdout/stderr is retained under `RELAY_MVP/logs/{task_id}/`.
6. Independent review and revision: **{"yes" if len(verdicts) >= 2 else "not exercised" }**
   across {len(verdicts)} DSH audit call(s).
7. Remaining manual operation: configure provider paths/authentication once,
   then invoke the relay. Production changes, merges, publication, and
   irreversible actions remain user-approved.
8. University OS integration path: emit `ExecutionReceipt`/Evidence references
   from completed relay artifacts; do not move task truth into UOS or allow UOS
   to write the engineering repo.

## Hard quality gate

```json
{json.dumps(quality, indent=2, ensure_ascii=False)}
```

## Independent audit trail

```json
{json.dumps(verdicts, indent=2, ensure_ascii=False)}
```

## State events

| Time | From | To | Iteration | Reason |
| --- | --- | --- | --- | --- |
"""
    for event in events:
        reason = event["reason"].replace("|", "\\|").replace("\n", " ")
        report += (
            f"| {event['created_at']} | {event['from_status'] or '-'} | "
            f"{event['to_status']} | {event['iteration']} | {reason} |\n"
        )
    report += "\n## Evidence\n\n"
    for item in task["artifacts"]:
        report += f"- `{item}`\n"
    report += (
        "\n## Safety boundary\n\n"
        "Codex was the only code modifier. DSH ran in read-only headless mode. "
        "Codex ran in a dedicated Git worktree; no merge, push, release, or "
        "University OS production-data mutation was performed. The patch and "
        "complete file manifest are retained as evidence.\n"
    )
    report = redact_text(report)
    output = REPORTS_DIR / f"{task_id}.md"
    output.write_text(report, encoding="utf-8")
    index_path = REPORTS_DIR / "INDEX.jsonl"
    with index_path.open("a", encoding="utf-8") as index:
        index.write(
            json.dumps(
                {
                    "task_id": task_id,
                    "status": task["status"],
                    "report": output.name,
                    "quality_status": task.get("quality_status"),
                    "written_at": utc_now(),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    append_artifact(task_id, output)
    return output


def save_quality_gate(task_id: str, gate: dict[str, Any]) -> Path:
    task = get_task(task_id)
    path = task_paths(task_id)["artifacts"] / f"quality-gate-iter-{task['iteration']}.json"
    write_json(path, gate)
    append_artifact(task_id, path)
    update_task_fields(task_id, quality_status=gate["status"])
    return path


def export_receipt(task_id: str) -> Path:
    task = get_task(task_id)
    if task["status"] not in TERMINAL_STATES:
        raise RelayError(
            "RECEIPT_REQUIRES_TERMINAL_TASK",
            f"Cannot export a Receipt while task is {task['status']}",
        )
    artifacts = task.get("artifacts") or []
    audit_paths = sorted(item for item in artifacts if "/dsh-audit-iter-" in item)
    test_paths = sorted(item for item in artifacts if "/test-result-iter-" in item)
    gate_paths = sorted(item for item in artifacts if "/quality-gate-iter-" in item)
    audit: dict[str, Any] = {}
    test_result: dict[str, Any] = {}
    gate: dict[str, Any] = {}
    if audit_paths and (ROOT / audit_paths[-1]).exists():
        audit = json.loads((ROOT / audit_paths[-1]).read_text(encoding="utf-8"))
    if test_paths and (ROOT / test_paths[-1]).exists():
        test_result = json.loads((ROOT / test_paths[-1]).read_text(encoding="utf-8"))
    if gate_paths and (ROOT / gate_paths[-1]).exists():
        gate = json.loads((ROOT / gate_paths[-1]).read_text(encoding="utf-8"))
    repository_ref = task.get("source_repo") or ""
    if task.get("source_repo"):
        try:
            state = git_audit.repository_state(Path(task["source_repo"]))
            repository_ref = state.get("remote") or str(task["source_repo"])
        except Exception:
            pass
    resulting_commit = None
    if task.get("worktree_path") and Path(task["worktree_path"]).exists():
        try:
            worktree_head = git_audit.text(
                git_audit.run_git(
                    Path(task["worktree_path"]), ["rev-parse", "HEAD"]
                ).stdout
            )
            resulting_commit = (
                worktree_head
                if worktree_head != task.get("base_commit")
                else None
            )
        except Exception:
            pass
    patch_sha = None
    if task.get("patch_ref") and (ROOT / task["patch_ref"]).exists():
        patch_sha = hashlib.sha256(
            (ROOT / task["patch_ref"]).read_bytes()
        ).hexdigest()
    audit_sha = None
    if audit_paths and (ROOT / audit_paths[-1]).exists():
        audit_sha = hashlib.sha256(
            (ROOT / audit_paths[-1]).read_bytes()
        ).hexdigest()
    with connect() as connection:
        last_event = connection.execute(
            "SELECT reason FROM events WHERE task_id = ? ORDER BY event_id DESC LIMIT 1",
            (task_id,),
        ).fetchone()
    reason = last_event["reason"] if last_event else ""
    idempotency_material = "|".join(
        [
            "agent_relay.receipt.v1",
            task_id,
            str(task.get("base_commit") or ""),
            str(resulting_commit or ""),
            str(patch_sha or ""),
            json.dumps(test_result.get("command") or []),
            str(test_result.get("exit_code")),
            str((audit.get("verdict") or "")),
            str(task.get("status") or ""),
            str(task.get("process_exit_code")),
            str((gate.get("status") or "")),
        ]
    )
    idempotency_key = hashlib.sha256(
        idempotency_material.encode("utf-8")
    ).hexdigest()

    def provider_version(name: str, env_name: str) -> str | None:
        try:
            command = [str(executable(name, env_name)), "--version"]
            result = subprocess.run(
                command,
                cwd=tempfile.gettempdir(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
                shell=False,
            )
            return (result.stdout or result.stderr).strip().splitlines()[0] or None
        except Exception:
            return None

    receipt = {
        "schema": "agent_relay.receipt.v1",
        "schema_version": 1,
        "receipt_id": f"receipt_{idempotency_key[:16]}",
        "created_at": utc_now(),
        "task_id": task_id,
        "objective": task["objective"],
        "uos_task_ref": None,
        "repo": {
            "path": task.get("source_repo"),
            "branch": task.get("branch_name"),
            "base_commit": task.get("base_commit"),
            "head_commit": resulting_commit,
            "worktree_dirty": resulting_commit is None,
        },
        "diff_sha256": patch_sha,
        "iterations": task["iteration"],
        "repository_ref": repository_ref,
        "base_commit": task.get("base_commit"),
        "resulting_commit": resulting_commit,
        "patch_ref": task.get("patch_ref"),
        "test_result": {
            "command": test_result.get("command"),
            "exit_code": test_result.get("exit_code"),
            "timed_out": test_result.get("timed_out"),
            "passed": test_result.get("passed"),
            "artifact_refs": test_paths,
        },
        "dsh_verdict": {
            "verdict": audit.get("verdict"),
            "session_id": audit.get("session_id"),
            "summary": audit.get("summary"),
            "artifact_refs": audit_paths,
        },
        "quality_status": {
            "status": gate.get("status") or task.get("quality_status"),
            "checks": gate.get("checks") or {},
            "artifact_refs": gate_paths,
        },
        "status": task["status"],
        "process_exit_code": task.get("process_exit_code"),
        "reason": reason,
        "producer": {
            "relay_version": "0.2.0",
            "codex_version": provider_version("codex", "CODEX_BIN"),
            "dsh_version": provider_version("dsh.cmd", "DSH_BIN"),
        },
        "artifact_refs": list(dict.fromkeys(artifacts)),
        "timestamp": utc_now(),
        "idempotency_key": idempotency_key,
    }
    path = task_paths(task_id)["artifacts"] / "agent_relay.receipt.v1.json"
    created, materialized = write_json_if_absent(path, receipt)
    if not created and materialized.get("idempotency_key") != idempotency_key:
        raise RelayError(
            "RECEIPT_CONFLICT",
            "Existing Receipt differs for the same terminal task",
        )
    append_artifact(task_id, path)
    update_task_fields(
        task_id,
        receipt_ref=path.resolve().relative_to(ROOT.resolve()).as_posix(),
    )
    return path


def _test_command(task: dict[str, Any]) -> list[str]:
    for constraint in task["constraints"]:
        if constraint.startswith("test_command="):
            value = json.loads(constraint.split("=", 1)[1])
            if isinstance(value, list) and value:
                return value
    raise RelayError("INVALID_TASK", "test_command constraint is missing")


def run_task(
    task_id: str,
    repo: Path,
    max_revisions: int,
    *,
    allow_dirty_base: bool = False,
) -> dict[str, Any]:
    task = get_task(task_id)
    if task["status"] != "QUEUED":
        raise RelayError("TASK_NOT_QUEUED", f"Task must be QUEUED, current={task['status']}")
    if not task.get("source_repo"):
        update_task_fields(task_id, source_repo=str(Path(repo).resolve()))
        task = get_task(task_id)
    if Path(repo).resolve() != Path(task["source_repo"]).resolve():
        raise RelayError("REPO_MISMATCH", "Repository differs from task source_repo")
    if not task.get("worktree_path"):
        prepare_worktree(
            task_id, Path(task["source_repo"]), allow_dirty_base=allow_dirty_base
        )
        task = get_task(task_id)
    worktree = Path(task["worktree_path"])
    test_command = _test_command(task)
    gate: dict[str, Any] = {}
    final_status: str | None = None
    final_reason = ""
    try:
        update_task_fields(
            task_id,
            worker_pid=os.getpid(),
            worker_started_at=utc_now(),
            worker_finished_at=None,
            process_status="RUNNING",
            process_exit_code=None,
            last_heartbeat_at=utc_now(),
        )
        set_repo_lock_pid(task_id, os.getpid())
        transition(task_id, "PLANNING", "Relay selected Codex as implementer")
        record_heartbeat(task_id)
        plan = {
            "schema": "agent_relay.plan.v2",
            "implementer": "codex",
            "reviewer": "dsh",
            "source_repo": task["source_repo"],
            "worktree": str(worktree),
            "branch": task["branch_name"],
            "base_commit": task["base_commit"],
            "test_command": test_command,
            "max_revisions": max_revisions,
            "created_at": utc_now(),
        }
        plan_path = task_paths(task_id)["artifacts"] / "plan.json"
        write_json(plan_path, plan)
        append_artifact(task_id, plan_path)
        transition(task_id, "IMPLEMENTING", "Initial Codex implementation")
        record_heartbeat(task_id)
        task = get_task(task_id)
        invoke_codex(task_id, worktree, task, None, "initial implementation")
        record_heartbeat(task_id)
        verify_source_unchanged(task_id)
        verify_worktree_integrity(task_id)
        transition(task_id, "TESTING", "Run acceptance test command")
        record_heartbeat(task_id)
        test_result = run_tests(task_id, worktree, test_command)
        record_heartbeat(task_id)
        require_test_pass(test_result)
        transition(
            task_id, "REVIEWING",
            "Hand artifact and test evidence to read-only DSH reviewer",
        )
        record_heartbeat(task_id)
        task = get_task(task_id)
        audit = invoke_dsh(task_id, worktree, task, test_result)
        record_heartbeat(task_id)
        gate = quality_gate(
            task,
            test_result,
            {"exit_code": audit.get("dsh_exit_code"), "timed_out": audit.get("dsh_timed_out")},
            [
                {"type": "final", "text": audit.get("raw_final_text", "")},
                {"type": "status", "phase": "turn_end", "reason": audit.get("turn_end")},
            ],
            int(audit.get("parse_errors") or 0),
            audit,
        )
        save_quality_gate(task_id, gate)
        revision_rounds = 0
        while audit["verdict"] == "CHANGES_REQUESTED":
            if revision_rounds >= max_revisions:
                raise RelayError(
                    "REVISION_LIMIT",
                    f"Review still requests changes after {revision_rounds} revisions",
                )
            revision_rounds += 1
            transition(task_id, "REVISION_REQUESTED", f"DSH requested revision {revision_rounds}")
            transition(task_id, "IMPLEMENTING", f"Codex revision {revision_rounds}")
            record_heartbeat(task_id)
            task = get_task(task_id)
            invoke_codex(task_id, worktree, task, audit, f"revision {revision_rounds}")
            record_heartbeat(task_id)
            verify_source_unchanged(task_id)
            verify_worktree_integrity(task_id)
            transition(task_id, "TESTING", "Re-run acceptance test command")
            record_heartbeat(task_id)
            test_result = run_tests(task_id, worktree, test_command)
            record_heartbeat(task_id)
            require_test_pass(test_result)
            transition(task_id, "REVIEWING", "Independent DSH re-review")
            record_heartbeat(task_id)
            task = get_task(task_id)
            audit = invoke_dsh(task_id, worktree, task, test_result)
            record_heartbeat(task_id)
            gate = quality_gate(
                task,
                test_result,
                {"exit_code": audit.get("dsh_exit_code"), "timed_out": audit.get("dsh_timed_out")},
                [
                    {"type": "final", "text": audit.get("raw_final_text", "")},
                    {"type": "status", "phase": "turn_end", "reason": audit.get("turn_end")},
                ],
                int(audit.get("parse_errors") or 0),
                audit,
            )
            save_quality_gate(task_id, gate)
        if audit["verdict"] == "PASS" and gate.get("status") == "PASS":
            verify_source_unchanged(task_id)
            verify_worktree_integrity(task_id)
            final_status = "PASSED"
            final_reason = "DSH review and hard quality gate passed"
        elif audit["verdict"] == "BLOCKED":
            final_status = "BLOCKED"
            final_reason = "DSH reported blocked"
        elif audit["verdict"] == "PASS":
            final_status = "BLOCKED"
            final_reason = "Hard quality gate rejected DSH PASS"
        else:
            final_status = "FAILED"
            final_reason = "DSH rejected final review"
    except RelayError as error:
        if error.category == "REVISION_LIMIT":
            final_status = "NEEDS_USER"
        elif error.category.startswith(
            ("DSH", "QUALITY", "PROVIDER", "AUDIT", "WORKSPACE")
        ):
            final_status = "BLOCKED"
        else:
            final_status = "FAILED"
        final_reason = f"{error.category}: {error}"
    except Exception as error:  # noqa: BLE001 - worker must fail closed
        final_status = "FAILED"
        final_reason = f"INTERNAL_ERROR: {type(error).__name__}: {error}"
    finally:
        release_repo_lock(task_id)

    current = get_task(task_id)
    if current["status"] not in TERMINAL_STATES:
        if final_status is None:
            final_status = "FAILED"
            final_reason = "Relay ended without a terminal outcome"
        transition(task_id, final_status, final_reason)
    current = get_task(task_id)
    exit_code = status_exit_code(current["status"])
    update_task_fields(
        task_id,
        process_status="EXITED",
        process_exit_code=exit_code,
        worker_finished_at=utc_now(),
        last_heartbeat_at=utc_now(),
    )
    finalization_errors: list[str] = []
    receipt_path: Path | None = None
    report_path: Path | None = None
    try:
        receipt_path = export_receipt(task_id)
    except Exception as error:  # noqa: BLE001
        finalization_errors.append(
            f"RECEIPT_FINALIZATION_FAILED: {type(error).__name__}: {error}"
        )
    try:
        report_path = write_final_report(task_id)
    except Exception as error:  # noqa: BLE001
        finalization_errors.append(
            f"REPORT_FINALIZATION_FAILED: {type(error).__name__}: {error}"
        )
    if finalization_errors:
        error_path = (
            task_paths(task_id)["artifacts"] / "terminal-finalization-error.json"
        )
        write_json(
            error_path,
            {
                "schema": "agent_relay.terminal_finalization_error.v1",
                "task_id": task_id,
                "status": current["status"],
                "process_exit_code": exit_code,
                "errors": finalization_errors,
                "created_at": utc_now(),
            },
        )
        append_artifact(task_id, error_path)
    return get_task(task_id) | {
        "report": str(report_path) if report_path else None,
        "receipt": str(receipt_path) if receipt_path else None,
        "finalization_errors": finalization_errors,
    }


def start_task(
    task_id: str,
    *,
    repo: Path | None,
    background: bool,
    allow_dirty_base: bool,
    max_revisions: int,
) -> dict[str, Any]:
    task = get_task(task_id)
    if task["status"] != "QUEUED":
        raise RelayError("TASK_NOT_QUEUED", f"Task must be QUEUED, current={task['status']}")
    if (
        repo is not None
        and task.get("source_repo")
        and repo.resolve() != Path(task["source_repo"]).resolve()
    ):
        raise RelayError(
            "REPO_MISMATCH",
            "start --repo differs from the repository recorded at task creation",
        )
    if repo is not None and not task.get("source_repo"):
        update_task_fields(task_id, source_repo=str(repo.resolve()))
        task = get_task(task_id)
    if not task.get("source_repo"):
        raise RelayError("SOURCE_REPO_MISSING", "start requires --repo")
    if not task.get("worktree_path"):
        prepare_worktree(
            task_id, Path(task["source_repo"]), allow_dirty_base=allow_dirty_base
        )
        task = get_task(task_id)
    if not background:
        return run_task(
            task_id,
            Path(task["source_repo"]),
            max_revisions,
            allow_dirty_base=allow_dirty_base,
        )
    paths = task_paths(task_id)
    stdout_path = paths["logs"] / "worker.stdout.log"
    stderr_path = paths["logs"] / "worker.stderr.log"
    meta_path = paths["logs"] / "worker-launch.json"
    command = [
        str(background_python()), "-X", "utf8", str(Path(__file__).resolve()),
        "_worker", "--task-id", task_id, "--max-revisions", str(max_revisions),
    ]
    stdout_handle = stdout_path.open("w", encoding="utf-8")
    stderr_handle = stderr_path.open("w", encoding="utf-8")
    try:
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=stdout_handle,
            stderr=stderr_handle,
            shell=False,
            close_fds=True,
            creationflags=creationflags,
            start_new_session=os.name != "nt",
        )
    except Exception as error:
        release_repo_lock(task_id)
        transition(task_id, "BLOCKED", f"BACKGROUND_START_FAILED: {error}")
        raise RelayError("BACKGROUND_START_FAILED", str(error)) from error
    finally:
        stdout_handle.close()
        stderr_handle.close()
    update_task_fields(
        task_id,
        worker_pid=process.pid,
        worker_started_at=utc_now(),
        worker_finished_at=None,
        worker_log=str(stderr_path),
        process_status="STARTING",
        process_exit_code=None,
        last_heartbeat_at=utc_now(),
    )
    set_repo_lock_pid(task_id, process.pid)
    meta = {
        "schema": "agent_relay.background_launch.v1",
        "task_id": task_id,
        "pid": process.pid,
        "started_at": utc_now(),
        "command": command,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
    write_json(meta_path, meta)
    append_artifact(task_id, meta_path)
    return {
        "task_id": task_id,
        "status": "BACKGROUND_STARTED",
        "pid": process.pid,
        "log": str(stdout_path),
    }


def background_python() -> Path:
    if os.name == "nt":
        candidate = Path(sys.executable).with_name("pythonw.exe")
        if candidate.exists():
            return candidate
    return Path(sys.executable)


def worker_entry(task_id: str, max_revisions: int) -> int:
    task = get_task(task_id)
    paths = task_paths(task_id)
    exit_code = 0
    exit_record: dict[str, Any] = {
        "schema": "agent_relay.worker_exit.v1",
        "task_id": task_id,
        "pid": os.getpid(),
        "started_at": utc_now(),
        "exit_code": exit_code,
    }
    try:
        result = run_task(task_id, Path(task["source_repo"]), max_revisions)
        exit_code = status_exit_code(result["status"])
        if result.get("process_exit_code") != exit_code:
            raise RelayError(
                "EXIT_CODE_MISMATCH",
                "run_task status and process_exit_code disagree",
            )
        exit_record["exit_code"] = exit_code
        exit_record["result"] = result
    except Exception as error:  # noqa: BLE001
        current = get_task(task_id)
        if current["status"] not in TERMINAL_STATES:
            try:
                transition(task_id, "FAILED", f"WORKER_CRASH: {error}")
            except RelayError:
                pass
        current = get_task(task_id)
        exit_code = status_exit_code(current["status"])
        exit_record["exit_code"] = exit_code
        exit_record["error"] = f"{type(error).__name__}: {error}"
        update_task_fields(
            task_id,
            process_status="EXITED",
            process_exit_code=exit_code,
            worker_finished_at=utc_now(),
        )
    finally:
        release_repo_lock(task_id)
        exit_record["finished_at"] = utc_now()
        path = paths["logs"] / "worker-exit.json"
        write_json(path, exit_record)
        try:
            append_artifact(task_id, path)
        except Exception:
            pass
    return exit_code


def snapshot_mismatch(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    path = task_snapshot_path(task_id)
    if not path.exists():
        return {"mismatch": True, "reason": "task_snapshot_missing"}
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        return {"mismatch": True, "reason": f"snapshot_unreadable:{type(error).__name__}"}
    compared = {
        key: (snapshot.get(key), task.get(key))
        for key in ("status", "iteration", "updated_at", "artifacts")
        if snapshot.get(key) != task.get(key)
    }
    return {"mismatch": bool(compared), "differences": compared}


def recovery_evidence(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    paths = task_paths(task_id)
    logs = []
    for path in sorted(paths["logs"].glob("*.log")):
        try:
            tail = path.read_text(encoding="utf-8", errors="replace")[-4000:]
        except OSError as error:
            tail = f"<unreadable {type(error).__name__}: {error}>"
        logs.append({"path": str(path), "tail": redact_text(tail)})
    combined = "\n".join(item["tail"] for item in logs).lower()
    markers = [
        phrase for phrase in (
            "timed out", "timeout", "provider_unavailable", "dsh_unavailable",
            "codex_failed", "access is denied",
        )
        if phrase in combined
    ]
    sessions = []
    for item in task.get("artifacts") or []:
        if "/dsh-audit-iter-" not in item:
            continue
        try:
            value = json.loads((ROOT / item).read_text(encoding="utf-8"))
            if value.get("session_id"):
                sessions.append(value["session_id"])
        except Exception:
            pass
    heartbeat_age = timestamp_age_seconds(task.get("last_heartbeat_at"))
    stale_threshold = env_timeout(
        "RELAY_STALE_HEARTBEAT_SECONDS",
        DEFAULT_STALE_HEARTBEAT_SECONDS,
        maximum=7 * 24 * 3600,
    )
    return {
        "pid": task.get("worker_pid"),
        "pid_alive": process_alive(task.get("worker_pid")),
        "process_status": task.get("process_status"),
        "last_heartbeat_at": task.get("last_heartbeat_at"),
        "heartbeat_age_seconds": heartbeat_age,
        "stale_heartbeat_threshold_seconds": stale_threshold,
        "stale_heartbeat": (
            task["status"] not in TERMINAL_STATES
            and process_alive(task.get("worker_pid"))
            and heartbeat_age is not None
            and heartbeat_age > stale_threshold
        ),
        "log_markers": markers,
        "dsh_sessions": sessions,
        "last_logs": logs[-3:],
    }


def recover_task(task_id: str, *, fix_snapshot: bool = False) -> dict[str, Any]:
    task = get_task(task_id)
    evidence = recovery_evidence(task_id)
    findings: list[dict[str, Any]] = []
    alive = evidence["pid_alive"]
    if task["status"] not in TERMINAL_STATES and not alive:
        findings.append(
            {"kind": "process_exit_or_missing", "detail": f"{task['status']} worker is not alive"}
        )
    if task["status"] in TERMINAL_STATES and alive:
        findings.append(
            {"kind": "terminal_task_has_live_worker", "detail": f"pid {task.get('worker_pid')}"}
        )
    if evidence["log_markers"]:
        findings.append({"kind": "failure_markers_in_logs", "detail": evidence["log_markers"]})
    if evidence["stale_heartbeat"]:
        findings.append(
            {
                "kind": "stale_worker_heartbeat",
                "detail": {
                    "pid": task.get("worker_pid"),
                    "heartbeat_age_seconds": evidence["heartbeat_age_seconds"],
                    "threshold_seconds": evidence[
                        "stale_heartbeat_threshold_seconds"
                    ],
                },
            }
        )
    mismatch = snapshot_mismatch(task_id)
    if mismatch["mismatch"]:
        findings.append({"kind": "snapshot_mismatch", "detail": mismatch})
    if task["status"] == "PASSED" and (
        task.get("quality_status") != "PASS" or not task.get("receipt_ref")
    ):
        findings.append(
            {
                "kind": "legacy_pass_without_hard_gate",
                "detail": "Historical PASS preserved; requires user review.",
            }
        )
    action = "NO_ACTION"
    if task["status"] not in TERMINAL_STATES and not alive:
        path = task_paths(task_id)["artifacts"] / "recovery-report.json"
        report = {
            "schema": "agent_relay.recovery_report.v1",
            "task_id": task_id,
            "status_at_check": task["status"],
            "findings": findings,
            "evidence": evidence,
            "recommended_action": (
                "Inspect retained logs and worktree. This task is not safe to "
                "auto-resume or auto-pass."
            ),
            "checked_at": utc_now(),
        }
        write_json(path, report)
        append_artifact(task_id, path)
        transition(
            task_id, "BLOCKED",
            "RECOVERY_REQUIRED: worker is not alive; manual inspection required",
            path,
        )
        recover_exit_code = status_exit_code("BLOCKED")
        update_task_fields(
            task_id,
            process_status="EXITED",
            process_exit_code=recover_exit_code,
            worker_finished_at=utc_now(),
            last_heartbeat_at=utc_now(),
        )
        action = "MARKED_BLOCKED"
    if mismatch["mismatch"] and fix_snapshot:
        snapshot_task(task_id)
        action = (
            "MARKED_BLOCKED_AND_SNAPSHOT_REPAIRED"
            if action == "MARKED_BLOCKED"
            else "SNAPSHOT_REPAIRED"
        )
    receipt_path = None
    report_path = None
    if action.startswith("MARKED_BLOCKED"):
        receipt_path = export_receipt(task_id)
        report_path = write_final_report(task_id)
    with connect() as connection:
        connection.execute(
            "INSERT INTO recovery_checks(task_id, findings_json, action, created_at) "
            "VALUES (?, ?, ?, ?)",
            (task_id, json.dumps(findings, ensure_ascii=False), action, utc_now()),
        )
        if not alive:
            connection.execute(
                "UPDATE repo_locks SET released_at = ? "
                "WHERE task_id = ? AND released_at IS NULL",
                (utc_now(), task_id),
            )
    return {
        "task_id": task_id,
        "previous_status": task["status"],
        "current_status": get_task(task_id)["status"],
        "action": action,
        "findings": findings,
        "snapshot_repair_requested": fix_snapshot,
        "snapshot_mismatch_after": snapshot_mismatch(task_id),
        "receipt": str(receipt_path) if receipt_path else None,
        "report": str(report_path) if report_path else None,
    }


def cancel_task(task_id: str) -> dict[str, Any]:
    task = get_task(task_id)
    if task["status"] in TERMINAL_STATES:
        raise RelayError("TERMINAL_TASK", f"Task {task_id} is already terminal")
    pid = task.get("worker_pid")
    if not pid or not process_alive(pid):
        recovered = recover_task(task_id, fix_snapshot=True)
        return recovered | {"cancellation": "WORKER_NOT_RUNNING"}
    if int(pid) == os.getpid():
        raise RelayError(
            "CANCEL_SELF_REFUSED",
            "Refusing to cancel the Relay process that is performing cancellation",
        )
    termination = kill_process_tree(int(pid))
    for _ in range(30):
        if not process_alive(int(pid)):
            break
        time.sleep(0.1)
    if process_alive(int(pid)):
        raise RelayError(
            "WORKER_CANCEL_FAILED",
            f"Worker pid {pid} is still alive after cancellation",
        )
    path = task_paths(task_id)["artifacts"] / "cancellation.json"
    report = {
        "schema": "agent_relay.cancellation.v1",
        "task_id": task_id,
        "status_at_cancel": task["status"],
        "worker_pid": pid,
        "termination": termination,
        "cancelled_at": utc_now(),
    }
    write_json(path, report)
    append_artifact(task_id, path)
    transition(task_id, "BLOCKED", "CANCELLED: worker terminated by user", path)
    exit_code = status_exit_code("BLOCKED")
    update_task_fields(
        task_id,
        process_status="EXITED",
        process_exit_code=exit_code,
        worker_finished_at=utc_now(),
        last_heartbeat_at=utc_now(),
    )
    release_repo_lock(task_id)
    receipt_path = export_receipt(task_id)
    report_path = write_final_report(task_id)
    return {
        "task_id": task_id,
        "previous_status": task["status"],
        "current_status": get_task(task_id)["status"],
        "process_exit_code": exit_code,
        "receipt": str(receipt_path),
        "report": str(report_path),
        "termination": termination,
    }


def command_create(args: argparse.Namespace) -> None:
    task = create_task(
        objective=args.objective,
        project=args.project,
        constraints=parse_csv(args.constraint),
        acceptance_criteria=parse_csv(args.acceptance),
        test_command=args.test,
        source_repo=str(Path(args.repo).resolve()) if args.repo else "",
    )
    print(json.dumps(task, indent=2, ensure_ascii=False))


def command_run(args: argparse.Namespace) -> int:
    result = start_task(
        args.task_id,
        repo=Path(args.repo),
        background=False,
        allow_dirty_base=args.allow_dirty_base,
        max_revisions=args.max_revisions,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return status_exit_code(result["status"])


def command_start(args: argparse.Namespace) -> int:
    result = start_task(
        args.task_id,
        repo=Path(args.repo) if args.repo else None,
        background=args.background,
        allow_dirty_base=args.allow_dirty_base,
        max_revisions=args.max_revisions,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result.get("status") == "BACKGROUND_STARTED":
        return 0
    return status_exit_code(result["status"])


def command_status(args: argparse.Namespace) -> None:
    task = get_task(args.task_id)
    with connect() as connection:
        events = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM events WHERE task_id = ? ORDER BY event_id",
                (args.task_id,),
            ).fetchall()
        ]
    print(
        json.dumps(
            {
                "task": task,
                "process_alive": process_alive(task.get("worker_pid")),
                "snapshot": snapshot_mismatch(args.task_id),
                "report_ready": (REPORTS_DIR / f"{args.task_id}.md").exists(),
                "receipt_ready": bool(
                    task.get("receipt_ref")
                    and (ROOT / task["receipt_ref"]).exists()
                ),
                "events": events,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def command_logs(args: argparse.Namespace) -> None:
    get_task(args.task_id)
    paths = task_paths(args.task_id)
    files = sorted(paths["logs"].glob("*.log"), key=lambda p: p.stat().st_mtime)
    for path in files:
        print(f"===== {path.name} =====")
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[
            -args.tail :
        ]:
            print(line)
    print(json.dumps({"task_id": args.task_id, "log_files": [str(p) for p in files]}))


def command_report(args: argparse.Namespace) -> None:
    task = get_task(args.task_id)
    if task["status"] not in TERMINAL_STATES:
        raise RelayError("REPORT_NOT_READY", f"Task is still {task['status']}")
    path = REPORTS_DIR / f"{args.task_id}.md"
    if not path.exists():
        raise RelayError("REPORT_MISSING", f"Report missing: {path}")
    print(path.read_text(encoding="utf-8"))


def command_recover(args: argparse.Namespace) -> None:
    if args.task_id:
        task_ids = [args.task_id]
    else:
        with connect() as connection:
            task_ids = [
                row["task_id"]
                for row in connection.execute(
                    "SELECT task_id FROM tasks ORDER BY created_at"
                ).fetchall()
            ]
    print(
        json.dumps(
            [
                recover_task(task_id, fix_snapshot=args.fix)
                for task_id in task_ids
            ],
            indent=2,
            ensure_ascii=False,
        )
    )


def command_cancel(args: argparse.Namespace) -> None:
    print(json.dumps(cancel_task(args.task_id), indent=2, ensure_ascii=False))


def command_export_receipt(args: argparse.Namespace) -> None:
    path = export_receipt(args.task_id)
    print(
        json.dumps(
            {"status": "ok", "receipt": str(path)},
            indent=2,
            ensure_ascii=False,
        )
    )


def command_worker(args: argparse.Namespace) -> int:
    return worker_entry(args.task_id, args.max_revisions)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name in ("create", "submit"):
        create = subparsers.add_parser(name, help="Create a relay task")
        create.add_argument("--objective", required=True)
        create.add_argument("--project", default="temporary-e2e")
        create.add_argument("--repo", default="")
        create.add_argument("--constraint", action="append", default=[])
        create.add_argument("--acceptance", action="append", required=True)
        create.add_argument("--test", nargs=argparse.REMAINDER, required=True)
        create.set_defaults(func=command_create)

    run = subparsers.add_parser("run", help="Execute a queued relay task")
    run.add_argument("--task-id", required=True)
    run.add_argument("--repo", required=True)
    run.add_argument("--max-revisions", type=int, default=DEFAULT_MAX_REVISIONS)
    run.add_argument("--allow-dirty-base", action="store_true")
    run.set_defaults(func=command_run)

    start = subparsers.add_parser("start", help="Start a relay task")
    start.add_argument("--task-id", required=True)
    start.add_argument("--repo", default="")
    start.add_argument("--background", action="store_true")
    start.add_argument("--max-revisions", type=int, default=DEFAULT_MAX_REVISIONS)
    start.add_argument("--allow-dirty-base", action="store_true")
    start.set_defaults(func=command_start)

    status = subparsers.add_parser("status", help="Show task and event ledger")
    status.add_argument("--task-id", required=True)
    status.set_defaults(func=command_status)

    logs = subparsers.add_parser("logs", help="Show task logs")
    logs.add_argument("--task-id", required=True)
    logs.add_argument("--tail", type=int, default=200)
    logs.set_defaults(func=command_logs)

    report = subparsers.add_parser("report", help="Show the final task report")
    report.add_argument("--task-id", required=True)
    report.set_defaults(func=command_report)

    recover = subparsers.add_parser("recover", help="Inspect interrupted tasks")
    recover.add_argument("--task-id", default="")
    recover.add_argument(
        "--fix",
        action="store_true",
        help="Rewrite stale task snapshots from SQLite without changing task truth",
    )
    recover.set_defaults(func=command_recover)

    cancel = subparsers.add_parser("cancel", help="Cancel a running Relay worker")
    cancel.add_argument("--task-id", required=True)
    cancel.set_defaults(func=command_cancel)

    receipt = subparsers.add_parser(
        "export-receipt",
        help="Idempotently materialize a terminal task Receipt",
    )
    receipt.add_argument("--task-id", required=True)
    receipt.set_defaults(func=command_export_receipt)

    worker = subparsers.add_parser("_worker", help=argparse.SUPPRESS)
    worker.add_argument("--task-id", required=True)
    worker.add_argument("--max-revisions", type=int, default=DEFAULT_MAX_REVISIONS)
    worker.set_defaults(func=command_worker)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command in {"run", "start", "_worker"} and not 0 <= args.max_revisions <= 2:
        parser.error("--max-revisions must be between 0 and 2")
    try:
        result = args.func(args)
    except RelayError as error:
        print(
            json.dumps(
                {"status": "error", "category": error.category, "error": str(error)},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    except Exception as error:  # noqa: BLE001 - CLI must fail closed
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
