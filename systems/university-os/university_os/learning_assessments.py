"""Owner API for Learning Assignment and Examination records.

Learning owns assignment due dates and examination identity/course/classification.
Examination time is intentionally not stored here; UOS Calendar owns event time.
"""

from __future__ import annotations

import copy

from .learning import (
    ASSIGNMENT_STATUSES,
    EXAMINATION_STATUSES,
    LearningValidationError,
    LearningWorkspace,
    find_by_id,
)
from .store import now_iso, uid
from .task2_contracts import (
    IdempotencyConflict,
    NeedsContext,
    RevisionConflict,
    Task2Error,
    deterministic_id,
    owner_command_fingerprint,
    require_owner_command,
)


OWNER = "uos.learning"
ASSIGNMENT_SCHEMA = "uos.learning.assignment.v1"
EXAMINATION_SCHEMA = "uos.learning.examination.v1"


def _clean_artifact_refs(rows) -> list[dict]:
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise LearningValidationError("artifact_refs must be a list")
    out = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise LearningValidationError("artifact_ref must be an object")
        artifact_id = str(row.get("artifact_id") or "").strip()
        version_id = str(row.get("version_id") or "").strip()
        digest = str(row.get("content_sha256") or "").strip().upper()
        if not artifact_id or not version_id or len(digest) != 64:
            raise LearningValidationError("artifact_ref requires artifact_id, version_id, content_sha256")
        if version_id in seen:
            continue
        seen.add(version_id)
        out.append({
            "artifact_id": artifact_id,
            "version_id": version_id,
            "content_sha256": digest,
            "filename": str(row.get("filename") or "")[:260],
            "version": str(row.get("version") or "")[:240],
        })
    return out


