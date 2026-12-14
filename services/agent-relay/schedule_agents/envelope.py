"""Generic TaskEnvelope for Phase C multi-agent dispatch.

The envelope is a *contract*, not a runtime object: it names the task type,
source, objective, context references, constraints and requested capabilities
so a future dispatcher can route ``schedule`` / ``code`` / ``document`` /
``video`` work without every consumer parsing its own input shape.
"""

from __future__ import annotations

import dataclasses
import hashlib

ENVELOPE_SCHEMA = "personal-os.task-envelope.v1"
TASK_TYPES = ("schedule", "code", "document", "video")


@dataclasses.dataclass
class TaskEnvelope:
    task_type: str
    source: str
    objective: str
    idempotency_key: str
    context_refs: list[str] = dataclasses.field(default_factory=list)
    constraints: list[str] = dataclasses.field(default_factory=list)
    requested_capabilities: list[str] = dataclasses.field(default_factory=list)
    payload: dict = dataclasses.field(default_factory=dict)
    schema: str = ENVELOPE_SCHEMA

    def __post_init__(self) -> None:
        if self.task_type not in TASK_TYPES:
            raise ValueError(
                f"unknown task_type {self.task_type!r} (allowed: {', '.join(TASK_TYPES)})"
            )

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "TaskEnvelope":
        allowed = {field.name for field in dataclasses.fields(cls)}
        return cls(**{key: val for key, val in value.items() if key in allowed})

    @classmethod
    def from_schedule_intake(cls, line: dict, *, source: str = "cairn") -> "TaskEnvelope":
        text = str(line.get("text") or "").strip()
        key = line.get("id") or ("it_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:24])
        return cls(
            task_type="schedule",
            source=source,
            objective=text,
            idempotency_key=key,
            requested_capabilities=["schedule-loop"],
            payload={"intake_id": key},
        )
