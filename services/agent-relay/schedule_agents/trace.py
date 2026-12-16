"""Run trace recorder for the collab hub (schema v2, persistent across restarts).

The runner writes ``runs_trace.json`` next to the loop projections; Cairn reads
it with an mtime cache so the UI never needs to open the loop SQLite.  The
recorder is loaded from disk at startup, keeps a rolling window of the latest
``max_runs`` runs, and writes atomically after every change.
"""

from __future__ import annotations

import json
import pathlib
import re
import time

TRACE_SCHEMA = "personal-os.collab.run-trace.v2"
LEGACY_TRACE_SCHEMA = "personal-os.collab.run-trace.v1"
MAX_RUNS = 50
_PROJECT_KINDS = {"research_project", "learning_project", "engineering_project"}
_TASK_ID_RE = re.compile(r"^task_[A-Za-z0-9_]{6,96}$")
_VERIFICATION_STATUSES = {"unverified", "partial", "verified", "rejected", "stale"}
_ACCEPTANCE_STATUSES = {"pending", "accepted", "rejected"}


def _typed_project_ref(value, *, domain: str = "", project_id: str = ""):
    if isinstance(value, dict):
        kind = str(value.get("kind") or "")
        ref_id = str(value.get("id") or "").strip()
        if kind in _PROJECT_KINDS and ref_id:
            return {"kind": kind, "id": ref_id}
    ref_id = str(project_id or "").strip()
    if not ref_id:
        return None
    if domain == "research":
        return {"kind": "research_project", "id": ref_id}
    if domain == "learning":
        return {"kind": "learning_project", "id": ref_id}
    return None


def _linked_task_ref(task_id, *, persisted: bool) -> dict | None:
    value = str(task_id or "").strip()
    if persisted and _TASK_ID_RE.fullmatch(value):
        return {"kind": "task", "id": value}
    return None


def _run_status(value: str) -> str:
    return {
        "queued": "queued",
        "running": "running",
        "awaiting_approval": "waiting_approval",
        "waiting": "waiting_approval",
        "applied": "succeeded",
        "noop": "succeeded",
        "succeeded": "succeeded",
        "verified": "succeeded",
        "accepted": "succeeded",
        "failed": "failed",
        "blocked": "blocked",
        "rejected": "cancelled",
        "cancelled": "cancelled",
        "rolled_back": "cancelled",
    }.get(str(value or "").lower(), "blocked")


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _excerpt(value, limit: int = 160) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _safe_tasks(tasks, limit: int = 12) -> list[dict]:
    out = []
    for task in list(tasks or [])[:limit]:
        if not isinstance(task, dict):
            continue
        out.append(
            {
                "title": _excerpt(task.get("title"), 120),
                "deadline": task.get("deadline"),
                "estimated_minutes": task.get("estimated_minutes"),
                "priority": task.get("priority"),
            }
        )
    return out


def _safe_diff(diff: dict, limit: int = 20) -> dict:
    diff = diff if isinstance(diff, dict) else {}

    def blocks(rows):
        out = []
        for row in list(rows or [])[:limit]:
            if not isinstance(row, dict):
                continue
            out.append(
                {
                    "block_id": row.get("block_id"),
                    "task_id": row.get("task_id"),
                    "task_title": _excerpt(row.get("task_title") or row.get("title"), 120),
                    "start_time": row.get("start_time"),
                    "end_time": row.get("end_time"),
                    "is_human_locked": bool(row.get("is_human_locked")),
                }
            )
        return out

    moved = []
    for row in list(diff.get("moved") or [])[:limit]:
        if isinstance(row, dict):
            moved.append({"block_id": row.get("block_id"), "to": row.get("to") or {}})
    return {
        "added": blocks(diff.get("added")),
        "moved": moved,
        "removed": [str(item)[:120] for item in list(diff.get("removed") or [])[:limit]],
    }


