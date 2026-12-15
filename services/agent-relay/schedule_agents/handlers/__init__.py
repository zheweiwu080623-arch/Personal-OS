"""Phase C2: task-type dispatch and the mandatory ledger commit gate.

Handlers are the ONLY place allowed to mutate the loop ledger.  External
engines (Agno / LangGraph / local) only produce *draft proposals*; every draft
must go through ``commit_draft`` which runs
``propose_changeset -> validate_changeset -> apply_or_hold`` so the deterministic
validator and the human approval inbox can never be bypassed.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import sys
from pathlib import Path
from typing import Protocol

from ..envelope import TaskEnvelope

__all__ = [
    "HandlerResult",
    "ResearchTaskHandler",
    "ResearchDecisionHandler",
    "LearningTaskHandler",
    "ScheduleTaskHandler",
    "TaskDispatcher",
    "TaskHandler",
    "TaskHandlerRegistry",
    "commit_draft",
]


@dataclasses.dataclass
class HandlerResult:
    ok: bool
    task_type: str
    task_id: str | None = None
    changeset_ids: list[str] = dataclasses.field(default_factory=list)
    held: bool = False
    reason: str = ""
    unsupported: bool = False
    detail: dict = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


class TaskHandler(Protocol):
    name: str

    def supports(self, task_type: str) -> bool: ...

    def handle(self, envelope: TaskEnvelope, ctx: dict) -> HandlerResult: ...


class TaskHandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, TaskHandler] = {}

    def register(self, handler: TaskHandler, task_types: list[str] | None = None) -> None:
        types = task_types or [handler.name]
        for task_type in types:
            self._handlers[task_type] = handler

    def resolve(self, task_type: str) -> TaskHandler | None:
        return self._handlers.get(task_type)

    def list(self) -> list[str]:
        return sorted(self._handlers)


class TaskDispatcher:
    def __init__(self, registry: TaskHandlerRegistry | None = None) -> None:
        self.registry = registry or TaskHandlerRegistry()

    def dispatch(self, envelope: TaskEnvelope, ctx: dict | None = None) -> HandlerResult:
        handler = self.registry.resolve(envelope.task_type)
        if handler is None:
            return HandlerResult(
                ok=False,
                task_type=envelope.task_type,
                unsupported=True,
                reason=f"no handler registered for task_type {envelope.task_type!r}",
            )
        return handler.handle(envelope, ctx or {})


def _load_loop_modules():
    root = Path(__file__).resolve().parents[3]
    uos_path = root / "systems" / "university-os"
    if str(uos_path) not in sys.path:
        sys.path.insert(0, str(uos_path))
    from university_os.schedule_loop import policy as policy_mod
    from university_os.schedule_loop import store as store_mod
    from university_os.schedule_loop import validator as validator_mod

    return store_mod, validator_mod, policy_mod


def commit_draft(
    store,
    draft: dict,
    *,
    actor: str,
    buffer_minutes: int = 180,
) -> dict:
    """The single mandatory gate for engine-produced drafts.

    Returns the stored changeset record (Applied or AwaitingApproval) after the
    deterministic validator and risk-based HITL policy have run.
    """
    store_mod, validator_mod, policy_mod = _load_loop_modules()
    diff = draft.get("diff") or {"added": [], "moved": [], "removed": []}
    changeset_id = draft.get("changeset_id") or (
        f"cs_{store.revision()}_{int(dt.datetime.now(dt.timezone.utc).timestamp())}"
    )
    snapshot = store.checkpoint(f"engine draft by {actor}", actor=actor)
    changeset = {
        "changeset_id": changeset_id,
        "base_revision": store.revision(),
        "diff": diff,
        "risk_level": "HIGH",
        "proposed_by": actor,
        "reasons": draft.get("reasons") or [],
        "snapshot_id": snapshot["snapshot_id"],
    }
    validation = validator_mod.validate_changeset(
        changeset, store.list_tasks(), store.list_blocks(), buffer_minutes=buffer_minutes
    )
    changeset["risk_level"] = validation["risk_level"]
    store.propose_changeset(changeset, actor=actor)
    policy_mod.apply_or_hold(store, changeset, validation, actor=actor)
    return store.get_changeset(changeset_id) or changeset


from .schedule import ScheduleTaskHandler  # noqa: E402  (imported last to avoid a cycle)
from .research import ResearchTaskHandler  # noqa: E402  (imported last to avoid a cycle)
from .research_decision import ResearchDecisionHandler  # noqa: E402
from .learning import LearningTaskHandler  # noqa: E402
