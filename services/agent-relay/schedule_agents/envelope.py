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
TASK_TYPES = ("schedule", "research", "learning", "research_decision", "code", "document", "video")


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
        payload = {"intake_id": key}
        if isinstance(line.get("payload"), dict):
            payload.update(line["payload"])
        if isinstance(line.get("trigger"), dict):
            payload.setdefault("trigger", line["trigger"])
            payload["trigger_name"] = line["trigger"].get("name") or ""
        return cls(
            task_type="schedule",
            source=str(line.get("source") or source),
            objective=text,
            idempotency_key=key,
            requested_capabilities=["schedule-loop"],
            payload=payload,
        )

    @classmethod
    def from_intake_line(cls, line: dict, *, source: str = "cairn") -> "TaskEnvelope":
        """Build an envelope that honours the intake line's ``task_type``.

        Schedule lines keep the exact legacy shape; other registered task
        types (currently ``research``) are routed by the dispatcher.
        """
        task_type = str(line.get("task_type") or "schedule").strip() or "schedule"
        if task_type == "schedule":
            return cls.from_schedule_intake(line, source=source)
        text = str(line.get("text") or "").strip()
        key = line.get("id") or ("it_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:24])
        payload = {"intake_id": key}
        if isinstance(line.get("payload"), dict):
            payload.update(line["payload"])
        if isinstance(line.get("trigger"), dict):
            payload.setdefault("trigger", line["trigger"])
            payload["trigger_name"] = line["trigger"].get("name") or ""
        return cls(
            task_type=task_type,
            source=str(line.get("source") or source),
            objective=text,
            idempotency_key=key,
            requested_capabilities=[task_type],
            payload=payload,
        )
