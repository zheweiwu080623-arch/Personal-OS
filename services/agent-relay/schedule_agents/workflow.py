"""Workflow orchestration for the Mini Collaboration Loop.

State machine: DRAFTING -> VALIDATED -> AWAITING_APPROVAL ->
APPLIED | REJECTED | ROLLED_BACK, plus PAUSED for suspension. Risk-based
hold/release policy lives in Milestone 3; here every non-LOW change is
conservatively held for human decision.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

from .ids import deterministic_changeset_id, deterministic_task_id
from .providers import ProviderRouter
from .roles import CriticAgent, IngestAgent, PlannerAgent, ingest_offline, parse_iso, review_schedule_plan_offline


def _load_loop_store():
    root = Path(__file__).resolve().parents[3]
    uos_path = root / "systems" / "university-os"
    if str(uos_path) not in sys.path:
        sys.path.insert(0, str(uos_path))
    from university_os.schedule_loop import policy as policy_mod
    from university_os.schedule_loop import store as store_mod
    from university_os.schedule_loop import validator as validator_mod

    return store_mod, validator_mod, policy_mod


class ScheduleLoopWorkflow:
    STATES = (
        "DRAFTING",
        "VALIDATED",
        "AWAITING_APPROVAL",
        "APPLIED",
        "REJECTED",
        "PAUSED",
        "ROLLED_BACK",
    )

    def __init__(
        self,
        store,
        router: ProviderRouter,
        *,
        buffer_minutes: int = 180,
        uid_factory=None,
    ):
        self.store = store
        self.router = router
        self.buffer_minutes = buffer_minutes
        self.uid = uid_factory or (lambda prefix: f"{prefix}_flow")
        self.ingest_agent = IngestAgent(router.for_role("ingest"))
        self.planner_agent = PlannerAgent(router.for_role("planner"))
        self.critic_agent = CriticAgent(router.for_role("critic"))

    # ---- workflow state ---------------------------------------------
    def state(self) -> str:
        return self.store.get_meta("workflow_state") or "DRAFTING"

    def _set_state(self, value: str) -> None:
        if value not in self.STATES:
            raise ValueError(f"invalid workflow state: {value}")
        self.store.set_meta("workflow_state", value)

    def suspend(self, reason: str, *, actor: str = "system") -> dict:
        self._set_state("PAUSED")
        self.store.set_meta("suspend_reason", reason)
        self.store.append_event("approval_requested", actor, payload={"reason": reason})
        return {"state": "PAUSED", "reason": reason}

    def resume(self, *, actor: str = "human") -> dict:
        if self.state() != "PAUSED":
            return {"state": self.state(), "resumed": False}
        self._set_state("VALIDATED")
        self.store.append_event("changeset_validated", actor)
        return {"state": "VALIDATED", "resumed": True}

    # ---- ingest -----------------------------------------------------
    def ingest(self, raw_texts: list[str], *, actor: str = "ingest-agent") -> dict:
        result = self.ingest_agent.ingest(raw_texts)
        created = []
        for spec in result.get("tasks", []):
            record = self.store.create_task(
                {
                    "task_id": self.uid("task"),
                    "title": spec["title"],
                    "source_ref": spec["source_ref"],
                    "deadline": spec.get("deadline"),
                    "estimated_minutes": spec.get("estimated_minutes", 0),
                    "priority": spec.get("priority", "MEDIUM"),
                    "proposed_by": actor,
                }
            )
            created.append(record)
        return {"ok": result.get("ok", bool(created)), "tasks": created}

    # ---- plan -------------------------------------------------------
    def plan(self, *, actor: str = "planner-agent") -> dict:
        _, validator_mod, _ = _load_loop_store()
        tasks = self.store.list_tasks()
        blocks = self.store.list_blocks()
        result = self.planner_agent.plan(tasks, blocks)
        if result.get("fallback_used") or not result["diff"].get("added"):
            result = self.planner_agent.deterministic_fallback(tasks, blocks)
        snapshot = self.store.checkpoint(
            f"before changeset proposed by {actor}",
            actor=actor,
        )
        changeset = {
            "changeset_id": self.uid("cs"),
            "base_revision": self.store.revision(),
            "diff": result["diff"],
            "risk_level": "HIGH",
            "proposed_by": actor,
            "reasons": result.get("reasons", []),
            "snapshot_id": snapshot["snapshot_id"],
        }
        validation = validator_mod.validate_changeset(
            changeset, tasks, blocks, buffer_minutes=self.buffer_minutes
        )
        changeset["risk_level"] = validation["risk_level"]
        self.store.propose_changeset(changeset, actor=actor)
        if validation["ok"] and validation["risk_level"] == "LOW":
            self.store.update_changeset(
                changeset["changeset_id"], {"status": "Validated"}
            )
            self._set_state("VALIDATED")
        else:
            self.store.update_changeset(
                changeset["changeset_id"], {"status": "AwaitingApproval"}
            )
            self._set_state("AWAITING_APPROVAL")
        return {
            "changeset": changeset,
            "validation": {
                "ok": validation["ok"],
                "risk_level": validation["risk_level"],
                "errors": validation["errors"],
                "warnings": validation["warnings"],
            },
            "state": self.state(),
        }

    # ---- decide -----------------------------------------------------
    def decide(
        self,
        changeset_id: str,
        decision: str,
        *,
        actor: str = "human",
        decision_note: str = "",
        edited_diff: dict | None = None,
    ) -> dict:
        if decision == "approve":
            self.store.apply_changeset(
                changeset_id,
                decided_by=actor,
                decision_note=decision_note,
            )
            self.store.append_event(
                "approved", actor, refs={"changeset_id": changeset_id}
            )
            self._set_state("APPLIED")
        elif decision == "reject":
            self.store.update_changeset(
                changeset_id,
                {
                    "status": "Rejected",
                    "decided_at": self.store._now(),
                    "decided_by": actor,
                    "decision_note": decision_note,
                },
            )
            self.store.append_event(
                "rejected", actor, refs={"changeset_id": changeset_id}
            )
            self._set_state("REJECTED")
        else:
            raise ValueError(f"unknown decision: {decision}")
        return {"state": self.state(), "changeset_id": changeset_id}

    # ---- critic -----------------------------------------------------
    def review(self, actual_events: list[dict]) -> dict:
        return self.critic_agent.review(self.store.list_blocks(), actual_events)

    def rollback(self, snapshot_id: str, *, actor: str = "human") -> dict:
        result = self.store.rollback(snapshot_id, actor=actor)
        self._set_state("ROLLED_BACK")
        return result

    # ---- resident-loop entry points (single orchestration owner) -----
    def process_intake_line(
        self,
        line: dict,
        *,
        offline: bool = False,
        now=None,
        tz: str = "+08:00",
    ) -> dict:
        """Deterministic, idempotent ingestion used by the resident loop."""
        store_mod, validator_mod, policy_mod = _load_loop_store()
        del store_mod
        started = time.time()
        timings = {"decompose_ms": 0, "plan_ms": 0, "validate_ms": 0, "apply_ms": 0}
        if callable(now):
            now_fn = now
        elif now:
            now_fn = lambda: now  # noqa: E731 - accept an ISO string for deterministic callers
        else:
            now_fn = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        text = str(line.get("text") or "").strip()
        intake_id = line.get("id") or hashlib.sha256(text.encode("utf-8")).hexdigest()
        source_id = f"ingest:{intake_id}"
        existing_tasks = [
            task
            for task in self.store.list_tasks()
            if (task.get("source_ref") or {}).get("source_id") == source_id
        ]

        specs = []
        fallback_used = True
        if offline:
            specs = ingest_offline(text, split_multi=bool(line.get("split_multi")))
        else:
            ingest = IngestAgent(self.router.for_role("ingest"), now=now_fn, tz=tz)
            result = ingest.ingest([text])
            specs = result.get("tasks") or []
            fallback_used = not specs
            if not specs:
                specs = ingest_offline(text, split_multi=bool(line.get("split_multi")))

        def detail(extra=None):
            base = {
                "proposed_by": "planner-agent",
                "decomposer_agent": "ingest-agent",
                "tasks": [
                    {
                        "title": spec.get("title"),
                        "deadline": spec.get("deadline"),
                        "estimated_minutes": int(spec.get("estimated_minutes") or 30),
                        "priority": spec.get("priority", "MEDIUM"),
                    }
                    for spec in specs
                    if isinstance(spec, dict)
                ],
                "timings": dict(timings),
            }
            if extra:
                base.update(extra)
            return base

        if not specs:
            timings["decompose_ms"] = int((time.time() - started) * 1000)
            return {"task_id": None, "changeset_id": None, "duplicate": False, "reason": "no-tasks", "detail": detail()}

        first_task_id = deterministic_task_id(f"{intake_id}:0")
        preexisting_ids = {task["task_id"] for task in existing_tasks}
        new_task_ids = []
        # Use the spec's ordinal inside this intake so multiple tasks extracted
        # from one notice never collide on a shared source_index (0).
        for position, spec in enumerate(specs):
            task_id = deterministic_task_id(f"{intake_id}:{position}")
            if task_id in preexisting_ids or self.store.get_task(task_id):
                continue
            self.store.create_task(
                {
                    "task_id": task_id,
                    "title": spec.get("title", "").strip() or "untitled intake",
                    "source_ref": {
                        "source_id": source_id,
                        "raw_excerpt": text[:300],
                        "captured_at": line.get("ts", ""),
                    },
                    "deadline": spec.get("deadline"),
                    "estimated_minutes": int(spec.get("estimated_minutes") or 30),
                    "priority": spec.get("priority", "MEDIUM"),
                    "proposed_by": "ingest-agent",
                }
            )
            new_task_ids.append(task_id)
        timings["decompose_ms"] = int((time.time() - started) * 1000)

        plan_started = time.time()
        planner = PlannerAgent(self.router.for_role("planner"), now=now_fn, tz=tz)
        plan = (
            planner.plan(self.store.list_tasks(), self.store.list_blocks())
            if not offline
            else {"diff": {"added": [], "moved": [], "removed": []}}
        )
        if offline or plan.get("fallback_used") or not plan["diff"].get("added"):
            plan = planner.deterministic_fallback(
                self.store.list_tasks(), self.store.list_blocks(), now=now_fn()
            )
        diff = plan["diff"]
        timings["plan_ms"] = int((time.time() - plan_started) * 1000)
        if not (diff.get("added") or diff.get("moved") or diff.get("removed")):
            return {
                "task_id": first_task_id,
                "changeset_id": None,
                "duplicate": not new_task_ids,
                "reason": "empty-diff",
                "detail": detail({"diff": diff, "reasons": plan.get("reasons", [])}),
            }

        changeset_id = deterministic_changeset_id(self.store.revision(), diff)
        record = self.store.get_changeset(changeset_id)
        if record is not None:
            if record["status"] == "Draft":
                validate_started = time.time()
                validation = validator_mod.validate_changeset(
                    record, self.store.list_tasks(), self.store.list_blocks()
                )
                timings["validate_ms"] = int((time.time() - validate_started) * 1000)
                apply_started = time.time()
                policy_mod.apply_or_hold(self.store, record, validation, actor="runner")
                timings["apply_ms"] = int((time.time() - apply_started) * 1000)
                recovered = self.store.get_changeset(changeset_id) or record
                return {
                    "task_id": first_task_id,
                    "changeset_id": changeset_id,
                    "duplicate": False,
                    "recovered_draft": True,
                    "held": recovered.get("status") == "AwaitingApproval",
                    "detail": detail(
                        {
                            "diff": recovered.get("diff") or diff,
                            "reasons": recovered.get("reasons") or plan.get("reasons", []),
                            "validation": validation,
                            "critic_review": review_schedule_plan_offline(validation, diff),
                            "risk_level": recovered.get("risk_level") or validation.get("risk_level"),
                            "snapshot_id": recovered.get("snapshot_id"),
                            "status": recovered.get("status"),
                        }
                    ),
                }
            return {
                "task_id": first_task_id,
                "changeset_id": changeset_id,
                "duplicate": True,
                "existing_status": record["status"],
                "held": record["status"] == "AwaitingApproval",
                "detail": detail(
                    {
                        "diff": record.get("diff") or diff,
                        "reasons": record.get("reasons") or plan.get("reasons", []),
                        "risk_level": record.get("risk_level"),
                        "snapshot_id": record.get("snapshot_id"),
                        "status": record.get("status"),
                    }
                ),
            }

        apply_started = time.time()
        snapshot = self.store.checkpoint(f"before intake {intake_id}", actor="runner")
        changeset = {
            "changeset_id": changeset_id,
            "base_revision": self.store.revision(),
            "diff": diff,
            "risk_level": "HIGH",
            "proposed_by": "planner-agent",
            "reasons": plan.get("reasons", []),
            "snapshot_id": snapshot["snapshot_id"],
        }
        validate_started = time.time()
        validation = validator_mod.validate_changeset(
            changeset, self.store.list_tasks(), self.store.list_blocks()
        )
        timings["validate_ms"] = int((time.time() - validate_started) * 1000)
        changeset["risk_level"] = validation["risk_level"]
        self.store.propose_changeset(changeset, actor="planner-agent")
        policy_mod.apply_or_hold(self.store, changeset, validation, actor="runner")
        record = self.store.get_changeset(changeset_id) or changeset
        applied = record.get("status") == "Applied"
        timings["apply_ms"] = int((time.time() - apply_started) * 1000)
        return {
            "task_id": first_task_id,
            "changeset_id": changeset_id,
            "duplicate": False,
            "created_tasks": new_task_ids,
            "fallback_used": fallback_used,
            "held": not applied,
            "detail": detail(
                {
                    "diff": diff,
                    "reasons": plan.get("reasons", []),
                    "validation": {
                        "ok": validation["ok"],
                        "risk_level": validation["risk_level"],
                        "errors": validation["errors"],
                        "warnings": validation["warnings"],
                    },
                    "critic_review": review_schedule_plan_offline(validation, diff),
                    "risk_level": record.get("risk_level"),
                    "snapshot_id": snapshot["snapshot_id"],
                    "status": record.get("status"),
                }
            ),
        }

    def patrol_unscheduled(
        self,
        *,
        horizon_hours: int = 48,
        now=None,
        tz: str = "+08:00",
        limit: int = 20,
        offline: bool = False,
    ) -> dict:
        """Schedule-patrol trigger: propose blocks for unscheduled upcoming tasks.

        Uses the same checkpoint -> propose(base_revision) -> deterministic
        validate -> apply_or_hold gate as manual intake; existing blocks are
        never moved or removed.
        """
        _, validator_mod, policy_mod = _load_loop_store()
        started = time.time()
        timings = {"decompose_ms": 0, "plan_ms": 0, "validate_ms": 0, "apply_ms": 0}
        if callable(now):
            now_fn = now
        elif now:
            now_fn = lambda: now  # noqa: E731 - accept an ISO string for deterministic callers
        else:
            now_fn = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        now_text = now_fn()
        now_dt = parse_iso(now_text) or dt.datetime.now(dt.timezone.utc)
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=dt.timezone.utc)
        try:
            horizon = max(6, min(168, int(horizon_hours or 48)))
        except (TypeError, ValueError):
            horizon = 48
        end = now_dt + dt.timedelta(hours=horizon)
        blocks_before = self.store.list_blocks()
        scheduled_ids = {block.get("task_id") for block in blocks_before if block.get("task_id")}
        selected = []
        for task in self.store.list_tasks():
            if task.get("task_id") in scheduled_ids:
                continue
            if task.get("execution_status") not in ("Pending", "InProgress", "Blocked"):
                continue
            deadline = parse_iso(task.get("deadline"))
            if deadline is None:
                continue
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=now_dt.tzinfo)
            if now_dt <= deadline <= end:
                selected.append(task)
        selected.sort(key=lambda task: str(task.get("deadline") or ""))
        selected = selected[: max(1, int(limit or 20))]
        selected_ids = {task["task_id"] for task in selected}

        def detail(extra=None):
            base = {
                "proposed_by": "trigger:schedule-patrol",
                "decomposer_agent": "trigger.schedule_patrol",
                "tasks": [
                    {
                        "title": task.get("title"),
                        "deadline": task.get("deadline"),
                        "estimated_minutes": task.get("estimated_minutes"),
                        "priority": task.get("priority"),
                    }
                    for task in selected
                ],
                "timings": dict(timings),
            }
            if extra:
                base.update(extra)
            return base

        if not selected:
            return {
                "task_id": None,
                "changeset_id": None,
                "duplicate": False,
                "noop": True,
                "reason": "nothing-to-schedule",
                "detail": detail({"status": "noop", "diff": {"added": [], "moved": [], "removed": []}, "reasons": []}),
            }
        timings["decompose_ms"] = int((time.time() - started) * 1000)
        plan_started = time.time()
        planner = PlannerAgent(self.router.for_role("planner"), now=now_fn, tz=tz)
        plan = (
            planner.plan(selected, blocks_before)
            if not offline
            else {"diff": {"added": [], "moved": [], "removed": []}}
        )
        diff = {
            "added": [
                block
                for block in (plan.get("diff") or {}).get("added", [])
                if isinstance(block, dict) and block.get("task_id") in selected_ids and block.get("block_id")
            ],
            "moved": [],
            "removed": [],
        }
        fallback_used = bool(plan.get("fallback_used")) or offline
        if not diff["added"]:
            fallback = planner.deterministic_fallback(selected, blocks_before, now=now_text)
            diff = {
                "added": [
                    block
                    for block in fallback["diff"].get("added", [])
                    if block.get("task_id") in selected_ids
                ],
                "moved": [],
                "removed": [],
            }
            reasons = fallback.get("reasons", [])
            fallback_used = True
        else:
            reasons = plan.get("reasons", [])
        timings["plan_ms"] = int((time.time() - plan_started) * 1000)
        if not diff["added"]:
            return {
                "task_id": selected[0]["task_id"],
                "changeset_id": None,
                "duplicate": False,
                "noop": True,
                "reason": "empty-diff",
                "detail": detail({"status": "noop", "diff": diff, "reasons": reasons}),
            }
        changeset_id = deterministic_changeset_id(self.store.revision(), diff)
        record = self.store.get_changeset(changeset_id)
        if record is not None:
            if record["status"] == "Draft":
                validation = validator_mod.validate_changeset(
                    record, self.store.list_tasks(), blocks_before, buffer_minutes=self.buffer_minutes
                )
                policy_mod.apply_or_hold(self.store, record, validation, actor="runner")
                recovered = self.store.get_changeset(changeset_id) or record
                return {
                    "task_id": selected[0]["task_id"],
                    "changeset_id": changeset_id,
                    "duplicate": False,
                    "recovered_draft": True,
                    "held": recovered.get("status") == "AwaitingApproval",
                    "detail": detail(
                        {
                            "diff": recovered.get("diff") or diff,
                            "reasons": recovered.get("reasons") or reasons,
                            "validation": validation,
                            "critic_review": review_schedule_plan_offline(validation, diff),
                            "risk_level": recovered.get("risk_level") or validation.get("risk_level"),
                            "snapshot_id": recovered.get("snapshot_id"),
                            "status": recovered.get("status"),
                        }
                    ),
                }
            return {
                "task_id": selected[0]["task_id"],
                "changeset_id": changeset_id,
                "duplicate": True,
                "existing_status": record["status"],
                "held": record["status"] == "AwaitingApproval",
                "detail": detail(
                    {
                        "diff": record.get("diff") or diff,
                        "reasons": record.get("reasons") or reasons,
                        "risk_level": record.get("risk_level"),
                        "snapshot_id": record.get("snapshot_id"),
                        "status": record.get("status"),
                    }
                ),
            }
        apply_started = time.time()
        snapshot = self.store.checkpoint("before schedule patrol", actor="runner")
        changeset = {
            "changeset_id": changeset_id,
            "base_revision": self.store.revision(),
            "diff": diff,
            "risk_level": "HIGH",
            "proposed_by": "trigger:schedule-patrol",
            "reasons": reasons or [{"title": "定时巡检：未来未排程任务", "evidence_refs": sorted(selected_ids)}],
            "snapshot_id": snapshot["snapshot_id"],
        }
        validate_started = time.time()
        validation = validator_mod.validate_changeset(
            changeset, self.store.list_tasks(), blocks_before, buffer_minutes=self.buffer_minutes
        )
        timings["validate_ms"] = int((time.time() - validate_started) * 1000)
        changeset["risk_level"] = validation["risk_level"]
        self.store.propose_changeset(changeset, actor="trigger:schedule-patrol")
        policy_mod.apply_or_hold(self.store, changeset, validation, actor="runner")
        record = self.store.get_changeset(changeset_id) or changeset
        applied = record.get("status") == "Applied"
        timings["apply_ms"] = int((time.time() - apply_started) * 1000)
        return {
            "task_id": selected[0]["task_id"],
            "changeset_id": changeset_id,
            "duplicate": False,
            "created_tasks": [],
            "fallback_used": fallback_used,
            "held": not applied,
            "detail": detail(
                {
                    "diff": diff,
                    "reasons": changeset["reasons"],
                    "validation": {
                        "ok": validation["ok"],
                        "risk_level": validation["risk_level"],
                        "errors": validation["errors"],
                        "warnings": validation["warnings"],
                    },
                    "critic_review": review_schedule_plan_offline(validation, diff),
                    "risk_level": record.get("risk_level"),
                    "snapshot_id": snapshot["snapshot_id"],
                    "status": record.get("status"),
                }
            ),
        }

    def apply_decision(self, payload: dict) -> dict:
        """Apply one human decision from the inbox; returns ``ok`` for callers
        to decide whether the inbox file can be deleted."""
        store_mod, _validator, _policy = _load_loop_store()
        decision = payload.get("decision")
        if decision == "approve":
            changeset_id = payload.get("changeset_id")
            if not changeset_id:
                return {"ok": False, "reason": "missing-changeset-id"}
            try:
                if payload.get("edited_diff"):
                    result = self.store.apply_edited_changeset(
                        changeset_id,
                        payload["edited_diff"],
                        decided_by="human",
                        decision_note=payload.get("note", ""),
                    )
                    if not result.get("ok"):
                        self.store.append_event(
                            "approval_requested",
                            actor="human",
                            refs={"changeset_id": changeset_id},
                            payload={
                                "edited_approve_invalid": True,
                                "errors": result.get("errors"),
                            },
                        )
                    return result
                self.store.apply_changeset(
                    changeset_id,
                    decided_by="human",
                    decision_note=payload.get("note", ""),
                )
                return {"ok": True, "changeset_id": changeset_id}
            except store_mod.RevisionConflict as exc:
                self.store.append_event(
                    "approval_requested",
                    actor="human",
                    refs={"changeset_id": changeset_id},
                    payload={"stale_approval": True, "detail": str(exc)},
                )
                return {"ok": False, "stale_approval": True, "changeset_id": changeset_id}
        if decision == "reject":
            changeset_id = payload.get("changeset_id")
            record = self.store.get_changeset(changeset_id)
            if not record:
                return {"ok": False, "reason": "unknown-changeset"}
            record.update(
                {
                    "status": "Rejected",
                    "decided_by": "human",
                    "decided_at": self.store._now(),
                    "decision_note": payload.get("note", ""),
                }
            )
            self.store.update_changeset(changeset_id, record)
            return {"ok": True, "changeset_id": changeset_id}
        if decision == "rollback":
            snapshot_id = payload.get("snapshot_id")
            if not snapshot_id:
                return {"ok": False, "reason": "missing-snapshot-id"}
            self.store.rollback(snapshot_id, actor="human")
            return {"ok": True}
        return {"ok": False, "reason": "unknown-decision"}
