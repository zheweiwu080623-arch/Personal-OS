"""Deterministic validator for schedule changes.

Pure functions only: overlap detection, hard-DDL violations, daily load,
and human-lock protection. No LLM judgement is involved here.
"""

from __future__ import annotations

import datetime as dt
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

    if errors:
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
