"""Completion / postponement feedback for the Mini Collaboration Loop.

Completion intents (from Cairn buttons or from University OS Planning records
marked done) flow back into the loop:

* ``complete``  → release the task's future (not yet started) time blocks.
  Releasing blocks is still a schedule change: it always goes through a
  ChangeSet with ``base_revision`` plus a checkpoint snapshot, validated by
  the deterministic validator and applied per the risk-based HITL policy.
* ``postpone``  → move the task's future blocks one day later.  Moving
  existing blocks carries a MEDIUM/HIGH risk by design and is therefore held
  for human approval.
* the CriticAgent reviews the result and may produce candidate preferences;
  those are written to ``schedule_loop_memory_candidates.json`` strictly as
  ``status=pending_review`` records with ``confidence`` and ``evidence_refs``.
  They are NEVER auto-promoted into rules.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib

from university_os.schedule_loop import policy as policy_mod
from university_os.schedule_loop import validator as validator_mod
from university_os.schedule_loop import writeback as writeback_mod

from .ids import deterministic_changeset_id
from .roles import CriticAgent


MEMORY_CANDIDATES_SCHEMA = "personal-os.schedule-loop.memory-candidates.v1"
COMPLETION_SCHEMA = "personal-os.schedule-loop.completion.v1"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def parse_iso(value) -> dt.datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def future_blocks(store, task_id: str) -> list[dict]:
    now = parse_iso(now_iso())
    return [
        block
        for block in store.list_blocks()
        if block.get("task_id") == task_id
        and parse_iso(block.get("start_time")) is not None
        and parse_iso(block.get("start_time")) > now
    ]


def propose_release(store, task_id: str, *, actor: str) -> dict | None:
    """Release the task's future blocks via a checkpointed ChangeSet."""
    future = future_blocks(store, task_id)
    if not future:
        return None
    diff = {"added": [], "moved": [], "removed": [block["block_id"] for block in future]}
    changeset_id = deterministic_changeset_id(store.revision(), diff)
    record = store.get_changeset(changeset_id)
    if record is not None:
        return record
    snapshot = store.checkpoint(f"release future blocks after completing {task_id}", actor=actor)
    changeset = {
        "changeset_id": changeset_id,
        "base_revision": store.revision(),
        "diff": diff,
        "risk_level": "HIGH",
        "proposed_by": actor,
        "reasons": [
            {
                "title": "task completed: release not-yet-started time blocks",
                "evidence_refs": [task_id],
            }
        ],
        "snapshot_id": snapshot["snapshot_id"],
    }
    validation = validator_mod.validate_changeset(
        changeset, store.list_tasks(), store.list_blocks()
    )
    changeset["risk_level"] = validation["risk_level"]
    store.propose_changeset(changeset, actor=actor)
    policy_mod.apply_or_hold(store, changeset, validation, actor=actor)
    return store.get_changeset(changeset_id)


def propose_postpone(store, task_id: str, *, actor: str, hours: int = 24) -> dict | None:
    """Move the task's future blocks `hours` later (held by policy)."""
    future = future_blocks(store, task_id)
    if not future:
        return None
    moved = []
    for block in future:
        start = parse_iso(block.get("start_time")) + dt.timedelta(hours=hours)
        end = parse_iso(block.get("end_time")) + dt.timedelta(hours=hours)
        moved.append(
            {
                "block_id": block["block_id"],
                "to": {
                    "start_time": start.isoformat(timespec="seconds"),
                    "end_time": end.isoformat(timespec="seconds"),
                },
            }
        )
    diff = {"added": [], "moved": moved, "removed": []}
    changeset_id = deterministic_changeset_id(store.revision(), diff)
    record = store.get_changeset(changeset_id)
    if record is not None:
        return record
    snapshot = store.checkpoint(f"postpone future blocks of {task_id}", actor=actor)
    changeset = {
        "changeset_id": changeset_id,
        "base_revision": store.revision(),
        "diff": diff,
        "risk_level": "HIGH",
        "proposed_by": actor,
        "reasons": [
            {"title": "task postponed: future blocks moved one day later", "evidence_refs": [task_id]}
        ],
        "snapshot_id": snapshot["snapshot_id"],
    }
    validation = validator_mod.validate_changeset(
        changeset, store.list_tasks(), store.list_blocks()
    )
    changeset["risk_level"] = validation["risk_level"]
    store.propose_changeset(changeset, actor=actor)
    policy_mod.apply_or_hold(store, changeset, validation, actor=actor)
    return store.get_changeset(changeset_id)