class LearningAssessmentOwner:
    """Typed commands and independent owner reads over LearningStorage."""

    def __init__(self, workspace: LearningWorkspace):
        self.workspace = workspace
        self.storage = workspace.storage
        self.workspace.initialize()

    def _find_command(self, state: dict, key: str, fingerprint: str) -> dict | None:
        existing = next(
            (row for row in state.get("owner_commands", []) if row.get("idempotency_key") == key),
            None,
        )
        if existing is None:
            return None
        if existing.get("command_hash") != fingerprint:
            raise IdempotencyConflict(
                f"idempotency key already used with a different command: {key}"
            )
        return copy.deepcopy(existing.get("result"))

    def _remember(self, state: dict, key: str, fingerprint: str, result: dict) -> None:
        state.setdefault("owner_commands", []).append({
            "id": deterministic_id("ocmd", {"owner": OWNER, "key": key}, 16),
            "owner": OWNER,
            "idempotency_key": key,
            "command_hash": fingerprint,
            "result": copy.deepcopy(result),
            "recorded_at": now_iso(),
        })

    def read_assignment(self, assignment_id: str) -> dict | None:
        row = find_by_id(self.storage.load().get("assignments", []), assignment_id)
        return copy.deepcopy(row) if row else None

    def read_examination(self, examination_id: str) -> dict | None:
        row = find_by_id(self.storage.load().get("examinations", []), examination_id)
        return copy.deepcopy(row) if row else None

    def list_assignments(self, *, course_offering_id: str = "") -> list[dict]:
        rows = self.storage.load().get("assignments", [])
        if course_offering_id:
            rows = [row for row in rows if row.get("course_offering_id") == course_offering_id]
        return copy.deepcopy(rows)

    def list_examinations(self, *, course_offering_id: str = "") -> list[dict]:
        rows = self.storage.load().get("examinations", [])
        if course_offering_id:
            rows = [row for row in rows if row.get("course_offering_id") == course_offering_id]
        return copy.deepcopy(rows)

    def apply_command(self, command: dict) -> dict:
        key, action, expected = require_owner_command(command, OWNER)
        fingerprint = owner_command_fingerprint(command)

        def mutate(state):
            replay = self._find_command(state, key, fingerprint)
            if replay is not None:
                replay["idempotent"] = True
                return replay
            if action in {"upsert_assignment", "cancel_assignment", "attach_artifact"}:
                result = self._apply_assignment(state, command, action, expected)
            elif action in {"upsert_examination", "cancel_examination"}:
                result = self._apply_examination(state, command, action, expected)
            else:
                raise Task2Error(f"unsupported Learning action: {action}", code="UNSUPPORTED_ACTION")
            result.update({
                "ok": True,
                "schema": "personal-os.owner-command-result.v1",
                "owner": OWNER,
                "command_id": command["command_id"],
                "action": action,
                "idempotency_key": key,
                "idempotent": False,
            })
            self._remember(state, key, fingerprint, result)
            return result

        result, _state = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": f"learning.task2.{value['action']}",
                "project_id": (value.get("after") or {}).get("project_id", ""),
                "unit_id": "",
                "payload": {
                    "owner": OWNER,
                    "command_id": value.get("command_id"),
                    "target_ref": value.get("target_ref"),
                    "applied_revision": value.get("applied_revision"),
                    "idempotent": value.get("idempotent", False),
                },
            },
        )
        return copy.deepcopy(result)

    def _offering(self, state: dict, offering_id: str) -> dict:
        offering = find_by_id(state.get("course_offerings", []), offering_id)
        if offering is None:
            raise Task2Error(f"unknown course offering: {offering_id}", code="UNKNOWN_COURSE")
        return offering

    def _apply_assignment(self, state: dict, command: dict, action: str, expected: int) -> dict:
        target = command.get("target_ref") or {}
        target_id = str(target.get("id") or "").strip()
        payload = dict(command.get("payload") or {})
        rows = state.setdefault("assignments", [])
        row = find_by_id(rows, target_id) if target_id else None
        if action == "upsert_assignment":
            if row is None:
                if target_id:
                    raise RevisionConflict(f"assignment does not exist: {target_id}")
                if expected != 0:
                    raise RevisionConflict("create requires expected_revision=0")
                row = self._new_assignment(state, target_id, payload)
                rows.append(row)
                before = None
                classification = "create"
            else:
                if not isinstance(row.get("revision"), int) or row["revision"] != expected:
                    raise RevisionConflict(
                        f"assignment revision mismatch: expected {expected}, current {row.get('revision')}"
                    )
                before = copy.deepcopy(row)
                self._patch_assignment(state, row, payload)
                row["revision"] += 1
                row["updated_at"] = now_iso()
                classification = "update"
        elif action == "cancel_assignment":
            if row is None:
                raise RevisionConflict(f"assignment does not exist: {target_id}")
            if row["revision"] != expected:
                raise RevisionConflict(
                    f"assignment revision mismatch: expected {expected}, current {row.get('revision')}"
                )
            before = copy.deepcopy(row)
            if row.get("status") != "CANCELLED":
                row["status"] = "CANCELLED"
                row["revision"] += 1
                row["updated_at"] = now_iso()
            classification = "cancel"
        else:  # attach_artifact
            if row is None:
                raise RevisionConflict(f"assignment does not exist: {target_id}")
            if row["revision"] != expected:
                raise RevisionConflict(
                    f"assignment revision mismatch: expected {expected}, current {row.get('revision')}"
                )
            before = copy.deepcopy(row)
            incoming = _clean_artifact_refs(payload.get("artifact_refs") or [])
            current = _clean_artifact_refs(row.get("artifact_refs") or [])
            by_version = {item["version_id"]: item for item in current}
            changed = False
            for item in incoming:
                prior = by_version.get(item["version_id"])
                if prior != item:
                    by_version[item["version_id"]] = item
                    changed = True
            row["artifact_refs"] = list(by_version.values())
            if changed:
                row["revision"] += 1
                row["updated_at"] = now_iso()
            classification = "attach"
        return {
            "target_ref": {"kind": "learning_assignment", "id": row["id"]},
            "before": before,
            "after": copy.deepcopy(row),
            "applied_revision": row["revision"],
            "classification": classification,
        }

    def _new_assignment(self, state: dict, target_id: str, payload: dict) -> dict:
        course_id = str(payload.get("course_offering_id") or "").strip()
        offering = self._offering(state, course_id)
        title = str(payload.get("title") or "").strip()[:240]
        if not title:
            raise LearningValidationError("assignment title is required")
        status = str(payload.get("status") or "OPEN").upper()
        if status not in ASSIGNMENT_STATUSES:
            raise LearningValidationError("invalid assignment status")
        due_at = payload.get("due_at")
        if due_at is not None and not isinstance(due_at, str):
            raise LearningValidationError("assignment due_at must be an ISO string or null")
        timestamp = now_iso()
        return {
            "id": target_id or uid("la"),
            "schema": ASSIGNMENT_SCHEMA,
            "revision": 1,
            "course_offering_id": course_id,
            "project_id": offering["project_id"],
            "title": title,
            "description": str(payload.get("description") or "")[:8000],
            "due_at": due_at or None,
            "status": status,
            "artifact_refs": _clean_artifact_refs(payload.get("artifact_refs") or []),
            "source_refs": [str(item)[:240] for item in payload.get("source_refs") or []],
            "created_at": timestamp,
            "updated_at": timestamp,
        }

    def _patch_assignment(self, state: dict, row: dict, payload: dict) -> None:
        if "course_offering_id" in payload:
            offering = self._offering(state, str(payload.get("course_offering_id") or ""))
            row["course_offering_id"] = offering["id"]
            row["project_id"] = offering["project_id"]
        if "title" in payload:
            title = str(payload.get("title") or "").strip()[:240]
            if not title:
                raise LearningValidationError("assignment title is required")
            row["title"] = title
        if "description" in payload:
            row["description"] = str(payload.get("description") or "")[:8000]
        if "due_at" in payload:
            due_at = payload.get("due_at")
            if due_at is not None and not isinstance(due_at, str):
                raise LearningValidationError("assignment due_at must be an ISO string or null")
            row["due_at"] = due_at or None
        if "status" in payload:
            status = str(payload.get("status") or "").upper()
            if status not in ASSIGNMENT_STATUSES:
                raise LearningValidationError("invalid assignment status")
            row["status"] = status
        if "artifact_refs" in payload:
            row["artifact_refs"] = _clean_artifact_refs(payload.get("artifact_refs") or [])
        if "source_refs" in payload:
            row["source_refs"] = [str(item)[:240] for item in payload.get("source_refs") or []]
    def _apply_examination(self, state: dict, command: dict, action: str, expected: int) -> dict:
        target = command.get("target_ref") or {}
        target_id = str(target.get("id") or "").strip()
        payload = dict(command.get("payload") or {})
        rows = state.setdefault("examinations", [])
        row = find_by_id(rows, target_id) if target_id else None
        if action == "upsert_examination":
            if row is None:
                if target_id:
                    raise RevisionConflict(f"examination does not exist: {target_id}")
                if expected != 0:
                    raise RevisionConflict("create requires expected_revision=0")
                row = self._new_examination(state, target_id, payload)
                rows.append(row)
                before = None
                classification = "create"
            else:
                if row["revision"] != expected:
                    raise RevisionConflict(
                        f"examination revision mismatch: expected {expected}, current {row.get('revision')}"
                    )
                before = copy.deepcopy(row)
                self._patch_examination(state, row, payload)
                row["revision"] += 1
                row["updated_at"] = now_iso()
                classification = "update"
        else:
            if row is None:
                raise RevisionConflict(f"examination does not exist: {target_id}")
            if row["revision"] != expected:
                raise RevisionConflict(
                    f"examination revision mismatch: expected {expected}, current {row.get('revision')}"
                )
            before = copy.deepcopy(row)
            if row.get("status") != "CANCELLED":
                row["status"] = "CANCELLED"
                row["revision"] += 1
                row["updated_at"] = now_iso()
            classification = "cancel"
        return {
            "target_ref": {"kind": "learning_examination", "id": row["id"]},
            "before": before,
            "after": copy.deepcopy(row),
            "applied_revision": row["revision"],
            "classification": classification,
        }

    def _new_examination(self, state: dict, target_id: str, payload: dict) -> dict:
        for forbidden in ("start_at", "end_at", "due_at"):
            if forbidden in payload:
                raise LearningValidationError(
                    "examination time belongs to UOS Calendar and cannot be stored in Learning"
                )
        academic = str(payload.get("academic_classification") or "").strip().upper()
        if not academic:
            raise NeedsContext("examination requires explicit academic classification")
        if academic != "EXAMINATION":
            raise LearningValidationError("academic_classification must be EXAMINATION")
        course_id = str(payload.get("course_offering_id") or "").strip()
        offering = self._offering(state, course_id)
        title = str(payload.get("title") or "").strip()[:240]
        if not title:
            raise LearningValidationError("examination title is required")
        status = str(payload.get("status") or "SCHEDULED").upper()
        if status not in EXAMINATION_STATUSES:
            raise LearningValidationError("invalid examination status")
        timestamp = now_iso()
        return {
            "id": target_id or uid("lex"),
            "schema": EXAMINATION_SCHEMA,
            "revision": 1,
            "course_offering_id": course_id,
            "project_id": offering["project_id"],
            "title": title,
            "academic_classification": academic,
            "status": status,
            "artifact_refs": _clean_artifact_refs(payload.get("artifact_refs") or []),
            "source_refs": [str(item)[:240] for item in payload.get("source_refs") or []],
            "created_at": timestamp,
            "updated_at": timestamp,
        }

    def _patch_examination(self, state: dict, row: dict, payload: dict) -> None:
        for forbidden in ("start_at", "end_at", "due_at"):
            if forbidden in payload:
                raise LearningValidationError(
                    "examination time belongs to UOS Calendar and cannot be stored in Learning"
                )
        if "course_offering_id" in payload:
            offering = self._offering(state, str(payload.get("course_offering_id") or ""))
            row["course_offering_id"] = offering["id"]
            row["project_id"] = offering["project_id"]
        if "title" in payload:
            title = str(payload.get("title") or "").strip()[:240]
            if not title:
                raise LearningValidationError("examination title is required")
            row["title"] = title
        if "academic_classification" in payload:
            academic = str(payload.get("academic_classification") or "").strip().upper()
            if academic != "EXAMINATION":
                raise LearningValidationError("academic_classification must be EXAMINATION")
            row["academic_classification"] = academic
        if "status" in payload:
            status = str(payload.get("status") or "").upper()
            if status not in EXAMINATION_STATUSES:
                raise LearningValidationError("invalid examination status")
            row["status"] = status
        if "artifact_refs" in payload:
            row["artifact_refs"] = _clean_artifact_refs(payload.get("artifact_refs") or [])
        if "source_refs" in payload:
            row["source_refs"] = [str(item)[:240] for item in payload.get("source_refs") or []]
