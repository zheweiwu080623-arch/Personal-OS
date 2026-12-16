"""Deterministic validator for schedule changes.

Pure functions only: overlap detection, hard-DDL violations, daily load,
and human-lock protection. No LLM judgement is involved here.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any


def parse_iso(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def overlaps(a: dict, b: dict) -> bool:
    a_start = parse_iso(a.get("start_time"))
    a_end = parse_iso(a.get("end_time"))
    b_start = parse_iso(b.get("start_time"))
    b_end = parse_iso(b.get("end_time"))
    if None in (a_start, a_end, b_start, b_end):
        return False
    return a_start < b_end and b_start < a_end


def find_overlaps(blocks: list[dict]) -> list[dict]:
    problems: list[dict] = []
    for i, left in enumerate(blocks):
        for right in blocks[i + 1 :]:
            if overlaps(left, right):
                problems.append(
                    {
                        "kind": "overlap",
                        "block_a": left.get("block_id"),
                        "block_b": right.get("block_id"),
                        "start": max(
                            parse_iso(left.get("start_time")),
                            parse_iso(right.get("start_time")),
                        ).isoformat(),
                    }
                )
    return problems


def ddl_violations(
    blocks: list[dict],
    tasks: list[dict],
    *,
    buffer_minutes: int = 180,
) -> list[dict]:
    """Block scheduled after its task deadline (or inside the hard buffer)."""
    by_id = {task["task_id"]: task for task in tasks if task.get("deadline")}
    problems: list[dict] = []
    for block in blocks:
        task = by_id.get(block.get("task_id"))
        if not task:
            continue
        deadline = parse_iso(task["deadline"])
        block_start = parse_iso(block.get("start_time"))
        if deadline and block_start and block_start >= deadline - dt.timedelta(minutes=buffer_minutes):
            problems.append(
                {
                    "kind": "ddl_buffer",
                    "block_id": block.get("block_id"),
                    "task_id": task["task_id"],
                    "deadline": task["deadline"],
                    "block_start": block.get("start_time"),
                }
            )
    return problems


def daily_load_violations(
    blocks: list[dict],
    *,
    max_daily_minutes: int = 480,
    max_continuous_minutes: int = 150,
) -> list[dict]:
    by_day: dict[str, list[dict]] = {}
    for block in blocks:
        start = parse_iso(block.get("start_time"))
        end = parse_iso(block.get("end_time"))
        if not start or not end:
            continue
        day = start.date().isoformat()
        by_day.setdefault(day, []).append(block)
    problems: list[dict] = []
    for day, day_blocks in by_day.items():
        ordered = sorted(day_blocks, key=lambda b: parse_iso(b["start_time"]))
        total = sum(
            (parse_iso(b["end_time"]) - parse_iso(b["start_time"])).total_seconds() / 60
            for b in ordered
            if parse_iso(b["start_time"]) and parse_iso(b["end_time"])
        )
        if total > max_daily_minutes:
            problems.append(
                {"kind": "daily_load", "day": day, "minutes": round(total, 1)}
            )
        run_start = None
        run_end = None
        for block in ordered:
            start = parse_iso(block["start_time"])
            end = parse_iso(block["end_time"])
            if run_start is not None and end and start <= run_end:
                run_end = max(run_end, end)
            else:
                if run_start is not None:
                    minutes = (run_end - run_start).total_seconds() / 60
                    if minutes > max_continuous_minutes:
                        problems.append(
                            {
                                "kind": "continuous_load",
                                "day": day,
                                "minutes": round(minutes, 1),
                            }
                        )
                run_start, run_end = start, end
        if run_start is not None:
            minutes = (run_end - run_start).total_seconds() / 60
            if minutes > max_continuous_minutes:
                problems.append(
                    {"kind": "continuous_load", "day": day, "minutes": round(minutes, 1)}
                )
    return problems


def human_lock_violations(
    changeset: dict,
    current_blocks: list[dict],
) -> list[dict]:
    locked = {block["block_id"] for block in current_blocks if block.get("is_human_locked")}
    touched = set(changeset.get("diff", {}).get("removed", []))
    touched.update(move.get("block_id", "") for move in changeset.get("diff", {}).get("moved", []))
    touched.update(block.get("block_id", "") for block in changeset.get("diff", {}).get("added", []))
    return [
        {"kind": "human_locked", "block_id": block_id}
        for block_id in sorted(locked.intersection(touched))
    ]


def _research_record_validation(diff: dict) -> tuple[list[dict], list[dict]]:
    errors: list[dict] = []
    warnings: list[dict] = []
    run_id_re = re.compile(r"^rrun_[A-Za-z0-9_]+$")
    project_re = re.compile(r"^[A-Za-z0-9_-]{3,100}$")
    changed = 0
    for namespace, kind, id_key in (
        ("research_decisions", "research_decision", "decision_id"),
        ("research_memos", "research_memo", "memo_id"),
    ):
        raw = diff.get(namespace)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            errors.append({"kind": f"{kind}_invalid_section"})
            continue
        for bucket in ("added", "updated", "removed"):
            value = raw.get(bucket, [])
            if not isinstance(value, list):
                errors.append({"kind": f"{kind}_invalid_{bucket}"})
                continue
            if bucket == "removed":
                changed += len(value)
                continue
            for record in value:
                if not isinstance(record, dict):
                    errors.append({"kind": f"{kind}_invalid_record"})
                    continue
                changed += 1
                if not str(record.get(id_key) or "").strip():
                    errors.append({"kind": f"{kind}_missing_id"})
                if not project_re.fullmatch(str(record.get("project_id") or "")):
                    errors.append({"kind": f"{kind}_invalid_project"})
                evidence_ids = record.get("evidence_run_ids")
                if (
                    not isinstance(evidence_ids, list)
                    or not evidence_ids
                    or len(evidence_ids) > 10
                    or any(not run_id_re.fullmatch(str(item or "")) for item in evidence_ids)
                ):
                    errors.append({"kind": f"{kind}_invalid_evidence_runs"})
                if not str(record.get("evidence_scope") or "").strip():
                    errors.append({"kind": f"{kind}_missing_evidence_scope"})
                if kind == "research_decision":
                    if not str(record.get("reason") or "").strip():
                        errors.append({"kind": "research_decision_missing_reason"})
                    if str(record.get("decision") or "").upper() not in {
                        "ACCEPTED", "REJECTED", "SUPERSEDED",
                    }:
                        errors.append({"kind": "research_decision_invalid_outcome"})
                elif not str(record.get("title") or "").strip():
                    errors.append({"kind": "research_memo_missing_title"})
    if changed:
        warnings.append({"kind": "research_human_review_required", "count": changed})
    return errors, warnings


def _learning_tasks_validation(
    diff: dict,
    tasks: list[dict],
) -> tuple[list[dict], list[dict]]:
    errors: list[dict] = []
    warnings: list[dict] = []
    raw = diff.get("learning_tasks")
    if raw is None:
        return errors, warnings
    if not isinstance(raw, dict):
        return [{"kind": "learning_tasks_invalid_section"}], warnings
    existing_ids = {str(task.get("task_id") or "") for task in tasks}
    changed = 0
    for bucket in ("added", "updated"):
        rows = raw.get(bucket, [])
        if not isinstance(rows, list):
            errors.append({"kind": f"learning_tasks_invalid_{bucket}"})
            continue
        for record in rows:
            if not isinstance(record, dict):
                errors.append({"kind": "learning_tasks_invalid_record"})
                continue
            changed += 1
            task_id = str(record.get("task_id") or "").strip()
            if not re.fullmatch(r"task_[A-Za-z0-9_]{6,80}", task_id):
                errors.append({"kind": "learning_task_invalid_id", "task_id": task_id})
            if not str(record.get("title") or "").strip():
                errors.append({"kind": "learning_task_missing_title", "task_id": task_id})
            if str(record.get("task_kind") or "learning") != "learning":
                errors.append({"kind": "learning_task_invalid_kind", "task_id": task_id})
            source_ref = record.get("source_ref")
            if not isinstance(source_ref, dict) or not str(source_ref.get("source_id") or "").strip():
                errors.append({"kind": "learning_task_missing_source_ref", "task_id": task_id})
            try:
                minutes = int(record.get("estimated_minutes"))
            except (TypeError, ValueError):
                minutes = 0
            if minutes < 5 or minutes > 480:
                errors.append({"kind": "learning_task_invalid_estimated_minutes", "task_id": task_id})
            deadline = record.get("deadline")
            if deadline and parse_iso(str(deadline)) is None:
                errors.append({"kind": "learning_task_invalid_deadline", "task_id": task_id})
            criteria = record.get("acceptance_criteria")
            if not isinstance(criteria, list) or not criteria:
                errors.append({"kind": "learning_task_missing_acceptance_criteria", "task_id": task_id})
            for field in ("prerequisites", "artifact_refs", "evidence_refs"):
                if field in record and not isinstance(record.get(field), list):
                    errors.append({"kind": f"learning_task_invalid_{field}", "task_id": task_id})
            metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
            for flag in metadata.get("risk_flags") or []:
                if str(flag) in {
                    "deadline_infeasible",
                    "deadline_overdue",
                    "deadline_tight",
                    "context_unavailable",
                    "missing_resources",
                }:
                    warnings.append({
                        "kind": f"learning_{str(flag)}",
                        "task_id": task_id,
                    })
    removed = raw.get("removed", [])
    if not isinstance(removed, list):
        errors.append({"kind": "learning_tasks_invalid_removed"})
        changed += 1
    else:
        changed += len(removed)
    if changed:
        warnings.append({"kind": "learning_change_requires_review", "count": changed})
    return errors, warnings


def _task_changes_validation(
    diff: dict,
    tasks: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Validate domain-neutral task proposals before HITL application."""
    raw = diff.get("task_changes")
    if raw is None:
        return [], []
    if not isinstance(raw, dict):
        return [{"kind": "task_changes_invalid_section"}], []
    errors: list[dict] = []
    warnings: list[dict] = []
    existing = {str(task.get("task_id") or "") for task in tasks}
    changed = 0
    allowed_project_kinds = {
        "research_project",
        "learning_project",
        "engineering_project",
    }
    for bucket in ("added", "updated"):
        rows = raw.get(bucket, [])
        if not isinstance(rows, list):
            errors.append({"kind": f"task_changes_invalid_{bucket}"})
            continue
        for record in rows:
            if not isinstance(record, dict):
                errors.append({"kind": "task_changes_invalid_record"})
                continue
            changed += 1
            task_id = str(record.get("task_id") or "").strip()
            if not re.fullmatch(r"task_[A-Za-z0-9_]{6,80}", task_id):
                errors.append({"kind": "task_changes_invalid_id", "task_id": task_id})
            if bucket == "added" and task_id in existing:
                errors.append({"kind": "task_changes_duplicate_task", "task_id": task_id})
            if bucket == "updated" and task_id not in existing:
                errors.append({"kind": "task_changes_unknown_task", "task_id": task_id})
            if not str(record.get("title") or "").strip():
                errors.append({"kind": "task_changes_missing_title", "task_id": task_id})
            if not str(record.get("task_kind") or "").strip():
                errors.append({"kind": "task_changes_missing_kind", "task_id": task_id})
            project_ref = record.get("project_ref")
            if (
                not isinstance(project_ref, dict)
                or project_ref.get("kind") not in allowed_project_kinds
                or not str(project_ref.get("id") or "").strip()
            ):
                errors.append({"kind": "task_changes_typed_project_ref_required", "task_id": task_id})
            if not isinstance(record.get("source_ref"), dict):
                errors.append({"kind": "task_changes_missing_source_ref", "task_id": task_id})
            task_status = str(record.get("task_status") or "")
            if task_status not in {
                "planned", "ready", "in_progress", "blocked",
                "waiting_review", "done", "cancelled",
            }:
                errors.append({"kind": "task_changes_invalid_task_status", "task_id": task_id})
            criteria = record.get("acceptance_criteria")
            if not isinstance(criteria, list) or not criteria:
                errors.append({"kind": "task_changes_missing_acceptance_criteria", "task_id": task_id})
            for field in ("dependencies", "artifact_refs", "evidence_refs"):
                if field in record and not isinstance(record.get(field), list):
                    errors.append({"kind": f"task_changes_invalid_{field}", "task_id": task_id})
    removed = raw.get("removed", [])
    if not isinstance(removed, list):
        errors.append({"kind": "task_changes_invalid_removed"})
    else:
        for task_id in removed:
            if str(task_id) not in existing:
                errors.append({"kind": "task_changes_unknown_removed_task", "task_id": str(task_id)})
        changed += len(removed)
    if changed:
        # Agent-authored task creation always reaches a human review gate.
        warnings.append({"kind": "task_change_requires_review", "count": changed})
    return errors, warnings


