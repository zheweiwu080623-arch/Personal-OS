"""ScheduleTaskHandler: the first registered handler.

It reuses the existing, fully-safe ``ScheduleLoopWorkflow`` ingestion path so
the schedule task type keeps the deterministic validator and HITL inbox as its
only ledger commit path.
"""

from __future__ import annotations

from ..envelope import TaskEnvelope
from . import HandlerResult
from ..workflow import ScheduleLoopWorkflow


class ScheduleTaskHandler:
    name = "schedule"

    def supports(self, task_type: str) -> bool:
        return task_type == self.name

    def handle(self, envelope: TaskEnvelope, ctx: dict) -> HandlerResult:
        store = ctx.get("store")
        router = ctx.get("router")
        offline = bool(ctx.get("offline", False))
        if store is None or router is None:
            return HandlerResult(ok=False, task_type=self.name, reason="store and router are required")
        workflow = ScheduleLoopWorkflow(store, router)
        payload = envelope.payload if isinstance(envelope.payload, dict) else {}
        trigger = payload.get("trigger") if isinstance(payload.get("trigger"), dict) else {}
        trigger_name = trigger.get("name") or payload.get("trigger_name") or ""
        if trigger_name == "schedule_patrol":
            result = workflow.patrol_unscheduled(
                horizon_hours=payload.get("horizon_hours", 48),
                now=ctx.get("now"),
                tz=ctx.get("tz", "+08:00"),
                offline=offline,
            )
        else:
            line = {
                "schema": "personal-os.schedule-loop.intake.v1",
                "id": envelope.idempotency_key,
                "ts": ctx.get("ts", ""),
                "source": envelope.source,
                "text": envelope.objective,
            }
            result = workflow.process_intake_line(line, offline=offline)
        changeset_id = result.get("changeset_id")
        return HandlerResult(
            ok=bool(result.get("task_id")) and not result.get("duplicate", True),
            task_type=self.name,
            task_id=result.get("task_id"),
            changeset_ids=[changeset_id] if changeset_id else [],
            held=bool(result.get("held")),
            reason=result.get("reason", ""),
            detail=result.get("detail") or {},
        )