def _node(node_id: str, role: str, status: str, *, at=None, duration_ms=0, output=None, error=None, input_summary=None):
    node = {
        "id": node_id,
        "role": role,
        "status": status,
        "at": at or now_iso(),
        "duration_ms": int(duration_ms or 0),
        "output": output if output is not None else {},
    }
    if input_summary is not None:
        node["input_summary"] = input_summary
    if error:
        node["error"] = _excerpt(error, 240)
    return node


def _step_status(node_status: str) -> str:
    value = str(node_status or "").lower()
    return {
        "done": "succeeded",
        "passed": "succeeded",
        "failed": "failed",
        "waiting": "waiting",
        "blocked": "blocked",
        "skipped": "skipped",
        "stale": "stale",
    }.get(value, value or "queued")


def _executor_for(node: dict, *, task_type: str = "schedule") -> dict:
    """Resolve a step executor without hard-coding the six legacy node names."""
    explicit = node.get("executor")
    if isinstance(explicit, dict) and explicit.get("kind") and explicit.get("label"):
        return explicit
    node_id = str(node.get("id") or "")
    output = node.get("output") if isinstance(node.get("output"), dict) else {}
    agent = str(output.get("agent") or node.get("agent") or "").strip()
    if node_id == "decomposer":
        return {"kind": "agent", "id": agent or "decomposer", "label": agent or "decomposer-agent"}
    if node_id == "domain_solver":
        fallback = "researcher-agent" if task_type in {"research", "research_decision"} else "planner-agent"
        return {"kind": "agent", "id": agent or fallback, "label": agent or fallback}
    if node_id == "critic":
        return {"kind": "agent", "id": agent or "critic", "label": agent or "critic-agent"}
    if node_id == "validator":
        return {"kind": "ability", "id": "schedule_loop.validator", "label": "Deterministic Validator"}
    if node_id == "hitl_gate":
        return {"kind": "human", "id": "human-approval", "label": "HITL Policy Gate"}
    if node_id == "intake":
        return {"kind": "system", "id": "cairn.intake", "label": "Cairn Intake"}
    return {"kind": "system", "id": node_id or "step", "label": str(node.get("role") or "system")}


def steps_from_nodes(nodes, *, task_type: str = "schedule", receipt_ref: str | None = None) -> list[dict]:
    """Project legacy/compatible six nodes into the generic Step+Executor view."""
    steps = []
    for index, node in enumerate(list(nodes or [])):
        if not isinstance(node, dict):
            continue
        output = node.get("output") if isinstance(node.get("output"), dict) else {}
        step = {
            "step_id": str(node.get("id") or f"step_{index + 1}"),
            "name": str(node.get("role") or node.get("name") or node.get("id") or f"Step {index + 1}"),
            "executor": _executor_for(node, task_type=task_type),
            "status": _step_status(node.get("status")),
            "at": node.get("at") or now_iso(),
            "input_summary": node.get("input_summary"),
            "output": output,
            "diff": output.get("diff_preview") or node.get("diff") or None,
            "duration_ms": int(node.get("duration_ms") or 0),
            "attempts": int(node.get("attempts") or 1),
            "max_attempts": int(node.get("max_attempts") or max(1, int(node.get("attempts") or 1))),
            "error": node.get("error") or None,
            "receipt_ref": node.get("receipt_ref") or (
                receipt_ref if str(node.get("id") or "") == "hitl_gate" else None
            ),
        }
        steps.append(step)
    return steps