def validate_new_task(record: dict, tasks: list[dict]) -> dict:
    """Deterministic validation for an explicitly user-created Task."""
    errors, warnings = _task_changes_validation(
        {"task_changes": {"added": [record], "updated": [], "removed": []}},
        tasks,
    )
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def validate_task_command(task: dict, command: str) -> dict:
    """Validate an explicit TaskStatus transition without touching Run axes."""
    current = str(task.get("task_status") or "")
    if current not in {
        "planned", "ready", "in_progress", "blocked",
        "waiting_review", "done", "cancelled",
    }:
        if task.get("acceptance_status") == "Accepted" or task.get("execution_status") == "Completed":
            current = "done"
        else:
            current = {
                "InProgress": "in_progress",
                "Paused": "blocked",
                "Blocked": "blocked",
            }.get(str(task.get("execution_status") or ""), "planned")
    transitions = {
        "mark_ready": ({"planned"}, "ready"),
        "start": ({"ready"}, "in_progress"),
        "block": ({"in_progress"}, "blocked"),
        "unblock": ({"blocked"}, "ready"),
        "request_review": ({"in_progress"}, "waiting_review"),
        "complete": ({"waiting_review"}, "done"),
        "cancel": ({"planned", "ready", "in_progress", "blocked", "waiting_review"}, "cancelled"),
    }
    spec = transitions.get(str(command or ""))
    if spec is None:
        return {
            "ok": False,
            "errors": [{"kind": "task_command_unsupported", "command": str(command or "")}],
            "from": current,
            "to": None,
        }
    allowed_from, target = spec
    if current not in allowed_from:
        return {
            "ok": False,
            "errors": [{
                "kind": "task_transition_invalid",
                "from": current,
                "to": target,
                "command": command,
            }],
            "from": current,
            "to": target,
        }
    return {"ok": True, "errors": [], "from": current, "to": target}


