"""Core data models for the Mini Collaboration Loop.

Field semantics follow the platform contract naming (Project / Task /
ArtifactRef / ChangeSet / Approval / Event) but these are loop-local records,
not platform runtime objects.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import secrets
from typing import Any


EXECUTION_STATUSES = ("Pending", "InProgress", "Completed", "Paused", "Blocked")
ACCEPTANCE_STATUSES = (
    "NotReviewed",
    "PendingReview",
    "Accepted",
    "Rejected",
    "pending",
    "accepted",
    "rejected",
)
TASK_STATUSES = (
    "planned",
    "ready",
    "in_progress",
    "blocked",
    "waiting_review",
    "done",
    "cancelled",
)
RUN_STATUSES = (
    "queued",
    "running",
    "waiting_approval",
    "succeeded",
    "failed",
    "cancelled",
    "blocked",
)
VERIFICATION_STATUSES = ("unverified", "partial", "verified", "rejected", "stale")
ACCEPTANCE_STATUSES_V1 = ("pending", "accepted", "rejected")
PROJECT_REF_KINDS = ("research_project", "learning_project", "engineering_project")
PRIORITIES = ("LOW", "MEDIUM", "HIGH")
RISK_LEVELS = ("LOW", "MEDIUM", "HIGH")
CHANGESET_STATUSES = (
    "Draft",
    "Validated",
    "AwaitingApproval",
    "Approved",
    "Rejected",
    "Applied",
    "RolledBack",
)
EVENT_KINDS = (
    "task_created",
    "block_put",
    "checkpoint_taken",
    "changeset_proposed",
    "changeset_validated",
    "approval_requested",
    "approved",
    "edited_approved",
    "rejected",
    "applied",
    "rolled_back",
    "task_completed",
    "task_postponed",
    "task_status_changed",
    "critic_candidates_recorded",
)


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def uid(prefix: str = "itm") -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def sha256_hex(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest().upper()


def validate_project_ref(value: Any, *, allow_legacy_string: bool = True) -> None:
    """Validate the v1 typed ProjectRef while keeping legacy records readable."""
    if value in (None, ""):
        return
    if isinstance(value, str):
        if allow_legacy_string:
            return
        raise ValueError("project_ref must be a typed {kind,id} reference")
    if not isinstance(value, dict):
        raise ValueError("project_ref must be a typed {kind,id} reference")
    kind = str(value.get("kind") or "")
    ref_id = str(value.get("id") or "").strip()
    if kind not in PROJECT_REF_KINDS or not ref_id:
        raise ValueError("project_ref requires a supported kind and non-empty id")
    if len(ref_id) > 160:
        raise ValueError("project_ref id is too long")


@dataclasses.dataclass
class Task:
    task_id: str
    title: str
    source_ref: dict
    schema: str = "personal-os.task.v1"
    domain: str = ""
    objective: str = ""
    deadline: str | None = None
    estimated_minutes: int = 0
    priority: str = "MEDIUM"
    dependencies: list[str] = dataclasses.field(default_factory=list)
    execution_status: str = "Pending"
    acceptance_status: str = "NotReviewed"
    task_status: str = ""
    verification_status: str = "unverified"
    proposed_by: str = "system"
    task_kind: str = "general"
    project_ref: str | dict = ""
    course_ref: str = ""
    prerequisites: list[str] = dataclasses.field(default_factory=list)
    acceptance_criteria: list[str] = dataclasses.field(default_factory=list)
    artifact_refs: list = dataclasses.field(default_factory=list)
    evidence_refs: list = dataclasses.field(default_factory=list)
    metadata: dict = dataclasses.field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        if self.schema != "personal-os.task.v1":
            raise ValueError(f"invalid task schema: {self.schema}")
        if self.execution_status not in EXECUTION_STATUSES:
            raise ValueError(f"invalid execution_status: {self.execution_status}")
        if self.acceptance_status not in ACCEPTANCE_STATUSES:
            raise ValueError(f"invalid acceptance_status: {self.acceptance_status}")
        if self.priority not in PRIORITIES:
            raise ValueError(f"invalid priority: {self.priority}")
        validate_project_ref(self.project_ref)
        if self.verification_status not in VERIFICATION_STATUSES:
            raise ValueError(f"invalid verification_status: {self.verification_status}")
        self.created_at = self.created_at or utc_now_iso()
        self.updated_at = self.updated_at or self.created_at
        if not self.task_status:
            self.task_status = self._derive_task_status()
        if self.task_status not in TASK_STATUSES:
            raise ValueError(f"invalid task_status: {self.task_status}")

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "Task":
        return cls(**value)

    def canonical_task_status(self) -> str:
        """Project legacy execution state onto the v1 TaskStatus axis."""
        if self.task_status in TASK_STATUSES:
            return self.task_status
        return self._derive_task_status()

    def _derive_task_status(self) -> str:
        if self.acceptance_status == "Accepted" or self.execution_status == "Completed":
            return "done"
        return {
            "Pending": "planned",
            "InProgress": "in_progress",
            "Paused": "blocked",
            "Blocked": "blocked",
        }.get(self.execution_status, "planned")

    def canonical_acceptance_status(self) -> str:
        if self.acceptance_status in ACCEPTANCE_STATUSES_V1:
            return self.acceptance_status
        return {
            "Accepted": "accepted",
            "Rejected": "rejected",
        }.get(self.acceptance_status, "pending")

    def canonical_verification_status(self) -> str:
        return self.verification_status

    def status_axes(self) -> dict:
        """Keep task, verification and acceptance state independent."""
        return {
            "task_status": self.canonical_task_status(),
            "verification_status": self.canonical_verification_status(),
            "acceptance_status": self.canonical_acceptance_status(),
        }


@dataclasses.dataclass
class ScheduleBlock:
    block_id: str
    start_time: str
    end_time: str
    task_id: str | None = None
    is_human_locked: bool = False
    source: str = "agent"
    status: str = "Planned"
    parent_block_id: str | None = None
    task_kind: str = "general"
    course_ref: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "ScheduleBlock":
        return cls(**value)


@dataclasses.dataclass
class ChangeSet:
    changeset_id: str
    base_revision: int
    diff: dict
    risk_level: str = "HIGH"
    proposed_by: str = "planner-agent"
    reasons: list[dict] = dataclasses.field(default_factory=list)
    status: str = "Draft"
    snapshot_id: str | None = None
    decided_at: str | None = None
    decided_by: str | None = None
    decision_note: str | None = None
    created_at: str = ""

    def __post_init__(self) -> None:
        if self.risk_level not in RISK_LEVELS:
            raise ValueError(f"invalid risk_level: {self.risk_level}")
        if self.status not in CHANGESET_STATUSES:
            raise ValueError(f"invalid changeset status: {self.status}")
        self.created_at = self.created_at or utc_now_iso()

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "ChangeSet":
        return cls(**value)


@dataclasses.dataclass
class Checkpoint:
    snapshot_id: str
    taken_at: str
    reason: str
    revision: int
    full_state: dict
    full_state_sha256: str
    created_by: str = "system"

    @classmethod
    def build(
        cls,
        *,
        full_state: dict,
        reason: str,
        revision: int,
        created_by: str = "system",
        snapshot_id: str | None = None,
        taken_at: str | None = None,
    ) -> "Checkpoint":
        taken = taken_at or utc_now_iso()
        return cls(
            snapshot_id=snapshot_id or uid("snap"),
            taken_at=taken,
            reason=reason,
            revision=revision,
            full_state=full_state,
            full_state_sha256=sha256_hex(full_state),
            created_by=created_by,
        )

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class LedgerEvent:
    event_id: str
    ts: str
    kind: str
    actor: str
    refs: dict = dataclasses.field(default_factory=dict)
    payload: dict = dataclasses.field(default_factory=dict)
    prev_event_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in EVENT_KINDS:
            raise ValueError(f"invalid event kind: {self.kind}")

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)
