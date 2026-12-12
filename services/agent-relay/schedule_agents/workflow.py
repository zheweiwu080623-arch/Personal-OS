"""Workflow orchestration for the Mini Collaboration Loop.

State machine: DRAFTING -> VALIDATED -> AWAITING_APPROVAL ->
APPLIED | REJECTED | ROLLED_BACK, plus PAUSED for suspension. Risk-based
hold/release policy lives in Milestone 3; here every non-LOW change is
conservatively held for human decision.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .providers import ProviderRouter
from .roles import CriticAgent, IngestAgent, PlannerAgent


def _load_loop_store():
    root = Path(__file__).resolve().parents[3]
    uos_path = root / "systems" / "university-os"
    if str(uos_path) not in sys.path:
        sys.path.insert(0, str(uos_path))
    from university_os.schedule_loop import store as store_mod
    from university_os.schedule_loop import validator as validator_mod

    return store_mod, validator_mod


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
        store_mod, validator_mod = _load_loop_store()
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
