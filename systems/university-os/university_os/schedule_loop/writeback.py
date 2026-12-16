"""Idempotent write-back of Applied loop state into University OS projections.

Single source of truth: the loop ledger (``schedule_loop.sqlite3``).  University
OS Planning tasks and ``schedule_loop_blocks.json`` are *derived projections*
that are rebuilt from that ledger on every sync:

* rebuilding instead of patching makes the write-back idempotent — re-running
  it never duplicates a task or a block;
* after a ledger rollback the next sync rebuilds the projections to the
  rolled-back state, so the ledger and the projections cannot drift apart;
* loop-owned Planning records are scoped by ``source == "schedule_loop"`` —
  human-written Planning tasks are never touched.

Nothing here ever writes Cairn's ``codex-planner.db``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import pathlib

from ..store import _write_json
from . import projection

BLOCKS_SCHEMA = "personal-os.schedule-loop.blocks.v1"
LOOP_SOURCE = "schedule_loop"
PRIORITY_MAP = {"HIGH": 1, "MEDIUM": 3, "LOW": 5}
BLOCKS_LIMIT = 200


def planning_task_id(loop_task_id: str) -> str:
    digest = hashlib.sha256(f"loop:{loop_task_id}".encode("utf-8")).hexdigest()[:20]
    return f"task_{digest}"


def resolve_target_dir(explicit=None) -> pathlib.Path | None:
    """Where the projections live.

    Order: explicit argument → ``SCHEDULE_LOOP_WRITEBACK_DIR`` →
    ``UNIVERSITY_OS_DATA`` → University OS default data dir.  The default is
    intentionally *not* used by the relay runner unless the operator asks for
    it, so a test run can never spill into the personal data directory.
    """
    raw = explicit or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR") or os.environ.get("UNIVERSITY_OS_DATA")
    if raw:
        return pathlib.Path(str(raw)).expanduser()
    try:
        from .. import config

        return config.data_dir()
    except Exception:
        return None


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _read_json_list(path: pathlib.Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _planning_record(task: dict) -> dict:
    completed = task.get("execution_status") == "Completed"
    task_kind = str(task.get("task_kind") or "general")
    tags = ["schedule_loop"]
    if task_kind != "general" and task_kind not in tags:
        tags.append(task_kind)
    course_ref = str(task.get("course_ref") or "")
    if course_ref:
        tags.append(course_ref)
    project_ref = task.get("project_ref")
    project_id = (
        project_ref.get("id", "")
        if isinstance(project_ref, dict)
        else str(project_ref or "")
    )
    record = {
        "id": planning_task_id(task["task_id"]),
        "kind": "task",
        "title": str(task.get("title") or "").strip(),
        "project_id": project_id,
        "project_ref": project_ref,
        "due_at": task.get("deadline") or "",
        "priority": PRIORITY_MAP.get(str(task.get("priority", "MEDIUM")).upper(), 3),
        "status": "done" if completed else "open",
        "source": LOOP_SOURCE,
        "tags": list(dict.fromkeys(tags)),
        "loop_task_id": task["task_id"],
        "task_kind": task_kind,
        "course_ref": course_ref,
        "prerequisites": list(task.get("prerequisites") or []),
        "acceptance_criteria": list(task.get("acceptance_criteria") or []),
        "artifact_refs": list(task.get("artifact_refs") or []),
        "evidence_refs": list(task.get("evidence_refs") or []),
        "execution_status": task.get("execution_status", "Pending"),
        "task_status": task.get("task_status", ""),
        "verification_status": task.get("verification_status", "unverified"),
        "acceptance_status": task.get("acceptance_status", "NotReviewed"),
        "created_at": task.get("created_at") or _now_iso(),
        "updated_at": task.get("updated_at") or _now_iso(),
    }
    if completed:
        record["completed_at"] = task.get("updated_at") or _now_iso()
    return record


def sync_planning_tasks(target: pathlib.Path, tasks: list[dict]) -> int:
    """Upsert loop-owned tasks into ``store/tasks.json``; prune loop-owned
    records whose loop task no longer exists (e.g. after a rollback)."""
    planning_path = target / "store" / "tasks.json"
    current = _read_json_list(planning_path)
    loop_ids = {planning_task_id(task["task_id"]) for task in tasks}
    kept = [
        record
        for record in current
        if not (record.get("source") == LOOP_SOURCE and record.get("id") not in loop_ids)
    ]
    by_id = {record.get("id"): record for record in kept}
    for task in tasks:
        record = _planning_record(task)
        by_id[record["id"]] = record
    records = list(by_id.values())
    _write_json(planning_path, records)
    return len([r for r in records if r.get("source") == LOOP_SOURCE])


def sync_blocks_file(target: pathlib.Path, store, tasks: list[dict], blocks: list[dict]) -> int:
    task_by_id = {task["task_id"]: task for task in tasks}
    projected = []
    for block in blocks[:BLOCKS_LIMIT]:
        task = task_by_id.get(block.get("task_id") or "")
        projected.append(
            {
                "block_id": block.get("block_id"),
                "task_id": block.get("task_id"),
                "task_title": (task or {}).get("title", ""),
                "execution_status": (task or {}).get("execution_status", ""),
                "deadline": (task or {}).get("deadline"),
                "task_kind": (task or {}).get("task_kind", "general"),
                "course_ref": (task or {}).get("course_ref", ""),
                "start_time": block.get("start_time"),
                "end_time": block.get("end_time"),
                "is_human_locked": bool(block.get("is_human_locked")),
                "status": block.get("status", "Planned"),
            }
        )
    payload = {
        "schema": BLOCKS_SCHEMA,
        "revision": store.revision(),
        "generated_at": _now_iso(),
        "source": LOOP_SOURCE,
        "tasks": [projection.mask_task(task) for task in tasks[:BLOCKS_LIMIT]],
        "blocks": projected,
    }
    path = target / "schedule_loop" / "schedule_loop_blocks.json"
    _write_json(path, payload)
    return len(projected)


def sync(store, target_dir=None) -> dict:
    """Rebuild the UOS projections from the loop ledger (idempotent)."""
    target = resolve_target_dir(target_dir)
    if target is None:
        return {"ok": False, "reason": "no writeback target configured"}
    tasks = store.list_tasks()
    blocks = store.list_blocks()
    planning_count = sync_planning_tasks(target, tasks)
    block_count = sync_blocks_file(target, store, tasks, blocks)
    projection.write_view(store, target / "schedule_loop" / "proposal_view.json")
    return {
        "ok": True,
        "target": str(target),
        "revision": store.revision(),
        "planning_tasks": planning_count,
        "blocks": block_count,
    }