def build_run(
    run_id: str,
    result: dict,
    line: dict,
    *,
    risk_level: str | None = None,
    total_ms: int = 0,
    detail: dict | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> dict:
    """Build a schema-v2 run with the six workflow nodes from a handler result."""
    result = result if isinstance(result, dict) else {}
    line = line if isinstance(line, dict) else {}
    detail = detail if isinstance(detail, dict) else {}
    timings = detail.get("timings") if isinstance(detail.get("timings"), dict) else {}
    finished = finished_at or now_iso()
    started = started_at or line.get("ts") or finished
    trigger = line.get("trigger") if isinstance(line.get("trigger"), dict) else None
    changeset_id = result.get("changeset_id")
    held = bool(result.get("held"))
    validation = detail.get("validation") if isinstance(detail.get("validation"), dict) else None
    risk = risk_level or detail.get("risk_level") or (validation or {}).get("risk_level")
    status_value = detail.get("status") or (
        "awaiting_approval" if held else "applied" if changeset_id else "noop"
    )

    nodes = [
        _node(
            "intake",
            "Intake/Trigger",
            "done",
            at=line.get("ts") or started,
            duration_ms=0,
            input_summary={
                "source": line.get("source") or "manual",
                "task_type": line.get("task_type") or "schedule",
                "trigger": trigger.get("name") if trigger else None,
                "text": _excerpt(line.get("text"), 160),
            },
            output={"idempotency_key": line.get("id") or run_id},
        )
    ]
    tasks_summary = _safe_tasks(detail.get("tasks"))
    subtasks = detail.get("subtasks") if isinstance(detail.get("subtasks"), list) else []
    decomposer_done = bool(result.get("task_id") or tasks_summary or subtasks)
    nodes.append(
        _node(
            "decomposer",
            "Decomposer",
            "done" if decomposer_done else "skipped",
            duration_ms=timings.get("decompose_ms", 0),
            output={
                "agent": detail.get("decomposer_agent") or ("researcher-agent" if subtasks else "ingest-agent"),
                "tasks": tasks_summary,
                "subtasks": subtasks[:12],
            },
        )
    )
    diff_preview = _safe_diff(detail.get("diff") or {})
    solver_present = bool(changeset_id or detail.get("diff") or detail.get("draft_text"))
    nodes.append(
        _node(
            "domain_solver",
            "Domain Solver",
            "done" if solver_present else ("waiting" if result.get("task_id") else "skipped"),
            duration_ms=timings.get("solver_ms", timings.get("plan_ms", 0)),
            output={
                "agent": detail.get("proposed_by") or "planner-agent",
                "diff_preview": diff_preview,
                "reasons": list(detail.get("reasons") or [])[:8],
                "draft_excerpt": _excerpt(detail.get("draft_text"), 400),
            },
        )
    )
    critic_review = detail.get("critic_review") if isinstance(detail.get("critic_review"), dict) else None
    nodes.append(
        _node(
            "critic",
            "Critic",
            "done" if critic_review else "skipped",
            duration_ms=timings.get("critic_ms", 0),
            output=critic_review or {"verdict": "NotRun", "findings": []},
        )
    )
    validator_present = bool(validation or changeset_id)
    nodes.append(
        _node(
            "validator",
            "Validator",
            "done" if validator_present else "skipped",
            duration_ms=timings.get("validate_ms", 0),
            output={
                "ok": bool((validation or {}).get("ok", validator_present)),
                "risk_level": risk,
                "errors": list((validation or {}).get("errors") or [])[:12],
                "warnings": list((validation or {}).get("warnings") or [])[:12],
            },
        )
    )
    if changeset_id:
        hitl_status = "waiting" if held else "done"
        hitl_output = {
            "changeset_id": changeset_id,
            "snapshot_id": detail.get("snapshot_id"),
            "status": "AwaitingApproval" if held else (detail.get("status") or "Applied"),
            "risk_level": risk,
            "decision": None if held else "auto_applied",
        }
    elif result.get("reason"):
        hitl_status = "skipped"
        hitl_output = {"reason": _excerpt(result.get("reason"), 160)}
    else:
        hitl_status = "skipped"
        hitl_output = {}
    nodes.append(_node("hitl_gate", "HITL Gate", hitl_status, duration_ms=timings.get("apply_ms", 0), output=hitl_output))

    stages = run_stages(result, line, risk_level=risk)
    task_type = str(line.get("task_type") or "schedule")
    domain = (
        "learning" if task_type == "learning"
        else "research" if task_type in {"research", "research_decision"}
        else "schedule" if task_type == "schedule"
        else "collab"
    )
    payload = line.get("payload") if isinstance(line.get("payload"), dict) else {}
    payload_context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    project_id = detail.get("project_id") or payload.get("project_id") or payload_context.get("project_id")
    project_ref = _typed_project_ref(
        detail.get("project_ref") or line.get("project_ref"),
        domain=domain,
        project_id=str(project_id or ""),
    )
    persisted_hint = detail.get("task_persisted", result.get("task_persisted"))
    task_persisted = (
        bool(persisted_hint)
        if persisted_hint is not None
        else bool(result.get("task_id")) and not bool(result.get("held"))
    )
    task_ref = _linked_task_ref(result.get("task_id"), persisted=task_persisted)
    verification_status = str(detail.get("verification_status") or "unverified")
    if verification_status not in _VERIFICATION_STATUSES:
        verification_status = "unverified"
    acceptance_status = str(detail.get("acceptance_status") or "pending")
    if acceptance_status not in _ACCEPTANCE_STATUSES:
        acceptance_status = "pending"
    steps = steps_from_nodes(nodes, task_type=task_type, receipt_ref=detail.get("receipt_ref"))
    return {
        "schema": TRACE_SCHEMA,
        "run_id": run_id,
        "task_type": task_type,
        "domain": domain,
        "idempotency_key": line.get("id") or run_id,
        "trigger": trigger,
        "project_ref": project_ref,
        "task_ref": task_ref,
        "link_state": "linked" if task_ref else "unlinked",
        "status": status_value,
        "run_status": _run_status(status_value),
        "verification_status": verification_status,
        "acceptance_status": acceptance_status,
        "started_at": started,
        "finished_at": finished,
        "total_ms": int(total_ms or 0),
        "changeset_id": changeset_id,
        "risk_level": risk,
        "nodes": nodes,
        "steps": steps,
        "stages": stages,
    }


def _normalize_legacy_run(raw: dict) -> dict:
    """Convert a schema-v1 run (stages only) into a schema-v2 run."""
    run_id = raw.get("run_id") or raw.get("idempotency_key") or "run_unknown"
    stages = [s for s in (raw.get("stages") or []) if isinstance(s, dict)]
    by_stage = {s.get("stage"): s for s in stages}
    applied = "applied" in by_stage
    awaiting = "awaiting_approval" in by_stage
    legacy_map = (
        ("intake_received", "intake", "Intake/Trigger"),
        ("decomposed", "decomposer", "Decomposer"),
        ("handler_proposal", "domain_solver", "Domain Solver"),
    )
    nodes = []
    for stage_name, node_id, role in legacy_map:
        stage = by_stage.get(stage_name)
        nodes.append(
            _node(
                node_id,
                role,
                "done" if stage else "skipped",
                at=(stage or {}).get("at") or raw.get("finished_at") or now_iso(),
                duration_ms=(stage or {}).get("duration_ms", 0),
                output={},
            )
        )
    nodes.append(_node("critic", "Critic", "skipped", output={"verdict": "NotRun", "findings": []}))
    validator = by_stage.get("validator")
    nodes.append(
        _node(
            "validator",
            "Validator",
            "done" if validator else "skipped",
            at=(validator or {}).get("at"),
            duration_ms=(validator or {}).get("duration_ms", 0),
            output={"ok": bool(validator), "risk_level": (validator or {}).get("risk_level") or raw.get("risk_level")},
        )
    )
    gate = by_stage.get("applied") or by_stage.get("awaiting_approval")
    nodes.append(
        _node(
            "hitl_gate",
            "HITL Gate",
            "waiting" if awaiting else ("done" if applied else "skipped"),
            at=(gate or {}).get("at"),
            duration_ms=(gate or {}).get("duration_ms", 0),
            output={
                "changeset_id": (by_stage.get("handler_proposal") or {}).get("changeset_id") or raw.get("changeset_id"),
                "status": "AwaitingApproval" if awaiting else ("Applied" if applied else None),
                "risk_level": (validator or {}).get("risk_level") or raw.get("risk_level"),
                "decision": None if awaiting else ("auto_applied" if applied else None),
            },
        )
    )
    domain = raw.get("domain") or (
        "learning" if raw.get("task_type") == "learning"
        else "research" if raw.get("task_type") in {"research", "research_decision"}
        else "schedule" if (raw.get("task_type") or "schedule") == "schedule"
        else "collab"
    )
    project_ref = _typed_project_ref(
        raw.get("project_ref"),
        domain=domain,
        project_id=str(raw.get("project_id") or ""),
    )
    legacy_task_ref = raw.get("task_ref")
    task_ref = (
        {"kind": "task", "id": str(legacy_task_ref.get("id") or "")}
        if isinstance(legacy_task_ref, dict)
        and legacy_task_ref.get("kind") == "task"
        and _TASK_ID_RE.fullmatch(str(legacy_task_ref.get("id") or ""))
        else None
    )
    status_value = "applied" if applied else ("awaiting_approval" if awaiting else raw.get("status") or "unknown")
    verification_status = str(raw.get("verification_status") or "unverified")
    acceptance_status = str(raw.get("acceptance_status") or "pending")
    return {
        "schema": TRACE_SCHEMA,
        "run_id": run_id,
        "task_type": raw.get("task_type") or "schedule",
        "domain": domain,
        "idempotency_key": raw.get("idempotency_key") or run_id,
        "trigger": raw.get("trigger") if isinstance(raw.get("trigger"), dict) else None,
        "project_ref": project_ref,
        "task_ref": task_ref,
        "link_state": "linked" if task_ref else "unlinked",
        "status": status_value,
        "run_status": _run_status(status_value),
        "verification_status": (
            verification_status if verification_status in _VERIFICATION_STATUSES else "unverified"
        ),
        "acceptance_status": (
            acceptance_status if acceptance_status in _ACCEPTANCE_STATUSES else "pending"
        ),
        "started_at": raw.get("started_at") or raw.get("finished_at") or now_iso(),
        "finished_at": raw.get("finished_at") or "",
        "total_ms": int(raw.get("total_ms") or 0),
        "changeset_id": raw.get("changeset_id") or (by_stage.get("handler_proposal") or {}).get("changeset_id"),
        "risk_level": raw.get("risk_level") or (validator or {}).get("risk_level"),
        "nodes": nodes,
        "steps": steps_from_nodes(nodes, task_type=str(raw.get("task_type") or "schedule")),
        "stages": stages,
    }


def run_stages(result: dict, line: dict, *, risk_level: str | None = None) -> list[dict]:
    """Legacy five-stage summary derived from a process result (kept for compatibility)."""
    at = line.get("ts") or now_iso()
    stages = [{"stage": "intake_received", "status": "done", "at": at, "duration_ms": 0}]
    if result.get("task_id"):
        stages.append({"stage": "decomposed", "status": "done", "at": now_iso(), "duration_ms": 0})
    if result.get("changeset_id"):
        stages.append(
            {
                "stage": "handler_proposal",
                "status": "done",
                "at": now_iso(),
                "duration_ms": 0,
                "changeset_id": result["changeset_id"],
            }
        )
        stages.append(
            {
                "stage": "validator",
                "status": "done",
                "at": now_iso(),
                "duration_ms": 0,
                "risk_level": risk_level,
            }
        )
        stages.append(
            {
                "stage": "awaiting_approval" if result.get("held") else "applied",
                "status": "done" if not result.get("held") else "waiting",
                "at": now_iso(),
                "duration_ms": 0,
            }
        )
    return stages


class TraceRecorder:
    def __init__(self, max_runs: int = MAX_RUNS) -> None:
        try:
            self.max_runs = max(1, int(max_runs or MAX_RUNS))
        except (TypeError, ValueError):
            self.max_runs = MAX_RUNS
        self.runs: list[dict] = []

    @classmethod
    def load(cls, path, max_runs: int = MAX_RUNS) -> "TraceRecorder":
        recorder = cls(max_runs=max_runs)
        try:
            raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return recorder
        runs = raw.get("runs") if isinstance(raw, dict) else None
        if not isinstance(runs, list):
            return recorder
        normalized: list[dict] = []
        seen: set[str] = set()
        for item in runs:
            if not isinstance(item, dict):
                continue
            run = item if item.get("schema") == TRACE_SCHEMA or "nodes" in item else _normalize_legacy_run(item)
            if isinstance(run, dict) and not isinstance(run.get("steps"), list):
                run = {
                    **run,
                    "steps": steps_from_nodes(
                        run.get("nodes"),
                        task_type=str(run.get("task_type") or "schedule"),
                    ),
                }
            if isinstance(run, dict):
                task_ref = run.get("task_ref")
                if not (
                    isinstance(task_ref, dict)
                    and task_ref.get("kind") == "task"
                    and _TASK_ID_RE.fullmatch(str(task_ref.get("id") or ""))
                ):
                    run["task_ref"] = None
                else:
                    run["task_ref"] = task_ref
                run["link_state"] = "linked" if run.get("task_ref") else "unlinked"
                run.setdefault("run_status", _run_status(str(run.get("status") or "")))
                if run.get("verification_status") not in _VERIFICATION_STATUSES:
                    run["verification_status"] = "unverified"
                if run.get("acceptance_status") not in _ACCEPTANCE_STATUSES:
                    run["acceptance_status"] = "pending"
            run_id = str(run.get("run_id") or "")
            if not run_id or run_id in seen:
                continue
            seen.add(run_id)
            normalized.append(run)
        normalized.sort(
            key=lambda row: (str(row.get("finished_at") or ""), str(row.get("started_at") or "")),
            reverse=True,
        )
        recorder.runs = normalized[: recorder.max_runs]
        return recorder

    def record_run(self, run: dict) -> dict:
        run_id = str(run.get("run_id") or "")
        self.runs = [row for row in self.runs if str(row.get("run_id") or "") != run_id]
        self.runs.insert(0, run)
        self.runs = self.runs[: self.max_runs]
        return run

    def record(
        self,
        run_id: str,
        result: dict,
        line: dict,
        *,
        risk_level=None,
        total_ms=0,
        detail=None,
        started_at=None,
    ) -> dict:
        run = build_run(
            run_id,
            result,
            line,
            risk_level=risk_level,
            total_ms=total_ms,
            detail=detail,
            started_at=started_at,
        )
        self.record_run(run)
        return run

    def update_decision(self, changeset_id: str, decision: str, status: str | None = None) -> dict | None:
        """Update the HITL node of the run that owns ``changeset_id``."""
        if not changeset_id:
            return None
        for run in self.runs:
            if run.get("changeset_id") != changeset_id:
                continue
            for node in run.get("nodes") or []:
                if node.get("id") != "hitl_gate":
                    continue
                output = node.setdefault("output", {})
                node["status"] = "done"
                node["at"] = now_iso()
                normalized = str(decision or "").lower()
                if normalized in ("reject", "rejected"):
                    output["decision"] = "rejected"
                    run["status"] = "rejected"
                elif normalized in ("rollback", "rolled_back"):
                    output["decision"] = "rolled_back"
                    run["status"] = "rolled_back"
                else:
                    output["decision"] = "approved"
                    run["status"] = "applied"
                if status:
                    output["status"] = status
            for step in run.get("steps") or []:
                if step.get("step_id") != "hitl_gate":
                    continue
                normalized = str(decision or "").lower()
                step["status"] = "failed" if normalized in ("reject", "rejected") else "succeeded"
                step["at"] = now_iso()
                step.setdefault("output", {})
                step["output"]["decision"] = (
                    "rejected" if normalized in ("reject", "rejected")
                    else "rolled_back" if normalized in ("rollback", "rolled_back")
                    else "approved"
                )
                if status:
                    step["output"]["status"] = status
            run["run_status"] = _run_status(str(run.get("status") or ""))
            return run
        return None

    def write(self, path: pathlib.Path) -> None:
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": TRACE_SCHEMA,
            "generated_at": now_iso(),
            "max_runs": self.max_runs,
            "runs": self.runs[: self.max_runs],
        }
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        last_error = None
        for attempt in range(5):
            try:
                tmp.replace(path)
                return
            except OSError as exc:  # Windows file locks: retry briefly
                last_error = exc
                time.sleep(0.05 * (attempt + 1))
        raise last_error  # type: ignore[misc]
