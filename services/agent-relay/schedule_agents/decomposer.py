"""TaskEnvelope -> TaskDraft decomposition (Phase C entry point).

Only the ``schedule`` branch is implemented for now; it reuses the existing
Ingest path unchanged.  ``code`` / ``document`` / ``video`` return an explicit
``unsupported`` marker instead of silently degrading.
"""

from __future__ import annotations

import dataclasses

from .envelope import TaskEnvelope


@dataclasses.dataclass
class TaskDraft:
    title: str
    deadline: str | None = None
    estimated_minutes: int = 30
    priority: str = "MEDIUM"
    source_index: int = 0

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


class UnsupportedTaskType(ValueError):
    pass


def decompose(envelope: TaskEnvelope, *, ingest=None) -> list[TaskDraft]:
    if envelope.task_type == "schedule":
        if ingest is not None:
            result = ingest([envelope.objective])
            tasks = result.get("tasks", []) if isinstance(result, dict) else (result or [])
            return [
                TaskDraft(
                    title=str(task.get("title") or "").strip(),
                    deadline=task.get("deadline"),
                    estimated_minutes=int(task.get("estimated_minutes") or 30),
                    priority=task.get("priority", "MEDIUM"),
                    source_index=int(task.get("source_index") or 0),
                )
                for task in tasks
            ]
        return [TaskDraft(title=envelope.objective)]
    raise UnsupportedTaskType(envelope.task_type)


def process_envelope(envelope: TaskEnvelope, *, store=None, router=None) -> dict:
    """Pure entry point: decompose without mutating any ledger.

    ``store`` is accepted for call-site symmetry but is intentionally unused —
    this keeps the entry point non-invasive until a dispatcher wires it to the
    loop store.
    """
    del store
    if not isinstance(envelope, TaskEnvelope):
        raise TypeError("process_envelope expects a TaskEnvelope")
    ingest = None
    if router is not None:
        from .roles import IngestAgent

        ingest = IngestAgent(router.for_role("ingest")).ingest
    try:
        drafts = decompose(envelope, ingest=ingest)
    except UnsupportedTaskType as exc:
        return {"ok": False, "task_type": str(exc), "unsupported": True}
    return {
        "ok": True,
        "task_type": envelope.task_type,
        "idempotency_key": envelope.idempotency_key,
        "drafts": [draft.to_dict() for draft in drafts],
    }