def validate_changeset(
    changeset: dict,
    tasks: list[dict],
    current_blocks: list[dict],
    *,
    buffer_minutes: int = 180,
) -> dict:
    """Project the change onto the current blocks and run every check."""
    diff = changeset.get("diff", {})
    projected: list[dict] = [
        block for block in current_blocks if block.get("block_id") not in set(diff.get("removed", []))
    ]
    moved_ids = {move.get("block_id") for move in diff.get("moved", [])}
    projected = [block for block in projected if block.get("block_id") not in moved_ids]
    for move in diff.get("moved", []):
        original = next(
            (block for block in current_blocks if block.get("block_id") == move.get("block_id")),
            None,
        )
        if original is None:
            continue
        projected.append(
            {
                **original,
                "start_time": move.get("to", {}).get("start_time"),
                "end_time": move.get("to", {}).get("end_time"),
            }
        )
    projected.extend(diff.get("added", []))

    errors: list[dict] = []
    warnings: list[dict] = []
    errors.extend(find_overlaps(projected))
    errors.extend(human_lock_violations(changeset, current_blocks))
    errors.extend(
        ddl_violations(projected, tasks, buffer_minutes=buffer_minutes)
    )
    load = daily_load_violations(projected)
    warnings.extend(load)
    if any(move for move in diff.get("moved", [])):
        warnings.append({"kind": "schedule_moved", "count": len(diff.get("moved", []))})
    research_errors, research_warnings = _research_record_validation(diff)
    errors.extend(research_errors)
    warnings.extend(research_warnings)
    learning_errors, learning_warnings = _learning_tasks_validation(diff, tasks)
    errors.extend(learning_errors)
    warnings.extend(learning_warnings)
    task_errors, task_warnings = _task_changes_validation(diff, tasks)
    errors.extend(task_errors)
    warnings.extend(task_warnings)
    learning_section = diff.get("learning_tasks") if isinstance(diff.get("learning_tasks"), dict) else {}
    learning_ids = {
        str(record.get("task_id") or "")
        for record in list(learning_section.get("added") or []) + list(learning_section.get("updated") or [])
        if isinstance(record, dict)
    }
    task_change_section = (
        diff.get("task_changes") if isinstance(diff.get("task_changes"), dict) else {}
    )
    proposed_task_ids = {
        str(record.get("task_id") or "")
        for record in list(task_change_section.get("added") or [])
        + list(task_change_section.get("updated") or [])
        if isinstance(record, dict)
    }
    known_task_ids = (
        {str(task.get("task_id") or "") for task in tasks}
        | learning_ids
        | proposed_task_ids
    )
    for block in diff.get("added", []) or []:
        if not isinstance(block, dict):
            continue
        if (
            str(block.get("task_kind") or "") == "learning"
            or str(block.get("task_id") or "") in learning_ids
        ) and str(block.get("task_id") or "") not in known_task_ids:
            errors.append({
                "kind": "learning_block_unknown_task",
                "block_id": block.get("block_id"),
                "task_id": block.get("task_id"),
            })

    high_risk_learning = any(
        warning.get("kind") in {
            "learning_deadline_infeasible",
            "learning_deadline_overdue",
        }
        for warning in warnings
    )
    if errors or high_risk_learning:
        risk = "HIGH"
    elif warnings:
        risk = "MEDIUM"
    else:
        risk = "LOW"
    return {
        "ok": not errors,
        "risk_level": risk,
        "errors": errors,
        "warnings": warnings,
        "projected_blocks": projected,
    }
