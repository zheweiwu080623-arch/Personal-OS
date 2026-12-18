"""Task 2 Transaction Domain: StateChangeSet, approval, receipts and recovery."""

from __future__ import annotations

import copy
import json
import pathlib
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from .calendar_schedule import CalendarScheduleOwner
from .learning import LearningWorkspace, _file_lock
from .learning_assessments import LearningAssessmentOwner
from .store import JsonlLog, _read_json, _write_json, now_iso, uid
from .task2_contracts import (
    ACTION_RECEIPT_SCHEMA,
    ApprovalRequired,
    IdempotencyConflict,
    NeedsContext,
    OWNER_COMMAND_SCHEMA,
    RECOVERY_SCHEMA,
    RevisionConflict,
    STATE_CHANGE_SET_SCHEMA,
    Task2Error,
    VERIFICATION_SCHEMA,
    canonical_json,
    deterministic_id,
    sha256_json,
)


STORE_SCHEMA = "uos.task2.transaction-store.v1"
FINAL_STATUSES = {"APPLIED", "PARTIAL", "FAILED", "REJECTED", "NEEDS_CONTEXT", "CANCELLED"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class TransactionStore:
    def __init__(self, data_dir):
        self.base = pathlib.Path(data_dir)
        self.path = self.base / "store" / "task2_transactions.json"
        self.log = JsonlLog(self.base / "events" / "task2_transactions.jsonl")
        self.lock_path = self.base / "store" / "task2_transactions.lock"
        self.thread_lock = threading.RLock()

    @staticmethod
    def empty() -> dict:
        return {
            "schema": STORE_SCHEMA,
            "revision": 0,
            "change_sets": [],
            "receipts": [],
            "verifications": [],
            "recoveries": [],
            "updated_at": now_iso(),
        }

    def load(self) -> dict:
        state = _read_json(self.path, None)
        if not isinstance(state, dict) or state.get("schema") != STORE_SCHEMA:
            state = self.empty()
        for key in ("change_sets", "receipts", "verifications", "recoveries"):
            state.setdefault(key, [])
        state.setdefault("revision", 0)
        return copy.deepcopy(state)

    def mutate(self, callback, event_factory):
        with self.thread_lock, _file_lock(self.lock_path):
            previous = self.load()
            state = copy.deepcopy(previous)
            result = callback(state)
            state["revision"] = int(state.get("revision") or 0) + 1
            state["updated_at"] = now_iso()
            _write_json(self.path, state)
            event = event_factory(result, state)
            if event:
                event.setdefault("event_id", uid("t2evt"))
                event.setdefault("occurred_at", now_iso())
                try:
                    self.log.append(event)
                except Exception:
                    _write_json(self.path, previous)
                    raise
            return copy.deepcopy(result), state


class Task2TransactionDomain:
    """Coordinates UOS owners; it never writes their private files directly."""

    def __init__(self, data_dir):
        self.data_dir = pathlib.Path(data_dir)
        self.store = TransactionStore(self.data_dir)
        self.learning_workspace = LearningWorkspace(self.data_dir / "personal")
        self.learning_workspace.initialize()
        self.learning = LearningAssessmentOwner(self.learning_workspace)
        self.calendar = CalendarScheduleOwner(self.data_dir / "personal" / "schedule_loop")

    def close(self) -> None:
        self.calendar.close()

    @staticmethod
    def _find(rows: list[dict], key: str, value: str) -> dict | None:
        return next((row for row in rows if row.get(key) == value), None)

    def _mapping_target(self, mapping: dict | None, expected_kind: str) -> dict | None:
        if not isinstance(mapping, dict):
            return None
        status = str(mapping.get("status") or "unresolved").lower()
        if status != "resolved":
            raise NeedsContext(
                f"mapping is {status}; explicit resolved mapping is required",
                detail={"mapping": mapping},
            )
        target = mapping.get("target_ref") or {}
        if not target.get("owner") or not target.get("kind") or not target.get("id"):
            raise NeedsContext("resolved mapping lacks a complete target_ref")
        if target.get("kind") != expected_kind:
            raise NeedsContext(
                f"mapping target kind {target.get('kind')} does not match {expected_kind}"
            )
        return target

    @staticmethod
    def _artifact_refs(event: dict) -> list[dict]:
        rows = event.get("artifact_refs") if isinstance(event.get("artifact_refs"), list) else []
        out = []
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            version_id = str(row.get("version_id") or "").strip()
            if not version_id or version_id in seen:
                continue
            digest = str(row.get("content_sha256") or "").strip().upper()
            if len(digest) != 64:
                continue
            seen.add(version_id)
            out.append({
                "artifact_id": str(row.get("artifact_id") or "")[:160],
                "version_id": version_id[:160],
                "content_sha256": digest,
                "filename": str(row.get("filename") or "")[:260],
                "version": str(row.get("version") or "")[:240],
            })
        return out

    def _base_change_set(self, event: dict, correlation: str, status: str, operations: list[dict], **extra):
        timestamp = now_iso()
        change_set_id = deterministic_id("scs", {"source_event_id": event.get("source_event_id")})
        return {
            "schema": STATE_CHANGE_SET_SCHEMA,
            "change_set_id": change_set_id,
            "correlation_id": correlation,
            "source_event_id": str(event.get("source_event_id") or ""),
            "status": status,
            "revision": 1,
            "operations": operations,
            "approval": extra.pop("approval", None),
            "context": extra.pop("context", {}),
            "created_at": timestamp,
            "updated_at": timestamp,
            **extra,
        }

    def _needs_context(self, event: dict, correlation: str, reason: str, *, mapping=None) -> dict:
        operation = {
            "operation_id": "op_needs_context",
            "owner": "uos.learning",
            "target_ref": {"kind": "context", "id": None},
            "operation": "resolve_context",
            "expected_revision": 0,
            "idempotency_key": f"needs-context:{event.get('source_event_id') or correlation}",
            "before": None,
            "after": None,
            "risk": "HIGH",
            "requires_approval": False,
            "classification": "unresolved",
        }
        return self._base_change_set(
            event,
            correlation,
            "NEEDS_CONTEXT",
            [operation],
            context={"reason": reason, "mapping": mapping},
        )

    def _operation(
        self,
        change_set_id: str,
        corr: str,
        index: int,
        owner: str,
        action: str,
        target_kind: str,
        target_id: str | None,
        expected_revision: int,
        before,
        after,
        risk: str,
        requires_approval: bool,
        classification: str,
    ) -> dict:
        operation_id = f"op_{index}_{owner.replace('.', '_')}_{action}"
        return {
            "operation_id": operation_id,
            "owner": owner,
            "target_ref": {"kind": target_kind, "id": target_id},
            "operation": action,
            "expected_revision": expected_revision,
            "idempotency_key": f"{corr}:{operation_id}",
            "before": before,
            "after": after,
            "risk": risk,
            "requires_approval": requires_approval,
            "classification": classification,
        }

    def submit_source_event(self, payload: dict) -> dict:
        event = payload.get("source_event")
        resolution = payload.get("resolution") if isinstance(payload.get("resolution"), dict) else {}
        if not isinstance(event, dict):
            raise Task2Error("source_event is required", code="INVALID_SOURCE_EVENT")
        event_id = str(event.get("source_event_id") or "").strip()
        if not event_id:
            raise Task2Error("source_event.source_event_id is required", code="INVALID_SOURCE_EVENT")
        correlation = str(
            payload.get("correlation_id")
            or f"{event.get('source','canvas')}:{event.get('connector_instance','canvas')}:{event.get('entity_type','unknown')}:{event.get('external_id','')}:{event_id}"
        )
        entity_type = str(event.get("entity_type") or "unknown").lower()
        raw_status = str(event.get("raw_status") or "active").lower()
        common = {
            "source": event.get("source"),
            "source_event_id": event_id,
            "source_version": event.get("source_version"),
            "payload_hash": event.get("payload_hash"),
        }
        try:
            if entity_type == "assignment":
                change_set = self._plan_assignment(event, resolution, correlation)
            elif entity_type == "examination":
                change_set = self._plan_examination(event, resolution, correlation)
            elif entity_type == "artifact":
                change_set = self._plan_artifact(event, resolution, correlation)
            else:
                change_set = self._needs_context(
                    event, correlation, f"entity_type {entity_type!r} cannot be resolved deterministically"
                )
        except NeedsContext as exc:
            mapping = (exc.detail or {}).get("mapping") if isinstance(exc.detail, dict) else None
            change_set = self._needs_context(event, correlation, str(exc), mapping=mapping)
        except Task2Error as exc:
            if exc.code in {"REVISION_CONFLICT", "MAPPING_CONFLICT"}:
                change_set = self._needs_context(event, correlation, str(exc))
            else:
                raise

        change_set["context"].update(common)
        change_set_id = change_set["change_set_id"]

        def mutate(state):
            existing = self._find(state["change_sets"], "change_set_id", change_set_id)
            if existing is not None:
                return {"change_set": copy.deepcopy(existing), "duplicate": True}
            state["change_sets"].append(change_set)
            return {"change_set": copy.deepcopy(change_set), "duplicate": False}

        result, _state = self.store.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "task2.change_set.recorded" if not value["duplicate"] else "task2.change_set.duplicate",
                "change_set_id": change_set_id,
                "correlation_id": correlation,
                "status": value["change_set"]["status"],
            },
        )
        return {"ok": True, **result}

    def _plan_assignment(self, event: dict, resolution: dict, correlation: str) -> dict:
        body = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        title = str(body.get("title") or "").strip()
        if not title:
            raise NeedsContext("assignment title is missing")
        if "due_at" not in body:
            raise NeedsContext("assignment due_at field is missing (null is allowed)")
        course = self._mapping_target(resolution.get("course_mapping"), "learning_course_offering")
        if course is None:
            raise NeedsContext("Canvas course has no explicit Learning course-offering mapping")
        target_mapping = resolution.get("target_mapping")
        target = None
        if isinstance(target_mapping, dict) and str(target_mapping.get("status") or "").lower() != "resolved":
            self._mapping_target(target_mapping, "learning_assignment")
        elif isinstance(target_mapping, dict):
            target = self._mapping_target(target_mapping, "learning_assignment")
        target_id = target["id"] if target else None
        current = self.learning.read_assignment(target_id) if target_id else None
        if target_id and current is None:
            raise NeedsContext("assignment mapping points to a missing Learning Assignment")
        artifacts = self._artifact_refs(event)
        cancelled = str(event.get("event_kind") or "").lower() == "cancelled" or (
            str(event.get("raw_status") or body.get("status") or "active").lower() == "cancelled"
        )
        ops = []
        change_id = deterministic_id("scs", {"source_event_id": event["source_event_id"]})
        if cancelled:
            if current is None:
                raise NeedsContext("cancelled assignment has no explicit existing mapping")
            learning_action = "cancel_assignment"
            classification = "cancel"
            after = {**current, "status": "CANCELLED"}
        else:
            learning_action = "upsert_assignment"
            classification = "update" if current else "create"
            after = {
                "course_offering_id": course["id"],
                "title": title,
                "description": str(body.get("description") or ""),
                "due_at": body.get("due_at"),
                "status": "OPEN",
                "artifact_refs": artifacts,
                "source_refs": [f"cairn:{event['source_event_id']}"],
            }
        ops.append(self._operation(
            change_id, correlation, 0, "uos.learning", learning_action,
            "learning_assignment", target_id, current["revision"] if current else 0,
            copy.deepcopy(current), after, "LOW", False, classification,
        ))
        projection = next(
            (
                row for row in self.calendar.list_events()
                if current and row.get("projection_of") == f"learning_assignment:{current['id']}"
            ),
            None,
        )
        ops.append(self._operation(
            change_id, correlation, 1, "uos.calendar",
            "sync_assignment_deadline_projection", "calendar_event",
            projection["event_id"] if projection else None,
            projection["revision"] if projection else 0,
            copy.deepcopy(projection),
            {
                "projection_of": f"learning_assignment:{current['id']}" if current else "from_learning_receipt",
                "derived_from": "uos.learning.assignment.due_at",
                "due_at": after.get("due_at"),
                "assignment_status": after.get("status"),
            },
            "LOW", False, "update" if projection else "create",
        ))
        change = self._base_change_set(event, correlation, "APPROVED", ops, approval={
            "approval_id": deterministic_id("apr", {"change_set_id": change_id}),
            "status": "auto_approved",
            "actor": "policy:low-risk-explicit-fact",
            "fingerprint": sha256_json(ops),
        })
        return change

    def _plan_examination(self, event: dict, resolution: dict, correlation: str) -> dict:
        body = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        title = str(body.get("title") or "").strip()
        course = self._mapping_target(resolution.get("course_mapping"), "learning_course_offering")
        if course is None:
            raise NeedsContext("Canvas examination has no explicit Learning course-offering mapping")
        target_mapping = resolution.get("target_mapping")
        target = None
        if isinstance(target_mapping, dict) and str(target_mapping.get("status") or "").lower() != "resolved":
            self._mapping_target(target_mapping, "learning_examination")
        elif isinstance(target_mapping, dict):
            target = self._mapping_target(target_mapping, "learning_examination")
        target_id = target["id"] if target else None
        current = self.learning.read_examination(target_id) if target_id else None
        if target_id and current is None:
            raise NeedsContext("examination mapping points to a missing Learning Examination")
        if not title:
            raise NeedsContext("examination title is missing")
        classification = str(body.get("academic_classification") or "").strip().upper()
        if classification != "EXAMINATION":
            raise NeedsContext("examination requires explicit academic_classification=EXAMINATION")
        calendar_external_id = str(
            body.get("calendar_external_id") or event.get("external_id") or ""
        ).strip()
        if calendar_external_id.startswith("calendar_event:"):
            calendar_external_id = calendar_external_id.split(":", 1)[1]
        if not calendar_external_id:
            raise NeedsContext("examination has no stable Calendar external identity")
        calendar_current = self.calendar.find_external_event(
            "canvas", calendar_external_id, "examination"
        )
        calendar_after = None
        if not calendar_current:
            if not body.get("start_at"):
                raise NeedsContext("new examination requires start_at")
        cancelled = str(event.get("event_kind") or "").lower() == "cancelled" or (
            str(event.get("raw_status") or body.get("status") or "active").lower() == "cancelled"
        )
        ops = []
        change_id = deterministic_id("scs", {"source_event_id": event["source_event_id"]})
        conflicts = []
        if not cancelled and body.get("start_at"):
            conflicts = self.calendar.find_conflicts(
                body["start_at"], body.get("end_at"),
                exclude_event_id=calendar_current["event_id"] if calendar_current else "",
            )
        if cancelled:
            if current is None:
                raise NeedsContext("cancelled examination has no explicit Learning mapping")
            learning_action = "cancel_examination"
            learn_classification = "cancel"
            learning_after = {**current, "status": "CANCELLED"}
        else:
            learning_action = "upsert_examination"
            learn_classification = "update" if current else "create"
            learning_after = {
                "course_offering_id": course["id"],
                "title": title,
                "academic_classification": "EXAMINATION",
                "status": "SCHEDULED",
                "artifact_refs": self._artifact_refs(event),
                "source_refs": [f"cairn:{event['source_event_id']}"],
            }
        ops.append(self._operation(
            change_id, correlation, 0, "uos.learning", learning_action,
            "learning_examination", target_id, current["revision"] if current else 0,
            copy.deepcopy(current), learning_after, "HIGH", True, learn_classification,
        ))
        if cancelled:
            if calendar_current is None:
                raise NeedsContext("cancelled examination has no existing Calendar event")
            cal_action = "cancel_external_event"
            cal_target = calendar_current["event_id"]
            cal_expected = calendar_current["revision"]
            cal_before = calendar_current
            cal_after = {**calendar_current, "status": "CANCELLED"}
            cal_classification = "cancel"
        else:
            cal_action = "upsert_external_event"
            cal_target = calendar_current["event_id"] if calendar_current else None
            cal_expected = calendar_current["revision"] if calendar_current else 0
            cal_before = calendar_current
            cal_after = {
                "kind": "examination",
                "source_system": "canvas",
                "external_id": calendar_external_id,
                "title": title,
                "start_at": body.get("start_at"),
                "end_at": body.get("end_at"),
                "status": "SCHEDULED",
                "is_locked": True,
                "learning_exam_ref": {"from_operation": ops[0]["operation_id"]},
            }
            cal_classification = "conflict" if conflicts else ("update" if calendar_current else "create")
        requires_approval = True
        ops.append(self._operation(
            change_id, correlation, 1, "uos.calendar", cal_action,
            "calendar_event", cal_target, cal_expected, copy.deepcopy(cal_before), cal_after,
            "HIGH", requires_approval, cal_classification,
        ))
        approval = {
            "approval_id": deterministic_id("apr", {"change_set_id": change_id}),
            "status": "pending",
            "fingerprint": sha256_json(ops),
            "reason": "confirmed examination state change requires user approval",
            "conflicts": [row["event_id"] for row in conflicts],
        }
        return self._base_change_set(
            event, correlation, "AWAITING_APPROVAL", ops,
            approval=approval,
            context={"conflicts": conflicts, "requires_approval": True},
        )

    def _plan_artifact(self, event: dict, resolution: dict, correlation: str) -> dict:
        course = self._mapping_target(resolution.get("course_mapping"), "learning_course_offering")
        assignment = self._mapping_target(resolution.get("target_mapping"), "learning_assignment")
        if course is None or assignment is None:
            raise NeedsContext("artifact update requires explicit course and assignment mappings")
        artifacts = self._artifact_refs(event)
        if not artifacts and isinstance(resolution.get("artifact_refs"), list):
            artifacts = self._artifact_refs({"artifact_refs": resolution["artifact_refs"]})
        if not artifacts:
            raise NeedsContext("artifact event carries no valid artifact_refs")
        current = self.learning.read_assignment(assignment["id"])
        if current is None:
            raise NeedsContext("artifact mapping points to a missing Learning Assignment")
        existing_refs = list(current.get("artifact_refs") or [])
        by_version = {row["version_id"]: row for row in existing_refs if isinstance(row, dict)}
        for ref in artifacts:
            by_version[ref["version_id"]] = ref
        combined = list(by_version.values())
        change_id = deterministic_id("scs", {"source_event_id": event["source_event_id"]})
        ops = [self._operation(
            change_id, correlation, 0, "uos.learning", "attach_artifact",
            "learning_assignment", current["id"], current["revision"],
            copy.deepcopy(current), {"artifact_refs": combined}, "LOW", False, "attach",
        )]
        projection = next(
            (
                row for row in self.calendar.list_events()
                if row.get("projection_of") == f"learning_assignment:{current['id']}"
            ),
            None,
        )
        if projection:
            ops.append(self._operation(
                change_id, correlation, 1, "uos.calendar",
                "sync_assignment_deadline_projection", "calendar_event",
                projection["event_id"], projection["revision"], copy.deepcopy(projection),
                {
                    "projection_of": f"learning_assignment:{current['id']}",
                    "derived_from": "uos.learning.assignment.revision",
                    "assignment_revision_changed": True,
                },
                "LOW", False, "update",
            ))
        return self._base_change_set(event, correlation, "APPROVED", ops, approval={
            "approval_id": deterministic_id("apr", {"change_set_id": change_id}),
            "status": "auto_approved",
            "actor": "policy:low-risk-explicit-fact",
            "fingerprint": sha256_json(ops),
        })

    def decide_approval(self, change_set_id: str, decision: str, *, actor: str = "user", reason: str = "") -> dict:
        decision = str(decision or "").strip().lower()
        if decision not in {"approve", "reject"}:
            raise Task2Error("decision must be approve or reject", code="INVALID_DECISION")

        def mutate(state):
            change = self._find(state["change_sets"], "change_set_id", change_set_id)
            if change is None:
                raise Task2Error("StateChangeSet not found", code="NOT_FOUND")
            if change["status"] != "AWAITING_APPROVAL":
                raise Task2Error(
                    f"change set is {change['status']}, not AWAITING_APPROVAL",
                    code="INVALID_TRANSITION",
                )
            approval = dict(change.get("approval") or {})
            if approval.get("status") != "pending":
                raise Task2Error("approval is not pending", code="INVALID_APPROVAL_STATE")
            if approval.get("fingerprint") != sha256_json(change["operations"]):
                raise Task2Error("approval fingerprint mismatch", code="APPROVAL_FINGERPRINT_MISMATCH")
            approval.update({
                "status": "approved" if decision == "approve" else "rejected",
                "decided_by": actor,
                "decided_at": now_iso(),
                "reason": reason[:500],
            })
            change["approval"] = approval
            change["status"] = "APPROVED" if decision == "approve" else "REJECTED"
            change["revision"] += 1
            change["updated_at"] = now_iso()
            return copy.deepcopy(change)

        result, _state = self.store.mutate(
            mutate,
            lambda change, _state: {
                "event_type": "task2.approval.decided",
                "change_set_id": change_set_id,
                "decision": change.get("approval", {}).get("status"),
                "actor": actor,
            },
        )
        return {"ok": True, "change_set": result}

    def _command_for(self, change: dict, op: dict, expected_override: int | None = None) -> dict:
        expected = op["expected_revision"] if expected_override is None else int(expected_override)
        command_id = deterministic_id(
            "cmd",
            {
                "change_set_id": change["change_set_id"],
                "operation_id": op["operation_id"],
                "owner": op["owner"],
                "action": op["operation"],
                "target_ref": op["target_ref"],
            },
        )
        return {
            "schema": OWNER_COMMAND_SCHEMA,
            "command_id": command_id,
            "correlation_id": change["correlation_id"],
            "state_change_set_id": change["change_set_id"],
            "operation_id": op["operation_id"],
            "owner": op["owner"],
            "action": op["operation"],
            "target_ref": copy.deepcopy(op["target_ref"]),
            "expected_revision": expected,
            "idempotency_key": op["idempotency_key"],
            "payload": copy.deepcopy(op.get("after") or {}),
            "submitted_at": now_iso(),
        }

    def _dispatch(self, change: dict, op: dict, receipts: list[dict], expected_override=None) -> dict:
        command = self._command_for(change, op, expected_override)
        if op["owner"] == "uos.learning":
            return self.learning.apply_command(command)
        if op["owner"] == "uos.calendar":
            payload = command["payload"]
            if op["operation"] == "sync_assignment_deadline_projection":
                learning_op = next(
                    (row for row in change["operations"] if row["owner"] == "uos.learning"),
                    None,
                )
                learning_receipt = next(
                    (
                        row for row in reversed(receipts)
                        if learning_op
                        and row.get("operation_id") == learning_op["operation_id"]
                        and row.get("execution_status") == "Succeeded"
                    ),
                    None,
                )
                if learning_receipt is None:
                    raise Task2Error(
                        "assignment projection depends on a successful Learning receipt",
                        code="DEPENDENCY_NOT_READY",
                    )
                assignment = self.learning.read_assignment(
                    learning_receipt["target_ref"]["id"]
                )
                if assignment is None:
                    raise Task2Error("Learning Assignment disappeared before projection", code="OWNER_STATE_MISSING")
                command["payload"] = {
                    "assignment_id": assignment["id"],
                    "title": assignment["title"],
                    "due_at": assignment["due_at"],
                    "assignment_status": assignment["status"],
                    "assignment_revision": assignment["revision"],
                }
            elif op["operation"] == "upsert_external_event":
                learning_op = next(
                    (row for row in change["operations"] if row["owner"] == "uos.learning"),
                    None,
                )
                learning_receipt = next(
                    (
                        row for row in reversed(receipts)
                        if learning_op
                        and row.get("operation_id") == learning_op["operation_id"]
                        and row.get("execution_status") == "Succeeded"
                    ),
                    None,
                )
                if learning_receipt is None:
                    raise Task2Error(
                        "examination event depends on a successful Learning receipt",
                        code="DEPENDENCY_NOT_READY",
                    )
                payload = dict(command["payload"])
                payload["learning_exam_id"] = learning_receipt["target_ref"]["id"]
                command["payload"] = payload
            return self.calendar.apply_command(command)
        raise Task2Error(f"no typed adapter for owner {op['owner']}", code="OWNER_UNAVAILABLE")

    def _receipt(
        self, change: dict, op: dict, command: dict, result: dict | None,
        *, status: str, error: Task2Error | None = None
    ) -> dict:
        after = result.get("after") if result else None
        target = result.get("target_ref") if result else op["target_ref"]
        return {
            "schema": ACTION_RECEIPT_SCHEMA,
            "receipt_id": uid("rcpt"),
            "correlation_id": change["correlation_id"],
            "state_change_set_id": change["change_set_id"],
            "operation_id": op["operation_id"],
            "command_id": command["command_id"],
            "owner": op["owner"],
            "action": op["operation"],
            "target_ref": copy.deepcopy(target),
            "idempotency_key": op["idempotency_key"],
            "before": result.get("before") if result else op.get("before"),
            "after": after,
            "applied_revision": result.get("applied_revision") if result else None,
            "execution_status": status,
            "error_code": error.code if error else None,
            "error": str(error) if error else None,
            "issued_at": now_iso(),
        }

    def execute(self, change_set_id: str, *, revision_overrides: dict | None = None, actor: str = "transaction-domain") -> dict:
        overrides = {str(k): int(v) for k, v in (revision_overrides or {}).items()}
        state = self.store.load()
        change = self._find(state["change_sets"], "change_set_id", change_set_id)
        if change is None:
            raise Task2Error("StateChangeSet not found", code="NOT_FOUND")
        approval = change.get("approval") if isinstance(change.get("approval"), dict) else {}
        if approval.get("fingerprint") and approval["fingerprint"] != sha256_json(change["operations"]):
            raise Task2Error(
                "StateChangeSet changed after approval",
                code="APPROVAL_FINGERPRINT_MISMATCH",
            )
        if change["status"] == "AWAITING_APPROVAL":
            raise ApprovalRequired("change set is awaiting user approval")
        if change["status"] == "REJECTED":
            raise Task2Error("approval was rejected", code="APPROVAL_REJECTED")
        if change["status"] == "NEEDS_CONTEXT":
            raise NeedsContext("change set needs context and has no executable operations")
        if change["status"] == "CANCELLED":
            raise Task2Error("change set is cancelled", code="STATE_CHANGE_SET_CANCELLED")
        if change["status"] == "APPLIED" and not overrides:
            return {"ok": True, "duplicate": True, "change_set": change, "receipts": [], "verifications": self._verifications_for(state, change_set_id)}
        started_at = now_iso()
        existing_success = {
            row["operation_id"] for row in state["receipts"]
            if row.get("state_change_set_id") == change_set_id
            and row.get("execution_status") == "Succeeded"
        }
        prior_attempt = bool(existing_success)

        def set_executing(state_):
            target = self._find(state_["change_sets"], "change_set_id", change_set_id)
            target["status"] = "EXECUTING"
            target["revision"] += 1
            target["updated_at"] = now_iso()
            return copy.deepcopy(target)

        self.store.mutate(
            set_executing,
            lambda _target, _state: {
                "event_type": "task2.execution.started",
                "change_set_id": change_set_id,
                "actor": actor,
            },
        )

        blocked_after_failure = False
        for op in change["operations"]:
            state = self.store.load()
            success = next(
                (
                    row for row in reversed(state["receipts"])
                    if row.get("state_change_set_id") == change_set_id
                    and row.get("operation_id") == op["operation_id"]
                    and row.get("execution_status") == "Succeeded"
                ),
                None,
            )
            if success is not None:
                continue
            override = overrides.get(op["operation_id"])
            command = self._command_for(change, op, override)
            if blocked_after_failure:
                receipt = self._receipt(
                    change, op, command, None,
                    status="Blocked",
                    error=Task2Error("dependency failed earlier in this attempt", code="DEPENDENCY_FAILED"),
                )
            else:
                try:
                    result = self._dispatch(change, op, state["receipts"], override)
                    receipt = self._receipt(change, op, command, result, status="Succeeded")
                except Task2Error as exc:
                    receipt = self._receipt(change, op, command, None, status="Failed", error=exc)
                    if op["owner"] == "uos.learning":
                        blocked_after_failure = True
                except Exception as exc:  # owner crash is recorded, never reported as success
                    receipt = self._receipt(
                        change, op, command, None,
                        status="Failed",
                        error=Task2Error(str(exc), code="OWNER_EXCEPTION"),
                    )
                    if op["owner"] == "uos.learning":
                        blocked_after_failure = True

            def add_receipt(state_, receipt_=receipt):
                state_["receipts"].append(copy.deepcopy(receipt_))
                return copy.deepcopy(receipt_)

            self.store.mutate(
                add_receipt,
                lambda value, _state: {
                    "event_type": "task2.receipt.recorded",
                    "change_set_id": change_set_id,
                    "operation_id": value["operation_id"],
                    "execution_status": value["execution_status"],
                    "error_code": value.get("error_code"),
                },
            )

        verifications = self._verify(change_set_id)
        state = self.store.load()
        receipts = [
            row for row in state["receipts"]
            if row.get("state_change_set_id") == change_set_id
        ]
        latest_by_op = {}
        for row in receipts:
            latest_by_op[row["operation_id"]] = row
        all_succeeded = all(
            latest_by_op.get(op["operation_id"], {}).get("execution_status") == "Succeeded"
            for op in change["operations"]
        )
        all_verified = all(
            next(
                (
                    row for row in reversed(verifications)
                    if row.get("operation_id") == op["operation_id"]
                    and row.get("receipt_id") == latest_by_op.get(op["operation_id"], {}).get("receipt_id")
                ),
                {},
            ).get("status") == "verified"
            for op in change["operations"]
        ) if all_succeeded else False
        any_succeeded = any(row.get("execution_status") == "Succeeded" for row in latest_by_op.values())
        final_status = "APPLIED" if all_succeeded and all_verified else (
            "PARTIAL" if any_succeeded else "FAILED"
        )

        def finish(state_):
            target = self._find(state_["change_sets"], "change_set_id", change_set_id)
            target["status"] = final_status
            target["revision"] += 1
            target["updated_at"] = now_iso()
            return copy.deepcopy(target)

        finished, _state = self.store.mutate(
            finish,
            lambda value, _state: {
                "event_type": "task2.execution.finished",
                "change_set_id": change_set_id,
                "status": value["status"],
            },
        )
        if prior_attempt or final_status == "PARTIAL":
            recovery = {
                "schema": RECOVERY_SCHEMA,
                "recovery_id": uid("rec"),
                "correlation_id": change["correlation_id"],
                "state_change_set_id": change_set_id,
                "status": "Recovered" if final_status == "APPLIED" else (
                    "Partial" if any_succeeded else "Failed"
                ),
                "skipped_succeeded_operations": sorted(existing_success),
                "retried_operation_ids": [
                    op["operation_id"] for op in change["operations"]
                    if op["operation_id"] not in existing_success
                ],
                "started_at": started_at,
                "completed_at": now_iso(),
            }

            def add_recovery(state_):
                state_["recoveries"].append(copy.deepcopy(recovery))
                return copy.deepcopy(recovery)

            self.store.mutate(
                add_recovery,
                lambda value, _state: {
                    "event_type": "task2.recovery.recorded",
                    "change_set_id": change_set_id,
                    "status": value["status"],
                },
            )
        return {
            "ok": True,
            "duplicate": False,
            "change_set": finished,
            "receipts": receipts,
            "verifications": verifications,
        }

    def _verify(self, change_set_id: str) -> list[dict]:
        state = self.store.load()
        change = self._find(state["change_sets"], "change_set_id", change_set_id)
        if change is None:
            raise Task2Error("StateChangeSet not found", code="NOT_FOUND")
        existing_ids = {row["verification_id"] for row in state["verifications"]}
        created = []
        for op in change["operations"]:
            receipt = next(
                (
                    row for row in reversed(state["receipts"])
                    if row.get("state_change_set_id") == change_set_id
                    and row.get("operation_id") == op["operation_id"]
                    and row.get("execution_status") == "Succeeded"
                ),
                None,
            )
            if receipt is None:
                continue
            verification_id = deterministic_id("ver", {"receipt_id": receipt["receipt_id"]}, 16)
            if verification_id in existing_ids:
                continue
            result = self._verify_receipt(change, op, receipt)
            result["verification_id"] = verification_id
            result["schema"] = VERIFICATION_SCHEMA

            def add(state_):
                state_["verifications"].append(copy.deepcopy(result))
                return copy.deepcopy(result)

            self.store.mutate(
                add,
                lambda value, _state: {
                    "event_type": "task2.verification.recorded",
                    "change_set_id": change_set_id,
                    "operation_id": value["operation_id"],
                    "status": value["status"],
                },
            )
            created.append(result)
        return self._verifications_for(self.store.load(), change_set_id)

    def _verify_receipt(self, change: dict, op: dict, receipt: dict) -> dict:
        owner = op["owner"]
        action = op["operation"]
        target_id = (receipt.get("target_ref") or {}).get("id")
        result = {
            "correlation_id": change["correlation_id"],
            "state_change_set_id": change["change_set_id"],
            "operation_id": op["operation_id"],
            "receipt_id": receipt["receipt_id"],
            "owner": owner,
            "target_ref": copy.deepcopy(receipt["target_ref"]),
            "status": "unavailable",
            "expected_revision": receipt.get("applied_revision"),
            "observed_revision": None,
            "checked_fields": [],
            "mismatches": [],
            "checked_at": now_iso(),
        }
        mismatches = []
        if owner == "uos.learning" and action in {"upsert_assignment", "cancel_assignment", "attach_artifact"}:
            observed = self.learning.read_assignment(target_id)
            if observed is None:
                return {**result, "mismatches": ["owner record missing"]}
            after = receipt.get("after") or {}
            result["observed_revision"] = observed["revision"]
            result["checked_fields"] = ["id", "revision", "status", "title", "due_at", "course_offering_id", "artifact_refs"]
            for field in ("status", "title", "due_at", "course_offering_id"):
                if observed.get(field) != after.get(field):
                    mismatches.append(field)
            expected_versions = sorted(
                row.get("version_id") for row in after.get("artifact_refs") or [] if isinstance(row, dict)
            )
            observed_versions = sorted(
                row.get("version_id") for row in observed.get("artifact_refs") or [] if isinstance(row, dict)
            )
            if expected_versions != observed_versions:
                mismatches.append("artifact_refs")
            if observed["revision"] != receipt.get("applied_revision"):
                mismatches.append("revision")
        elif owner == "uos.learning" and action in {"upsert_examination", "cancel_examination"}:
            observed = self.learning.read_examination(target_id)
            if observed is None:
                return {**result, "mismatches": ["owner record missing"]}
            after = receipt.get("after") or {}
            result["observed_revision"] = observed["revision"]
            result["checked_fields"] = ["id", "revision", "status", "title", "academic_classification", "course_offering_id"]
            for field in ("status", "title", "academic_classification", "course_offering_id"):
                if observed.get(field) != after.get(field):
                    mismatches.append(field)
            if "start_at" in observed or "end_at" in observed or "due_at" in observed:
                mismatches.append("examination_time_must_not_be_in_learning")
            if observed["revision"] != receipt.get("applied_revision"):
                mismatches.append("revision")
        elif owner == "uos.calendar" and action == "sync_assignment_deadline_projection":
            observed = self.calendar.get_event(target_id)
            if observed is None:
                return {**result, "mismatches": ["owner record missing"]}
            learning_receipt = next(
                (
                    row for row in reversed(self.store.load()["receipts"])
                    if row.get("state_change_set_id") == change["change_set_id"]
                    and row.get("execution_status") == "Succeeded"
                    and row.get("owner") == "uos.learning"
                ),
                None,
            )
            assignment = self.learning.read_assignment(
                (learning_receipt or {}).get("target_ref", {}).get("id")
            )
            result["observed_revision"] = observed["revision"]
            result["checked_fields"] = [
                "event_id", "kind", "projection_of", "start_at", "status",
                "read_only", "projection_source_revision",
            ]
            if assignment is None:
                mismatches.append("authoritative_learning_assignment_missing")
            else:
                if observed.get("kind") != "assignment_deadline":
                    mismatches.append("kind")
                if observed.get("projection_of") != f"learning_assignment:{assignment['id']}":
                    mismatches.append("projection_of")
                if observed.get("start_at") != assignment.get("due_at"):
                    mismatches.append("start_at")
                expected_status = "CANCELLED" if assignment.get("status") == "CANCELLED" else (
                    "ACTIVE" if assignment.get("due_at") else "NO_DEADLINE"
                )
                if observed.get("status") != expected_status:
                    mismatches.append("status")
                if observed.get("projection_source_revision") != assignment.get("revision"):
                    mismatches.append("projection_source_revision")
                if observed.get("read_only") is not True:
                    mismatches.append("read_only")
            if observed["revision"] != receipt.get("applied_revision"):
                mismatches.append("revision")
        elif owner == "uos.calendar" and action in {"upsert_external_event", "cancel_external_event"}:
            observed = self.calendar.get_event(target_id)
            if observed is None:
                return {**result, "mismatches": ["owner record missing"]}
            after = receipt.get("after") or {}
            result["observed_revision"] = observed["revision"]
            result["checked_fields"] = [
                "event_id", "external_id", "kind", "title", "start_at",
                "end_at", "status", "learning_exam_id", "revision",
            ]
            if action == "upsert_external_event":
                learning_receipt = next(
                    (
                        row for row in reversed(self.store.load()["receipts"])
                        if row.get("state_change_set_id") == change["change_set_id"]
                        and row.get("execution_status") == "Succeeded"
                        and row.get("owner") == "uos.learning"
                    ),
                    None,
                )
                expected_learning = (learning_receipt or {}).get("target_ref", {}).get("id")
                for field in ("kind", "title", "start_at", "end_at", "status"):
                    if observed.get(field) != after.get(field):
                        mismatches.append(field)
                if observed.get("source_system") != "canvas" or observed.get("external_id") != after.get("external_id"):
                    mismatches.append("external_identity")
                if expected_learning and observed.get("learning_exam_id") != expected_learning:
                    mismatches.append("learning_exam_id")
            elif observed.get("status") != "CANCELLED":
                mismatches.append("status")
            if observed["revision"] != receipt.get("applied_revision"):
                mismatches.append("revision")
        else:
            return {**result, "mismatches": ["no independent readback adapter"]}
        result["mismatches"] = sorted(set(mismatches))
        result["status"] = "verified" if not mismatches else "mismatch"
        return result

    def _verifications_for(self, state: dict, change_set_id: str) -> list[dict]:
        return [
            copy.deepcopy(row) for row in state["verifications"]
            if row.get("state_change_set_id") == change_set_id
        ]

    def read_change_set(self, change_set_id: str) -> dict | None:
        state = self.store.load()
        change = self._find(state["change_sets"], "change_set_id", change_set_id)
        if change is None:
            return None
        return {
            "change_set": copy.deepcopy(change),
            "receipts": [
                copy.deepcopy(row) for row in state["receipts"]
                if row.get("state_change_set_id") == change_set_id
            ],
            "verifications": self._verifications_for(state, change_set_id),
            "recoveries": [
                copy.deepcopy(row) for row in state["recoveries"]
                if row.get("state_change_set_id") == change_set_id
            ],
        }
