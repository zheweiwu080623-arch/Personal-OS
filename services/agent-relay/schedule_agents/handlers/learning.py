"""LearningTaskHandler: deterministic learning impact + cross-entity proposal.

Manual learning goals and opted-in Canvas/material events enter here.  The
handler reads bounded Learning context from University OS, produces a
``personal-os.learning-impact.v1`` analysis and commits one ChangeSet through
``commit_draft -> validate_changeset -> apply_or_hold``.  It never writes
University OS directly and never writes Cairn's planner database.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import time

from ..envelope import TaskEnvelope
from ..ids import deterministic_changeset_id, deterministic_task_id
from ..roles import parse_iso
from ..uos_learning_reader import read_learning_planning_context
from . import HandlerResult, commit_draft
from .research import safe_key

HANDLER_NAME = "learning-handler"
IMPACT_SCHEMA = "personal-os.learning-impact.v1"
_TZ_RE = re.compile(r"^([+-])(\d{2}):(\d{2})$")


def _timezone(value: str | None) -> dt.tzinfo:
    match = _TZ_RE.fullmatch(str(value or "+08:00").strip())
    if not match:
        return dt.timezone(dt.timedelta(hours=8))
    sign = 1 if match.group(1) == "+" else -1
    return dt.timezone(
        sign * dt.timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))
    )


def _aware(value, tz: dt.tzinfo):
    parsed = value if isinstance(value, dt.datetime) else parse_iso(value)
    if parsed is None:
        return None
    return parsed.replace(tzinfo=tz) if parsed.tzinfo is None else parsed.astimezone(tz)


def _round_up(value: dt.datetime, minutes: int = 15) -> dt.datetime:
    step = minutes * 60
    stamp = int(value.timestamp())
    return dt.datetime.fromtimestamp(
        ((stamp + step - 1) // step) * step, tz=value.tzinfo
    )


def _overlaps(start, end, block, tz):
    left = _aware(block.get("start_time"), tz)
    right = _aware(block.get("end_time"), tz)
    return bool(left and right and start < right and left < end)


def _available_minutes(now_dt, deadline, blocks, tz) -> int:
    if not deadline:
        return 0
    end = min(deadline, now_dt + dt.timedelta(days=7))
    if end <= now_dt:
        return 0
    total = (end - now_dt).total_seconds() / 60
    occupied = 0.0
    for block in blocks:
        left = _aware(block.get("start_time"), tz)
        right = _aware(block.get("end_time"), tz)
        if not left or not right:
            continue
        overlap_start = max(now_dt, left)
        overlap_end = min(end, right)
        if overlap_end > overlap_start:
            occupied += (overlap_end - overlap_start).total_seconds() / 60
    return max(0, int(total - occupied))


def plan_learning_blocks(
    *,
    task_id: str,
    estimated_minutes: int,
    now_text: str,
    blocks: list[dict],
    deadline: str | None = None,
    tz: str = "+08:00",
    course_ref: str = "",
) -> list[dict]:
    """First-fit local study blocks that never move or remove existing blocks."""
    zone = _timezone(tz)
    now_dt = _aware(now_text, zone) or dt.datetime.now(zone)
    deadline_dt = _aware(deadline, zone) if deadline else None
    if deadline_dt and deadline_dt <= now_dt:
        return []
    search_limit = deadline_dt or (now_dt + dt.timedelta(days=14))
    segments = max(1, min(4, int(math.ceil(max(estimated_minutes, 15) / 45))))
    segment_minutes = min(
        45, max(20, int(math.ceil(estimated_minutes / segments / 5.0)) * 5)
    )
    cursor = _round_up(now_dt + dt.timedelta(minutes=30))
    occupied = list(blocks)
    out = []
    for index in range(segments):
        found = None
        guard = 0
        while guard < 2000 and cursor + dt.timedelta(minutes=segment_minutes) <= search_limit:
            guard += 1
            local = cursor.astimezone(zone)
            day_start = local.replace(hour=8, minute=0, second=0, microsecond=0)
            day_end = local.replace(hour=22, minute=0, second=0, microsecond=0)
            if local < day_start:
                cursor = day_start
                continue
            end = cursor + dt.timedelta(minutes=segment_minutes)
            if end > day_end:
                cursor = (local + dt.timedelta(days=1)).replace(
                    hour=8, minute=0, second=0, microsecond=0
                )
                continue
            conflict = next(
                (block for block in occupied if _overlaps(cursor, end, block, zone)),
                None,
            )
            if conflict is not None:
                conflict_end = _aware(conflict.get("end_time"), zone)
                cursor = _round_up(
                    max(cursor + dt.timedelta(minutes=5), conflict_end)
                )
                continue
            found = (cursor, end)
            break
        if found is None:
            break
        start, end = found
        digest = hashlib.sha256(
            f"{task_id}:{index}:{start.isoformat()}".encode("utf-8")
        ).hexdigest()[:10]
        block = {
            "block_id": f"blk_learning_{digest}",
            "task_id": task_id,
            "start_time": start.astimezone(zone).isoformat(timespec="seconds"),
            "end_time": end.astimezone(zone).isoformat(timespec="seconds"),
            "is_human_locked": False,
            "source": "agent",
            "status": "Planned",
            "task_kind": "learning",
            "course_ref": course_ref,
        }
        out.append(block)
        occupied.append(block)
        cursor = _round_up(end + dt.timedelta(minutes=10))
    return out


def _write_json(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _read_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class LearningTaskHandler:
    name = "learning"

    def supports(self, task_type: str) -> bool:
        return task_type == self.name

    def handle(self, envelope: TaskEnvelope, ctx: dict) -> HandlerResult:
        started = time.time()
        store = ctx.get("store")
        if store is None:
            return HandlerResult(
                ok=False, task_type=self.name, reason="store is required"
            )
        payload = envelope.payload if isinstance(envelope.payload, dict) else {}
        goal = str(
            payload.get("goal")
            or payload.get("objective")
            or envelope.objective
            or ""
        ).strip()[:2000]
        if not goal:
            return HandlerResult(
                ok=False, task_type=self.name, reason="learning goal is required"
            )
        tz = str(ctx.get("tz") or "+08:00")
        zone = _timezone(tz)
        now_text = str(ctx.get("ts") or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        now_dt = _aware(now_text, zone) or dt.datetime.now(zone)
        deadline = str(
            payload.get("deadline") or payload.get("due_at") or ""
        ).strip() or None
        deadline_dt = _aware(deadline, zone) if deadline else None
        if deadline and deadline_dt is None:
            return HandlerResult(
                ok=False, task_type=self.name, reason="deadline must be an ISO timestamp"
            )
        writeback = ctx.get("writeback_dir")
        reader = ctx.get("learning_reader")
        context = {}
        context_error = ""
        reader_kwargs = {
            "query": goal,
            "project_id": str(payload.get("project_id") or ""),
            "course_ref": str(payload.get("course_ref") or ""),
            "deadline": deadline or "",
        }
        try:
            result = (
                reader(**reader_kwargs)
                if reader is not None
                else read_learning_planning_context(
                    uos_data_dir=ctx.get("uos_data_dir") or writeback,
                    **reader_kwargs,
                )
            )
            if isinstance(result, dict) and result.get("ok"):
                context = result.get("data") if isinstance(result.get("data"), dict) else {}
            else:
                context_error = str((result or {}).get("error") or "context unavailable")[:200]
        except Exception as exc:  # noqa: BLE001 - fallback analysis stays explicit
            context_error = str(exc)[:200]

        selected_course = context.get("selected_course") if isinstance(context.get("selected_course"), dict) else {}
        units = context.get("units") if isinstance(context.get("units"), list) else []
        prerequisites = list(context.get("prerequisite_unit_refs") or [])
        resources = list(context.get("resource_refs") or [])
        project_ref = str(
            context.get("selected_project_id")
            or payload.get("project_id")
            or ""
        )
        course_ref = str(
            context.get("selected_course_ref")
            or payload.get("course_ref")
            or payload.get("course_code")
            or ""
        )
        try:
            explicit_minutes = int(payload.get("estimated_minutes") or 0)
        except (TypeError, ValueError):
            explicit_minutes = 0
        if explicit_minutes > 0:
            estimated = max(15, min(240, explicit_minutes))
            basis = "explicit_user_estimate"
        elif units:
            estimated = min(240, max(20, len(units) * 25 + min(len(resources), 3) * 10))
            basis = "deterministic_heuristic_from_matched_units_and_resources"
        else:
            estimated = 45
            basis = "deterministic_default_goal_estimate"

        risk_flags = []
        if context_error or not context:
            risk_flags.append("context_unavailable")
        elif not selected_course:
            risk_flags.append("no_matched_course")
        if not resources and selected_course:
            risk_flags.append("missing_resources")
        current_blocks = store.list_blocks()
        if deadline_dt is None:
            feasibility = "NO_DEADLINE"
        elif deadline_dt <= now_dt:
            feasibility = "OVERDUE"
            risk_flags.append("deadline_overdue")
        else:
            available_minutes = _available_minutes(
                now_dt, deadline_dt, current_blocks, zone
            )
            if available_minutes < estimated:
                feasibility = "INFEASIBLE"
                risk_flags.append("deadline_infeasible")
            elif available_minutes < estimated * 1.5:
                feasibility = "TIGHT"
                risk_flags.append("deadline_tight")
            else:
                feasibility = "FEASIBLE"
        risk_flags = list(dict.fromkeys(risk_flags))

        key = safe_key(envelope.idempotency_key, fallback_seed=goal)
        task_id = deterministic_task_id(f"learning:{key}")
        title = str(
            payload.get("title")
            or goal.splitlines()[0]
            or "学习任务"
        ).strip()[:120] or "学习任务"
        priority = str(payload.get("priority") or "MEDIUM").upper()
        if priority not in {"LOW", "MEDIUM", "HIGH"}:
            priority = "MEDIUM"
        criteria = payload.get("acceptance_criteria")
        if not isinstance(criteria, list) or not criteria:
            criteria = []
            for unit in units:
                criteria.extend(unit.get("success_criteria") or [])
            criteria = [str(item)[:300] for item in criteria if str(item).strip()][:6]
        if not criteria:
            criteria = ["完成一次可验证的学习输出，并保存证据"]
        source_id = str(
            payload.get("external_id")
            or payload.get("source_id")
            or f"learning:{key}"
        )[:160]
        source_ref = {
            "source_id": source_id,
            "raw_excerpt": goal[:300],
            "captured_at": now_text,
            "origin": envelope.source,
        }
        learning_task = {
            "schema": "personal-os.task.v1",
            "task_id": task_id,
            "title": title[:240],
            "domain": "learning",
            "objective": goal[:4000],
            "source_ref": source_ref,
            "deadline": deadline,
            "estimated_minutes": int(estimated),
            "priority": priority,
            "dependencies": [],
            "execution_status": "Pending",
            "task_status": "planned",
            "verification_status": "unverified",
            "acceptance_status": "pending",
            "proposed_by": HANDLER_NAME,
            "task_kind": "learning",
            "project_ref": (
                {"kind": "learning_project", "id": project_ref[:100]}
                if project_ref
                else None
            ),
            "course_ref": course_ref[:100],
            "prerequisites": [str(item)[:100] for item in prerequisites[:20]],
            "acceptance_criteria": [str(item)[:300] for item in criteria],
            "artifact_refs": [],
            "evidence_refs": [source_id],
            "metadata": {
                "risk_flags": risk_flags,
                "feasibility": feasibility,
                "estimation_basis": basis,
                "impact_schema": IMPACT_SCHEMA,
            },
        }
        blocks = plan_learning_blocks(
            task_id=task_id,
            estimated_minutes=estimated,
            now_text=now_text,
            blocks=current_blocks,
            deadline=deadline,
            tz=tz,
            course_ref=course_ref,
        )
        explicit_user_task = (
            payload.get("creation_mode") == "user_explicit"
            or payload.get("user_explicit") is True
        )
        if explicit_user_task:
            if store.get_task(task_id) is None:
                try:
                    store.create_task(learning_task)
                except ValueError as exc:
                    return HandlerResult(
                        ok=False,
                        task_type=self.name,
                        reason=str(exc),
                    )
            # The user-created Task is already validated and persisted. Only
            # suggested schedule blocks still depend on schedule-risk review.
            diff = {"added": blocks, "moved": [], "removed": []}
        else:
            diff = {
                "added": blocks,
                "moved": [],
                "removed": [],
                "learning_tasks": {
                    "added": [learning_task],
                    "updated": [],
                    "removed": [],
                },
            }
        impact = {
            "schema": IMPACT_SCHEMA,
            "related_course": {
                "course_ref": course_ref,
                "course_name": selected_course.get("course_name", ""),
                "project_id": project_ref,
            },
            "project": {
                "project_id": project_ref,
                "title": selected_course.get("project_title", ""),
            },
            "units": [
                {
                    "unit_id": unit.get("unit_id", ""),
                    "title": unit.get("title", ""),
                    "selected": bool(unit.get("is_selected")),
                }
                for unit in units[:10]
            ],
            "prerequisite_units": [
                {
                    "unit_id": unit.get("unit_id", ""),
                    "title": unit.get("title", ""),
                }
                for unit in units
                if unit.get("unit_id") in prerequisites
            ],
            "resource_refs": resources[:40],
            "estimated_minutes": int(estimated),
            "estimation_basis": basis,
            "deadline": deadline,
            "feasibility": feasibility,
            "risk_flags": risk_flags,
            "source_refs": [source_id] + ([f"course:{course_ref}"] if course_ref else []),
        }
        findings = [
            {
                "issue": flag,
                "severity": "HIGH" if flag in {"deadline_overdue", "deadline_infeasible"} else "MEDIUM",
            }
            for flag in risk_flags
        ]
        critic_review = {
            "verdict": "NeedsReview" if risk_flags else "OnTrack",
            "fallback_used": True,
            "findings": findings,
        }
        fingerprint_seed = f"{key}:{goal}".encode("utf-8")
        changeset_id = "cs_learning_" + hashlib.sha256(
            fingerprint_seed
        ).hexdigest()[:16]
        reasons = [
            {
                "title": (
                    f"学习任务「{title}」：预计 {estimated} 分钟，"
                    f"生成 {len(blocks)} 个分段学习块"
                ),
                "evidence_refs": impact["source_refs"],
            }
        ]
        impact_doc = {
            **impact,
            "changeset_id": changeset_id,
            "task_id": task_id,
            "critic_review": critic_review,
            "created_at": now_text,
        }
        impact_path = None
        if writeback:
            impact_path = (
                pathlib.Path(writeback)
                / "learning_loop"
                / "impacts"
                / f"{changeset_id}.json"
            )
        existing = store.get_changeset(changeset_id)
        if existing is None:
            record = commit_draft(
                store,
                {
                    "changeset_id": changeset_id,
                    "diff": diff,
                    "reasons": reasons,
                },
                actor=HANDLER_NAME,
            )
            if impact_path is not None:
                _write_json(impact_path, impact_doc)
        else:
            record = existing
            if impact_path is not None and not impact_path.exists():
                _write_json(impact_path, impact_doc)
        status = record.get("status")
        risk_level = record.get("risk_level")
        held = status == "AwaitingApproval"
        task_persisted = explicit_user_task or status == "Applied"
        return HandlerResult(
            ok=True,
            task_type=self.name,
            task_id=task_id if existing is None else (record.get("task_id") or task_id),
            changeset_ids=[changeset_id],
            held=held,
            reason="already-processed" if existing is not None else "ok",
            detail={
                "proposed_by": HANDLER_NAME,
                "decomposer_agent": "learning-task-handler",
                "project_id": project_ref,
                "course_ref": course_ref,
                "learning_task_id": task_id,
                "task_persisted": task_persisted,
                "impact": impact,
                "diff": record.get("diff") or diff,
                "reasons": record.get("reasons") or reasons,
                "critic_review": critic_review,
                "validation": {
                    "ok": status in {"Applied", "AwaitingApproval"},
                    "risk_level": risk_level,
                    "errors": [],
                    "warnings": [],
                },
                "risk_level": risk_level,
                "snapshot_id": record.get("snapshot_id"),
                "status": status,
                "impact_path": impact_path.name if impact_path is not None else None,
                "timings": {
                    "decompose_ms": 0,
                    "solver_ms": int((time.time() - started) * 1000),
                    "critic_ms": 0,
                    "validate_ms": 0,
                    "apply_ms": 0,
                },
            },
        )