def record_candidates(store, candidates: list[dict]) -> dict:
    cleaned = []
    for item in candidates or []:
        if not isinstance(item, dict):
            continue
        confidence = None
        try:
            confidence = round(float(item.get("confidence", 0)), 3)
        except (TypeError, ValueError):
            confidence = 0.0
        cleaned.append(
            {
                "rule": str(item.get("rule") or "").strip(),
                "confidence": min(max(confidence, 0.0), 1.0),
                "evidence_refs": [str(r) for r in (item.get("evidence_refs") or [])],
                "status": "pending_review",
                "source": "critic-agent",
            }
        )
    cleaned = [c for c in cleaned if c["rule"]]
    payload = {
        "schema": MEMORY_CANDIDATES_SCHEMA,
        "generated_at": now_iso(),
        "status_note": "candidates only; pending user confirmation, never auto-promoted to rules",
        "candidates": cleaned,
    }
    path = store.data_dir / "schedule_loop_memory_candidates.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    store.append_event(
        "critic_candidates_recorded",
        actor="critic-agent",
        refs={"path": str(path)},
        payload={"count": len(cleaned)},
    )
    return payload


def complete_task(store, router, event: dict, *, offline: bool) -> dict:
    task_id = str(event.get("task_id") or "").strip()
    task = store.get_task(task_id)
    if task is None:
        return {"ok": False, "task_id": task_id, "reason": "unknown-task"}
    if task.get("execution_status") == "Completed":
        return {"ok": True, "task_id": task_id, "duplicate": True}
    release = propose_release(store, task_id, actor="completion-flow")
    store.update_task(
        task_id,
        {"execution_status": "Completed", "acceptance_status": "PendingReview"},
    )
    store.append_event(
        "task_completed",
        actor="completion-flow",
        refs={"task_id": task_id, "changeset_id": release["changeset_id"] if release else None},
        payload={"released_blocks": len(release["diff"]["removed"]) if release else 0},
    )
    critic = CriticAgent(router.for_role("critic"))
    review = critic.review(
        store.list_blocks(),
        [
            {
                "event": "task_completed",
                "task_id": task_id,
                "at": now_iso(),
                "source": event.get("source", "cairn"),
            }
        ],
    )
    record_candidates(store, review.get("candidate_preferences") or [])
    held = bool(release and release.get("status") != "Applied")
    return {
        "ok": True,
        "task_id": task_id,
        "changeset_id": release["changeset_id"] if release else None,
        "held": held,
    }


def postpone_task(store, event: dict, *, hours: int = 24) -> dict:
    task_id = str(event.get("task_id") or "").strip()
    task = store.get_task(task_id)
    if task is None:
        return {"ok": False, "task_id": task_id, "reason": "unknown-task"}
    if task.get("execution_status") == "Completed":
        return {"ok": False, "task_id": task_id, "reason": "already-completed"}
    moved = propose_postpone(store, task_id, actor="completion-flow", hours=hours)
    if moved is None:
        return {"ok": True, "task_id": task_id, "changeset_id": None, "reason": "no-future-blocks"}
    store.append_event(
        "task_postponed",
        actor="completion-flow",
        refs={"task_id": task_id, "changeset_id": moved["changeset_id"]},
        payload={"moved_blocks": len(moved["diff"]["moved"])},
    )
    return {
        "ok": True,
        "task_id": task_id,
        "changeset_id": moved["changeset_id"],
        "held": moved.get("status") != "Applied",
    }


def consume_completions(store, router, inbox: pathlib.Path, *, offline: bool) -> int:
    """Consume ``completion-*.json`` inbox files; each is processed once."""
    if not inbox.exists():
        return 0
    processed = 0
    for file in sorted(inbox.glob("*.json")):
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("schema") != COMPLETION_SCHEMA:
            continue
        action = payload.get("action")
        if action == "complete":
            result = complete_task(store, router, payload, offline=offline)
        elif action == "postpone":
            result = postpone_task(store, payload)
        else:
            continue
        processed += 1
        try:
            file.unlink()
        except OSError:
            pass
    return processed


def intents_from_uos_planning(store, target_dir=None) -> list[dict]:
    """Planning records marked done/paused flow back as completion intents."""
    target = writeback_mod.resolve_target_dir(target_dir)
    if target is None:
        return []
    planning_path = target / "store" / "tasks.json"
    try:
        records = json.loads(planning_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(records, list):
        return []
    intents = []
    for record in records:
        if not isinstance(record, dict) or record.get("source") != "schedule_loop":
            continue
        loop_task_id = record.get("loop_task_id")
        task = store.get_task(str(loop_task_id or ""))
        if not task:
            continue
        if record.get("status") == "done" and task.get("execution_status") != "Completed":
            intents.append(
                {
                    "schema": COMPLETION_SCHEMA,
                    "task_id": task["task_id"],
                    "action": "complete",
                    "source": "uos-planning",
                    "note": "planning task marked done",
                }
            )
        elif record.get("status") == "paused" and task.get("execution_status") not in (
            "Paused",
            "Completed",
        ):
            intents.append(
                {
                    "schema": COMPLETION_SCHEMA,
                    "task_id": task["task_id"],
                    "action": "postpone",
                    "source": "uos-planning",
                    "note": "planning task marked paused",
                }
            )
    return intents
