"""Persistent, local-first Learning Workspace domain for University OS.

The first product slice deliberately stays on the existing JSON Collection and
append-only JSONL conventions. It does not introduce a second database, an
external crawler, a model evaluator, or a production integration.
"""
from __future__ import annotations

import copy
import os
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .store import Collection, JsonlLog, now_iso, uid

SCHEMA = "uos.learning.workspace.v1"
SCHEMA_VERSION = 1
PROJECT_STATUSES = {"ACTIVE", "PAUSED", "COMPLETED"}
UNIT_STATUSES = {"PLANNED", "STUDYING", "PRACTICING", "NEEDS_REVIEW", "VERIFIED"}
UNIT_WORKFLOW_STATES = {"NOT_STARTED", "IN_PROGRESS", "COMPLETED", "NEEDS_REVIEW"}
ACTIVITY_TYPES = {"READ", "PRACTICE", "PROJECT", "REVIEW", "ASSESSMENT", "OTHER"}
SESSION_STATUSES = {"OPEN", "COMPLETED", "CANCELLED"}
ACTIVITY_STATUSES = {"OPEN", "COMPLETED", "CANCELLED"}
ACTIVITY_CLASSIFICATION_STATES = {"CLASSIFIED", "INBOX"}
FEEDBACK_STATUSES = {"PENDING", "COMPLETED", "FAILED"}
ASSIGNMENT_STATUSES = {"OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED"}
EXAMINATION_STATUSES = {"SCHEDULED", "COMPLETED", "CANCELLED"}
SELF_ASSESSMENTS = {"READ", "FAMILIAR", "UNDERSTOOD"}
MASTERY_ORDER = {"UNKNOWN": 0, "EMERGING": 1, "UNDERSTOOD": 2, "VERIFIED": 3, "RETAINED": 4}


class LearningError(Exception):
    """Base class for user-facing Learning errors."""


class LearningValidationError(LearningError):
    pass


class LearningNotFound(LearningError):
    pass


class LearningConflict(LearningError):
    pass


class LearningPersistenceError(LearningError):
    pass


def _text(value, field: str, *, required: bool = False, max_length: int = 12000) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise LearningValidationError(f"{field} is required")
    if len(text) > max_length:
        raise LearningValidationError(f"{field} is too long")
    return text


def _refs(value, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise LearningValidationError(f"{field} must be a list")
    result = []
    for item in value:
        text = _text(item, field, max_length=500)
        if text and text not in result:
            result.append(text)
    return result


def _lines(value, field: str) -> list[str]:
    return _refs(value, field)


@contextmanager
def _file_lock(path: Path):
    """Small cross-process lock beside the existing JSON state file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
    try:
        handle.seek(0)
        if handle.read(1) == b"":
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class LearningStorage:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else None
        base = self.data_dir
        if base is None:
            raise ValueError("LearningStorage requires an explicit data directory")
        self.collection = Collection(base / "store" / "learning_workspace.json")
        self.events = JsonlLog(base / "events" / "learning_workspace.jsonl")
        self.lock_path = base / "store" / "learning_workspace.lock"
        self.thread_lock = threading.RLock()

    def empty_state(self) -> dict:
        timestamp = now_iso()
        return {
            "id": "current",
            "schema": SCHEMA,
            "schema_version": SCHEMA_VERSION,
            "projects": [],
            "units": [],
            "sessions": [],
            "evidence": [],
            "interactions": [],
            "project_proposals": [],
            "handbooks": [],
            "course_profiles": [],
            "course_offerings": [],
            "learning_domains": [],
            "activities": [],
            "preparation_packs": [],
            "external_materials": [],
            "handbook_publications": [],
            "learning_adaptations": [],
            "learning_resources": [],
            "knowledge_concepts": [],
            "assignments": [],
            "examinations": [],
            "owner_commands": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }

    def load(self) -> dict:
        state = self.collection.get("current")
        if state is None:
            return self.empty_state()
        if not isinstance(state, dict) or state.get("schema") != SCHEMA:
            raise LearningPersistenceError("Learning state schema is not recognized")
        if state.get("schema_version") != SCHEMA_VERSION:
            raise LearningPersistenceError("Learning state requires a different migration version")
        # Additive v1 extension: existing G1-A stores did not have interactions.
        state.setdefault("interactions", [])
        state.setdefault("project_proposals", [])
        state.setdefault("handbooks", [])
        state.setdefault("course_profiles", [])
        state.setdefault("course_offerings", [])
        state.setdefault("learning_domains", [])
        state.setdefault("activities", [])
        state.setdefault("preparation_packs", [])
        state.setdefault("external_materials", [])
        state.setdefault("handbook_publications", [])
        state.setdefault("learning_adaptations", [])
        state.setdefault("learning_resources", [])
        state.setdefault("knowledge_concepts", [])
        state.setdefault("assignments", [])
        state.setdefault("examinations", [])
        state.setdefault("owner_commands", [])
        for unit in state.get("units", []):
            unit.setdefault(
                "workflow_state",
                "COMPLETED" if unit.get("status") == "VERIFIED"
                else "IN_PROGRESS" if unit.get("status") in {"STUDYING", "PRACTICING"}
                else "NOT_STARTED",
            )
            unit.setdefault("source_state", "DISCOVERED")
        for session in state.get("sessions", []):
            session.setdefault("ended_at", session.get("completed_at"))
            session.setdefault("duration_minutes", None)
            session.setdefault("duration_seconds", None)
        for activity in state.get("activities", []):
            activity.setdefault(
                "classification_state",
                "CLASSIFIED"
                if activity.get("project_id") and activity.get("unit_id")
                else "INBOX",
            )
            activity.setdefault("activity_status", "COMPLETED")
            if activity.get("activity_type") == "ASSESSMENT":
                activity.setdefault("feedback_status", "COMPLETED")
                activity.setdefault("feedback_versions", [])
                activity.setdefault("assessment_interaction_id", "")
        for handbook in state.get("handbooks", []):
            handbook.setdefault(
                "family_id",
                handbook.get("proposal_id") or handbook.get("id", ""),
            )
        return state

    def initialize(self) -> dict:
        with self.thread_lock, _file_lock(self.lock_path):
            existing = self.collection.get("current")
            if existing is not None:
                return self.load()
            state = self.empty_state()
            self.collection.put(state)
            self.events.append({
                "event_id": uid("levt"),
                "event_type": "learning.schema.initialized",
                "occurred_at": now_iso(),
                "schema_version": SCHEMA_VERSION,
            })
            return state

    def mutate(self, callback, event_factory):
        """Run one atomic state change and one append-only event."""
        with self.thread_lock, _file_lock(self.lock_path):
            previous = self.load()
            state = copy.deepcopy(previous)
            result = callback(state)
            validate_state(state)
            state["updated_at"] = now_iso()
            self.collection.put(state)
            event = event_factory(result, state)
            if event:
                event["event_id"] = event.get("event_id") or uid("levt")
                event["occurred_at"] = event.get("occurred_at") or now_iso()
                try:
                    self.events.append(event)
                except Exception as exc:  # noqa: BLE001 - rollback the business file
                    try:
                        self.collection.put(previous)
                    except Exception as rollback_exc:  # noqa: BLE001
                        raise LearningPersistenceError(
                            f"event append and rollback both failed: {type(rollback_exc).__name__}"
                        ) from rollback_exc
                    raise LearningPersistenceError(
                        f"event append failed; state rolled back: {type(exc).__name__}"
                    ) from exc
            return result, state


def find_by_id(rows: list[dict], item_id: str) -> dict | None:
    return next((row for row in rows if row.get("id") == item_id), None)


def validate_state(state: dict) -> None:
    if not isinstance(state, dict) or state.get("schema") != SCHEMA:
        raise LearningValidationError("invalid Learning state schema")
    if state.get("schema_version") != SCHEMA_VERSION:
        raise LearningValidationError("invalid Learning schema version")
    projects = state.get("projects")
    units = state.get("units")
    sessions = state.get("sessions")
    evidence = state.get("evidence")
    interactions = state.get("interactions", [])
    proposals = state.get("project_proposals", [])
    handbooks = state.get("handbooks", [])
    course_profiles = state.get("course_profiles", [])
    course_offerings = state.get("course_offerings", [])
    learning_domains = state.get("learning_domains", [])
    activities = state.get("activities", [])
    preparation_packs = state.get("preparation_packs", [])
    external_materials = state.get("external_materials", [])
    handbook_publications = state.get("handbook_publications", [])
    learning_adaptations = state.get("learning_adaptations", [])
    learning_resources = state.get("learning_resources", [])
    knowledge_concepts = state.get("knowledge_concepts", [])
    assignments = state.get("assignments", [])
    examinations = state.get("examinations", [])
    owner_commands = state.get("owner_commands", [])
    if not all(isinstance(value, list) for value in (projects, units, sessions, evidence)):
        raise LearningValidationError("Learning collections must be arrays")
    if not all(isinstance(value, list) for value in (interactions, proposals, handbooks)):
        raise LearningValidationError("Learning extension collections must be arrays")
    if not all(
        isinstance(value, list)
        for value in (
            course_profiles, course_offerings, learning_domains, activities,
            preparation_packs, external_materials, handbook_publications,
            learning_adaptations, learning_resources, knowledge_concepts,
            assignments, examinations, owner_commands
        )
    ):
        raise LearningValidationError("Learning portfolio collections must be arrays")
    for name, rows in (
        ("project", projects),
        ("unit", units),
        ("session", sessions),
        ("evidence", evidence),
        ("interaction", interactions),
        ("project proposal", proposals),
        ("handbook", handbooks),
        ("course profile", course_profiles),
        ("course offering", course_offerings),
        ("learning domain", learning_domains),
        ("learning activity", activities),
        ("preparation pack", preparation_packs),
        ("external material", external_materials),
        ("handbook publication", handbook_publications),
        ("learning adaptation", learning_adaptations),
        ("learning resource", learning_resources),
        ("knowledge concept", knowledge_concepts),
        ("learning assignment", assignments),
        ("learning examination", examinations),
        ("owner command", owner_commands),
    ):
        ids = [row.get("id") for row in rows]
        if not all(isinstance(item, str) and item for item in ids) or len(ids) != len(set(ids)):
            raise LearningValidationError(f"duplicate or missing {name} id")
    project_ids = {row["id"] for row in projects}
    unit_ids = {row["id"] for row in units}
    session_ids = {row["id"] for row in sessions}
    for project in projects:
        if project.get("status") not in PROJECT_STATUSES:
            raise LearningValidationError("invalid project status")
    for unit in units:
        if unit.get("project_id") not in project_ids:
            raise LearningValidationError("unit references an unknown project")
        if unit.get("status") not in UNIT_STATUSES:
            raise LearningValidationError("invalid unit status")
        if unit.get("workflow_state") not in UNIT_WORKFLOW_STATES:
            raise LearningValidationError("invalid unit workflow state")
        if unit.get("mastery") not in MASTERY_ORDER:
            raise LearningValidationError("invalid mastery state")
        if unit.get("mastery") in {"VERIFIED", "RETAINED"}:
            raise LearningValidationError("VERIFIED/RETAINED requires a real evaluation process")
    _validate_prerequisite_graph(units)
    for session in sessions:
        if session.get("status") not in SESSION_STATUSES:
            raise LearningValidationError("invalid study-session status")
        if session.get("project_id") not in project_ids or session.get("unit_id") not in unit_ids:
            raise LearningValidationError("study session references unknown entities")
        duration = session.get("duration_minutes")
        if duration is not None and (
            not isinstance(duration, (int, float)) or duration < 0 or duration > 1440
        ):
            raise LearningValidationError("invalid study-session duration")
    for item in evidence:
        if item.get("project_id") not in project_ids or item.get("unit_id") not in unit_ids:
            raise LearningValidationError("evidence references unknown entities")
        if item.get("session_id") not in session_ids:
            raise LearningValidationError("evidence references an unknown session")
        if item.get("self_assessment") not in SELF_ASSESSMENTS:
            raise LearningValidationError("invalid self assessment")
        if item.get("status") != "RESPONSE_RECORDED":
            raise LearningValidationError("invalid evidence state")
        if item.get("mastery_effect") in {"VERIFIED", "RETAINED"}:
            raise LearningValidationError("evidence cannot self-promote to VERIFIED/RETAINED")
    profile_ids = {row["id"] for row in course_profiles}
    offering_ids = {row["id"] for row in course_offerings}
    domain_ids = {row["id"] for row in learning_domains}
    from .learning_portfolio import OFFERING_STATUSES, RESOURCE_STATES

    for profile in course_profiles:
        if not isinstance(profile.get("code"), str) or not profile["code"].strip():
            raise LearningValidationError("course profile code is required")
        if not isinstance(profile.get("canonical_name"), str) or not profile["canonical_name"].strip():
            raise LearningValidationError("course profile name is required")
        if any(ref not in offering_ids for ref in profile.get("offering_ids") or []):
            raise LearningValidationError("course profile references an unknown offering")
    for offering in course_offerings:
        if offering.get("profile_id") not in profile_ids:
            raise LearningValidationError("course offering references an unknown profile")
        if offering.get("project_id") not in project_ids:
            raise LearningValidationError("course offering references an unknown project")
        if offering.get("status") not in OFFERING_STATUSES:
            raise LearningValidationError("invalid course offering status")
        if offering.get("resource_state") not in RESOURCE_STATES:
            raise LearningValidationError("invalid course resource state")
        if any(ref not in domain_ids for ref in offering.get("related_domain_ids") or []):
            raise LearningValidationError("course offering references an unknown learning domain")
        if any(ref not in project_ids for ref in offering.get("related_project_ids") or []):
            raise LearningValidationError("course offering references an unknown related project")
    for domain in learning_domains:
        if domain.get("project_id") not in project_ids:
            raise LearningValidationError("learning domain references an unknown project")
        if any(ref not in offering_ids for ref in domain.get("related_offering_ids") or []):
            raise LearningValidationError("learning domain references an unknown offering")
        if any(ref not in project_ids for ref in domain.get("related_project_ids") or []):
            raise LearningValidationError("learning domain references an unknown related project")
    for assignment in assignments:
        if assignment.get("schema") != "uos.learning.assignment.v1":
            raise LearningValidationError("invalid Learning Assignment schema")
        if assignment.get("course_offering_id") not in offering_ids:
            raise LearningValidationError("Learning Assignment references an unknown course offering")
        if assignment.get("status") not in ASSIGNMENT_STATUSES:
            raise LearningValidationError("invalid Learning Assignment status")
        if not isinstance(assignment.get("revision"), int) or assignment["revision"] < 1:
            raise LearningValidationError("Learning Assignment revision must be positive")
        if not isinstance(assignment.get("artifact_refs", []), list):
            raise LearningValidationError("Learning Assignment artifact_refs must be a list")
    for examination in examinations:
        if examination.get("schema") != "uos.learning.examination.v1":
            raise LearningValidationError("invalid Learning Examination schema")
        if examination.get("course_offering_id") not in offering_ids:
            raise LearningValidationError("Learning Examination references an unknown course offering")
        if examination.get("status") not in EXAMINATION_STATUSES:
            raise LearningValidationError("invalid Learning Examination status")
        if not isinstance(examination.get("revision"), int) or examination["revision"] < 1:
            raise LearningValidationError("Learning Examination revision must be positive")
        if examination.get("academic_classification") != "EXAMINATION":
            raise LearningValidationError("Learning Examination requires explicit academic classification")
        for time_field in ("start_at", "end_at", "due_at"):
            if time_field in examination:
                raise LearningValidationError(
                    "examination time is owned by UOS Calendar, not Learning"
                )
    for activity in activities:
        classification_state = activity.get("classification_state", "CLASSIFIED")
        if classification_state not in ACTIVITY_CLASSIFICATION_STATES:
            raise LearningValidationError("invalid learning activity classification state")
        if classification_state == "INBOX":
            if activity.get("project_id") or activity.get("unit_id"):
                raise LearningValidationError("inbox activity cannot pretend to have a project")
            if activity.get("session_id") or activity.get("evidence_id"):
                raise LearningValidationError("inbox activity cannot own evidence before classification")
        else:
            if activity.get("project_id") not in project_ids:
                raise LearningValidationError("learning activity references an unknown project")
            if activity.get("unit_id") not in unit_ids:
                raise LearningValidationError("learning activity references an unknown unit")
        if activity.get("activity_type") not in ACTIVITY_TYPES:
            raise LearningValidationError("invalid learning activity type")
        if activity.get("activity_status", "COMPLETED") not in ACTIVITY_STATUSES:
            raise LearningValidationError("invalid learning activity status")
        if activity.get("workflow_state") not in UNIT_WORKFLOW_STATES:
            raise LearningValidationError("invalid learning activity workflow state")
        if activity.get("confirmation_state") not in {"DRAFT", "CONFIRMED"}:
            raise LearningValidationError("invalid learning activity confirmation state")
        if "feedback_status" in activity and activity["feedback_status"] not in FEEDBACK_STATUSES:
            raise LearningValidationError("invalid assessment feedback status")
        if "feedback_versions" in activity and not isinstance(activity["feedback_versions"], list):
            raise LearningValidationError("assessment feedback versions must be a list")
        duration = activity.get("duration_minutes")
        if duration is not None and (
            not isinstance(duration, (int, float)) or duration < 0 or duration > 1440
        ):
            raise LearningValidationError("invalid learning activity duration")
    if learning_resources or knowledge_concepts or any(
        isinstance(project.get("winter_plan"), dict) for project in projects
    ):
        from .winter_preparation import validate_winter_state

        validate_winter_state(state)


def _validate_prerequisite_graph(units: list[dict]) -> None:
    by_id = {unit["id"]: unit for unit in units}
    for unit in units:
        for prerequisite in unit.get("prerequisite_unit_refs") or []:
            target = by_id.get(prerequisite)
            if not target:
                raise LearningValidationError("unit references a missing prerequisite")
            if target["id"] == unit["id"]:
                raise LearningValidationError("unit cannot depend on itself")
            if target.get("project_id") != unit.get("project_id"):
                raise LearningValidationError("prerequisite must belong to the same project")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(unit_id: str) -> None:
        if unit_id in visited:
            return
        if unit_id in visiting:
            raise LearningValidationError("prerequisite cycle is not supported")
        visiting.add(unit_id)
        for dependency in by_id[unit_id].get("prerequisite_unit_refs") or []:
            visit(dependency)
        visiting.remove(unit_id)
        visited.add(unit_id)

    for unit_id in by_id:
        visit(unit_id)


class LearningWorkspace:
    """Small domain service used by the CLI/web adapter and tests."""

    def __init__(self, data_dir):
        self.storage = LearningStorage(data_dir)
        self.data_dir = self.storage.data_dir

    def initialize(self) -> dict:
        return self.storage.initialize()

    def state(self) -> dict:
        return self.storage.load()

    def _project(self, state: dict, project_id: str) -> dict:
        project = find_by_id(state["projects"], project_id)
        if not project:
            raise LearningNotFound("Learning project not found")
        return project

    def _unit(self, state: dict, unit_id: str) -> dict:
        unit = find_by_id(state["units"], unit_id)
        if not unit:
            raise LearningNotFound("Learning unit not found")
        return unit

    def _unit_rows(self, state: dict, project_id: str) -> list[dict]:
        return sorted(
            (unit for unit in state["units"] if unit["project_id"] == project_id),
            key=lambda item: (item.get("position", 0), item.get("created_at", "")),
        )

    def _portfolio_context(self, state: dict, project_id: str) -> dict:
        offering = next(
            (
                row for row in state.get("course_offerings", [])
                if row.get("project_id") == project_id
            ),
            None,
        )
        if offering:
            profile = find_by_id(
                state.get("course_profiles", []), offering.get("profile_id")
            )
            domains = [
                row for row in state.get("learning_domains", [])
                if row.get("id") in (offering.get("related_domain_ids") or [])
            ]
            return {
                "course_offering": copy.deepcopy(offering),
                "course_profile": copy.deepcopy(profile) if profile else None,
                "learning_domains": copy.deepcopy(domains),
            }
        domain = next(
            (
                row for row in state.get("learning_domains", [])
                if row.get("project_id") == project_id
            ),
            None,
        )
        if domain:
            related_courses = [
                copy.deepcopy(row)
                for row in state.get("course_offerings", [])
                if row.get("id") in (domain.get("related_offering_ids") or [])
            ]
            return {"learning_domain": copy.deepcopy(domain), "related_courses": related_courses}
        return {}

    def _activity_basis(self, row: dict) -> str:
        source = str(row.get("source") or "").upper()
        if source == "EXAMINER_ANSWER":
            return "ASSESSMENT_DERIVED"
        if source in {"QUICK_CAPTURE", "INBOX_CLASSIFICATION"}:
            return "USER_REPORTED"
        if source in {"SESSION_END"}:
            return "SYSTEM_OBSERVED"
        if row.get("activity_type") == "ASSESSMENT":
            return "ASSESSMENT_DERIVED"
        return "USER_REPORTED"

    def _evidence_basis(self, state: dict, evidence: dict) -> str:
        activity = next(
            (
                row
                for row in reversed(state.get("activities", []))
                if row.get("evidence_id") == evidence.get("id")
            ),
            None,
        )
        if activity and str(activity.get("source") or "").upper() == "EXAMINER_ANSWER":
            return "ASSESSMENT_DERIVED"
        return "USER_REPORTED"

    def _timeline(self, state: dict, project_id: str) -> list[dict]:
        rows = []
        for session in state.get("sessions", []):
            if session.get("project_id") != project_id:
                continue
            if session.get("started_at"):
                rows.append(
                    {
                        "kind": "SESSION_STARTED",
                        "at": session["started_at"],
                        "summary": "开始学习会话",
                        "session_id": session["id"],
                        "unit_id": session.get("unit_id", ""),
                        "basis": "SYSTEM_OBSERVED",
                    }
                )
            if session.get("ended_at") or session.get("completed_at"):
                interrupted = session.get("status") == "CANCELLED"
                rows.append(
                    {
                        "kind": "SESSION_CANCELLED" if interrupted else "SESSION_ENDED",
                        "at": session.get("ended_at") or session.get("completed_at"),
                        "summary": (
                            "中断遗留学习会话 · 未计入学习时长"
                            if interrupted
                            else (
                                f"结束学习会话 · {session.get('duration_minutes')} 分钟"
                                if session.get("duration_minutes") is not None
                                else "结束学习会话 · 时长未记录"
                            )
                        ),
                        "session_id": session["id"],
                        "unit_id": session.get("unit_id", ""),
                        "basis": "SYSTEM_OBSERVED",
                    }
                )
        for activity in state.get("activities", []):
            if activity.get("project_id") != project_id:
                continue
            rows.append(
                {
                    "kind": "ACTIVITY",
                    "at": activity.get("created_at", ""),
                    "summary": activity.get("summary")
                    or activity.get("original_text", "学习活动"),
                    "activity_id": activity.get("id", ""),
                    "unit_id": activity.get("unit_id", ""),
                    "basis": self._activity_basis(activity),
                    "assessment": activity.get("activity_type") == "ASSESSMENT",
                }
            )
        for evidence in state.get("evidence", []):
            if evidence.get("project_id") != project_id:
                continue
            rows.append(
                {
                    "kind": "EVIDENCE",
                    "at": evidence.get("created_at", ""),
                    "summary": (
                        "保存原始回答/笔记 · 自评 "
                        + str(evidence.get("self_assessment") or "UNKNOWN")
                    ),
                    "evidence_id": evidence.get("id", ""),
                    "unit_id": evidence.get("unit_id", ""),
                    "basis": self._evidence_basis(state, evidence),
                    "self_assessment": evidence.get("self_assessment", "UNKNOWN"),
                    "mastery_effect": evidence.get("mastery_effect", "UNKNOWN"),
                }
            )
        return sorted(
            (row for row in rows if row.get("at")),
            key=lambda row: row["at"],
            reverse=True,
        )[:100]

    def _unit_state_detail(self, state: dict, unit: dict) -> dict:
        evidence = [
            copy.deepcopy(row)
            for row in state.get("evidence", [])
            if row.get("unit_id") == unit["id"]
        ]
        for row in evidence:
            row["basis"] = self._evidence_basis(state, row)
        latest = max(evidence, key=lambda row: row.get("created_at", ""), default=None)
        prerequisites = [
            {
                "ref": ref,
                "satisfied": self._prerequisites_satisfied(
                    state, unit
                ),
            }
            for ref in unit.get("prerequisite_unit_refs", [])
        ]
        conditions = [
            {
                "label": "前置单元已完成并有 Evidence",
                "satisfied": all(row["satisfied"] for row in prerequisites)
                if prerequisites
                else True,
                "basis": "SYSTEM_OBSERVED",
            },
            {
                "label": "至少保存一次真实回答、练习或笔记",
                "satisfied": bool(evidence),
                "evidence_refs": [row["id"] for row in evidence],
                "basis": "SYSTEM_OBSERVED",
            },
            {
                "label": "明确一个仍需复习或不确定的点",
                "satisfied": unit.get("workflow_state") == "NEEDS_REVIEW"
                or unit.get("mastery") in {"UNDERSTOOD", "VERIFIED", "RETAINED"},
                "basis": "USER_REPORTED",
            },
            {
                "label": "由用户确认 Unit workflow 完成",
                "satisfied": unit.get("workflow_state") == "COMPLETED",
                "basis": "HUMAN_CONFIRMED",
            },
        ]
        pending = [row["label"] for row in conditions if not row["satisfied"]]
        if unit.get("workflow_state") == "COMPLETED":
            proposal = "COMPLETED"
        elif evidence and len(pending) <= 1:
            proposal = "READY_FOR_USER_CONFIRMATION"
        elif evidence:
            proposal = "EVIDENCE_RECORDED"
        elif unit.get("workflow_state") == "IN_PROGRESS":
            proposal = "NEEDS_DEMONSTRATION"
        else:
            proposal = "NOT_STARTED"
        basis = (
            "ASSESSMENT_DERIVED"
            if any(row["basis"] == "ASSESSMENT_DERIVED" for row in evidence)
            else ("USER_REPORTED" if evidence else "SYSTEM_OBSERVED")
        )
        uncertainty = (
            "尚未产生回答/练习；当前只能确认活动状态。"
            if not evidence
            else (
                "回答或笔记来自用户自评/原始输出；不是独立 VERIFIED。"
                if basis != "ASSESSMENT_DERIVED"
                else "已有 Examiner 评估，但仍不等同长期 RETAINED。"
            )
        )
        return {
            **copy.deepcopy(unit),
            "evidence": evidence,
            "evidence_count": len(evidence),
            "latest_evidence": latest,
            "activity_state": unit.get("workflow_state", "NOT_STARTED"),
            "mastery_state": unit.get("mastery", "UNKNOWN"),
            "mastery_basis": basis,
            "mastery_uncertainty": uncertainty,
            "completion_conditions": conditions,
            "completion_proposal": proposal,
            "completion_not_mastery": True,
        }

    def _project_state_summary(self, state: dict, project: dict) -> dict:
        units = self._unit_rows(state, project["id"])
        sessions = [
            row for row in state["sessions"] if row.get("project_id") == project["id"]
        ]
        activities = [
            row
            for row in state.get("activities", [])
            if row.get("project_id") == project["id"]
        ]
        evidence = [
            row for row in state["evidence"] if row.get("project_id") == project["id"]
        ]
        timeline = self._timeline(state, project["id"])
        completed_minutes = sum(
            float(row.get("duration_minutes") or 0)
            for row in sessions
            if row.get("status") == "COMPLETED"
        )
        open_session = next(
            (row for row in reversed(sessions) if row.get("status") == "OPEN"),
            None,
        )
        latest_assessment = next(
            (
                row
                for row in sorted(
                    (
                        item
                        for item in activities
                        if item.get("activity_type") == "ASSESSMENT"
                    ),
                    key=lambda item: item.get("created_at", ""),
                    reverse=True,
                )
            ),
            None,
        )
        current = self._current_unit(state, project["id"])
        current_detail = (
            self._unit_state_detail(state, current) if current else None
        )
        unknown_topics = [
            row["title"] for row in units if row.get("mastery") == "UNKNOWN"
        ][:12]
        demonstrated_topics = [
            row["title"]
            for row in units
            if row.get("mastery") in {"FAMILIAR", "UNDERSTOOD", "VERIFIED", "RETAINED"}
        ][:12]
        verified_topics = [
            row["title"]
            for row in units
            if row.get("mastery") in {"VERIFIED", "RETAINED"}
        ][:12]
        needs_review_topics = [
            row["title"]
            for row in units
            if row.get("workflow_state") == "NEEDS_REVIEW"
        ][:12]
        return {
            "schema": "uos.learning.state-summary.v1",
            "current_unit": current_detail,
            "activity_state": (
                current.get("workflow_state", "NOT_STARTED")
                if current
                else "NOT_STARTED"
            ),
            "mastery_state": (
                current.get("mastery", "UNKNOWN") if current else "UNKNOWN"
            ),
            "mastery_basis": (
                current_detail.get("mastery_basis", "SYSTEM_OBSERVED")
                if current_detail
                else "SYSTEM_OBSERVED"
            ),
            "last_meaningful_activity": timeline[0] if timeline else None,
            "actual_time_minutes": round(completed_minutes, 2),
            "open_session_started_at": (open_session or {}).get("started_at"),
            "evidence_count": len(evidence),
            "latest_assessment": copy.deepcopy(latest_assessment),
            "demonstrated_topics": demonstrated_topics,
            "verified_topics": verified_topics,
            "unknown_topics": unknown_topics,
            "needs_review_topics": needs_review_topics,
            "requirements": [
                "实际学习时间只证明活动发生。",
                "原始回答/笔记证明有输出，但自评最高到 UNDERSTOOD。",
                "VERIFIED/RETAINED 需要独立评估或延迟检索证据。",
            ],
        }

    def _next_action_basis(self, state: dict, project: dict, action: dict) -> dict:
        units = self._unit_rows(state, project["id"])
        current = self._current_unit(state, project["id"])
        evidence = [
            row
            for row in state.get("evidence", [])
            if row.get("unit_id") == (current or {}).get("id")
        ]
        open_session = next(
            (
                row
                for row in reversed(state["sessions"])
                if row.get("unit_id") == (current or {}).get("id")
                and row.get("status") == "OPEN"
            ),
            None,
        )
        if action.get("kind") == "RESUME_SESSION" and open_session:
            reason = "系统检测到未结束的学习会话。"
            refs = [open_session["id"]]
        elif current and current.get("workflow_state") == "NEEDS_REVIEW":
            reason = "最近学习记录标为需要复习，尚缺稳定掌握证据。"
            refs = [row["id"] for row in evidence]
        elif current and not evidence:
            reason = "当前 Unit 有活动/计划，但还没有真实的回答、练习或笔记。"
            refs = []
        elif current:
            reason = "已有 Evidence，下一步应独立复述或完成一次小测，而不是继续计时。"
            refs = [row["id"] for row in evidence[-3:]]
        elif not units:
            reason = "项目尚未定义 Unit。"
            refs = []
        else:
            reason = "当前状态不支持更高优先级建议。"
            refs = []
        return {
            **copy.deepcopy(action),
            "reason": reason,
            "evidence_basis": "SYSTEM_OBSERVED" if refs else "UNKNOWN",
            "evidence_refs": refs,
            "expected_benefit": (
                "减少重复维护百分比；把下一次行动与真实活动或缺失证据对应。"
            ),
            "requires_user_approval": False,
            "changes_calendar": False,
        }

    def _progress(self, state: dict, project: dict) -> dict:
        units = self._unit_rows(state, project["id"])
        unit_ids = {unit["id"] for unit in units}
        evidence = [row for row in state["evidence"] if row.get("unit_id") in unit_ids]
        evidence_units = {row["unit_id"] for row in evidence}
        started = {unit["id"] for unit in units if unit["status"] in {"STUDYING", "PRACTICING", "VERIFIED"}}
        total = len(units)
        return {
            "total_units": total,
            "started_units": len(started),
            "evidence_units": len(evidence_units),
            "evidence_count": len(evidence),
            "percent": round((len(evidence_units) / total) * 100) if total else 0,
            "coverage_numerator": len(evidence_units),
            "coverage_denominator": sum(bool(unit.get("success_criteria")) for unit in units),
            "label": "有 Evidence 的 Unit 覆盖率",
            "not_mastery": True,
            "explanation": (
                "这个数只表示有多少 Unit 保存过真实输出；它不按时间加权，"
                "也不把 Activity 当成 Knowledge mastery。"
            ),
        }

    def _current_unit(self, state: dict, project_id: str) -> dict | None:
        units = self._unit_rows(state, project_id)
        if not units:
            return None
        open_sessions = [
            row for row in state["sessions"]
            if row.get("project_id") == project_id and row.get("status") == "OPEN"
        ]
        if open_sessions:
            open_unit = find_by_id(units, open_sessions[-1]["unit_id"])
            if open_unit:
                return open_unit
        for unit in units:
            if unit.get("status") in {"STUDYING", "PRACTICING", "NEEDS_REVIEW"}:
                return unit
        for unit in units:
            if unit.get("status") == "PLANNED" and self._prerequisites_satisfied(state, unit):
                return unit
        return units[0]

    def _next_action(self, state: dict, project: dict) -> dict:
        units = self._unit_rows(state, project["id"])
        if project["status"] == "COMPLETED":
            return {
                "kind": "REVIEW_PROJECT",
                "label": "查看已完成项目与学习证据",
                "unit_id": None,
            }
        if project["status"] == "PAUSED":
            return {
                "kind": "RESUME_PROJECT",
                "label": "重新打开项目继续学习",
                "unit_id": None,
            }
        if not units:
            return {"kind": "ADD_UNIT", "label": "添加第一个学习单元", "unit_id": None}
        current = self._current_unit(state, project["id"])
        open_session = next(
            (
                row for row in reversed(state["sessions"])
                if row.get("unit_id") == (current or {}).get("id") and row.get("status") == "OPEN"
            ),
            None,
        )
        if open_session:
            return {
                "kind": "RESUME_SESSION",
                "label": f"继续学习：{current['title']}",
                "unit_id": current["id"],
                "session_id": open_session["id"],
            }
        if current and current.get("workflow_state") == "NEEDS_REVIEW":
            return {
                "kind": "REVIEW_UNIT",
                "label": f"复习并澄清：{current['title']}",
                "unit_id": current["id"],
            }
        if current and current["status"] == "PLANNED":
            return {
                "kind": "START_UNIT",
                "label": f"开始学习：{current['title']}",
                "unit_id": current["id"],
            }
        progress = self._progress(state, project)
        if progress["total_units"] and progress["evidence_units"] == progress["total_units"]:
            return {"kind": "ADD_UNIT", "label": "所有单元已有证据；添加下一单元", "unit_id": None}
        return {
            "kind": "OPEN_STUDY",
            "label": f"学习并记录证据：{current['title']}",
            "unit_id": current["id"],
        }

    def home(self) -> dict:
        state = self.storage.load()
        projects = []
        for project in sorted(state["projects"], key=lambda row: row.get("updated_at", ""), reverse=True):
            progress = self._progress(state, project)
            current = self._current_unit(state, project["id"])
            current_detail = (
                self._unit_state_detail(state, current) if current else None
            )
            next_action = self._next_action_basis(
                state,
                project,
                self._next_action(state, project),
            )
            projects.append({
                **project,
                "current_unit": current_detail,
                "progress": progress,
                "next_action": next_action,
                "state_summary": self._project_state_summary(state, project),
                "timeline": self._timeline(state, project["id"])[:20],
                "portfolio_context": self._portfolio_context(state, project["id"]),
            })
        inbox = sorted(
            (
                copy.deepcopy(row)
                for row in state.get("activities", [])
                if row.get("classification_state") == "INBOX"
                or not row.get("project_id")
                or not row.get("unit_id")
            ),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )
        open_sessions = []
        for session in state["sessions"]:
            if session.get("status") != "OPEN":
                continue
            project = find_by_id(state["projects"], session.get("project_id", ""))
            unit = find_by_id(state["units"], session.get("unit_id", ""))
            open_sessions.append(
                {
                    "id": session["id"],
                    "project_id": session.get("project_id", ""),
                    "project_title": (project or {}).get("title", "未知项目"),
                    "unit_id": session.get("unit_id", ""),
                    "unit_title": (unit or {}).get("title", "未知单元"),
                    "started_at": session.get("started_at", ""),
                }
            )
        return {
            "schema": "uos.learning.home.v1",
            "generated_at": now_iso(),
            "counts": {
                "projects": len(projects),
                "active_projects": sum(row["status"] == "ACTIVE" for row in projects),
                "units": len(state["units"]),
                "sessions": len(state["sessions"]),
                "evidence": len(state["evidence"]),
                "activities": len(state.get("activities", [])),
                "inbox": len(inbox),
            },
            "projects": projects,
            "recently_updated": projects[:5],
            "open_sessions": sorted(
                open_sessions,
                key=lambda row: row.get("started_at", ""),
                reverse=True,
            ),
            "inbox": inbox[:20],
            "pending_materials": sorted(
                (
                    copy.deepcopy(row)
                    for row in state.get("external_materials", [])
                    if row.get("classification_state") == "PENDING"
                ),
                key=lambda row: row.get("received_at", ""),
                reverse=True,
            )[:20],
        }

    def create_project(self, *, title: str, objective: str, motivation: str = "",
                       resource_refs=None, status: str = "ACTIVE") -> dict:
        title = _text(title, "title", required=True, max_length=240)
        objective = _text(objective, "objective", required=True)
        motivation = _text(motivation, "motivation")
        if status not in {"ACTIVE", "PAUSED"}:
            raise LearningValidationError("new project status must be ACTIVE or PAUSED")
        resources = _refs(resource_refs, "resource_refs")

        def mutate(state):
            timestamp = now_iso()
            project = {
                "id": uid("lp"),
                "schema": "uos.learning.project.g1a.v1",
                "title": title,
                "objective": objective,
                "motivation": motivation,
                "resource_refs": resources,
                "status": status,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["projects"].append(project)
            return project

        result, _ = self.storage.mutate(
            mutate,
            lambda project, _state: {
                "event_type": "learning.project.created",
                "project_id": project["id"],
                "payload": {"status": project["status"]},
            },
        )
        return result

    def get_project(self, project_id: str) -> dict:
        state = self.storage.load()
        project = copy.deepcopy(self._project(state, project_id))
        units = [
            self._unit_state_detail(state, row)
            for row in self._unit_rows(state, project_id)
        ]
        sessions = [copy.deepcopy(row) for row in state["sessions"] if row["project_id"] == project_id]
        evidence = [copy.deepcopy(row) for row in state["evidence"] if row["project_id"] == project_id]
        progress = self._progress(state, project)
        raw_current = self._current_unit(state, project_id)
        project["current_unit"] = (
            self._unit_state_detail(state, raw_current) if raw_current else None
        )
        project["next_action"] = self._next_action_basis(
            state,
            project,
            self._next_action(state, project),
        )
        project["progress"] = progress
        project["state_summary"] = self._project_state_summary(state, project)
        project["timeline"] = self._timeline(state, project_id)
        project["units"] = units
        project["sessions"] = sorted(sessions, key=lambda row: row.get("started_at", ""), reverse=True)
        for item in evidence:
            item["basis"] = self._evidence_basis(state, item)
        project["evidence"] = sorted(evidence, key=lambda row: row.get("created_at", ""), reverse=True)
        project["activities"] = sorted(
            (
                copy.deepcopy(row)
                for row in state.get("activities", [])
                if row.get("project_id") == project_id
            ),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )
        project["handbooks"] = [
            copy.deepcopy(row) for row in state.get("handbooks", [])
            if row.get("project_id") == project_id
        ]
        project["preparation_packs"] = [
            copy.deepcopy(row) for row in state.get("preparation_packs", [])
            if row.get("project_id") == project_id
        ]
        project["external_materials"] = [
            copy.deepcopy(row) for row in state.get("external_materials", [])
            if row.get("project_id") == project_id
            and row.get("classification_state") == "ACCEPTED"
        ]
        project["portfolio_context"] = self._portfolio_context(state, project_id)
        return project

    def update_project(self, project_id: str, patch: dict) -> dict:
        allowed = {"title", "objective", "motivation", "resource_refs", "status"}
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(f"unknown project fields: {', '.join(sorted(unknown))}")

        def mutate(state):
            project = self._project(state, project_id)
            if "status" in patch:
                target = str(patch["status"]).upper()
                current = project["status"]
                if target not in PROJECT_STATUSES:
                    raise LearningValidationError("invalid project status")
                if target == "COMPLETED":
                    project_units = self._unit_rows(state, project_id)
                    evidence_units = {
                        row["unit_id"] for row in state["evidence"]
                        if row["unit_id"] in {unit["id"] for unit in project_units}
                    }
                    if not project_units or evidence_units != {unit["id"] for unit in project_units}:
                        raise LearningConflict("project cannot complete before every unit has evidence")
                if current == target:
                    return project
                if current == "COMPLETED" and target != "ACTIVE":
                    raise LearningConflict("a completed project can only be reopened")
                if current == "PAUSED" and target == "ACTIVE":
                    pass
                elif current == "ACTIVE" and target == "PAUSED":
                    pass
                elif target == "COMPLETED":
                    pass
                elif current == "COMPLETED" and target == "ACTIVE":
                    pass
                else:
                    raise LearningConflict(f"unsupported project transition {current} -> {target}")
                project["status"] = target
            for field in ("title", "objective", "motivation"):
                if field in patch:
                    project[field] = _text(patch[field], field, required=field in {"title", "objective"})
            if "resource_refs" in patch:
                project["resource_refs"] = _refs(patch["resource_refs"], "resource_refs")
            project["updated_at"] = now_iso()
            return copy.deepcopy(project)

        result, _ = self.storage.mutate(
            mutate,
            lambda project, _state: {
                "event_type": "learning.project.updated",
                "project_id": project_id,
                "payload": {"status": project["status"], "fields": sorted(patch)},
            },
        )
        return result

    def add_unit(self, project_id: str, *, title: str, objective: str,
                 materials=None, practice: str = "", success_criteria=None,
                 prerequisite_unit_refs=None) -> dict:
        title = _text(title, "title", required=True, max_length=240)
        objective = _text(objective, "objective", required=True)
        materials = _refs(materials, "materials")
        practice = _text(practice, "practice")
        criteria = _lines(success_criteria, "success_criteria")
        prerequisites = _refs(prerequisite_unit_refs, "prerequisite_unit_refs")

        def mutate(state):
            project = self._project(state, project_id)
            if project["status"] == "COMPLETED":
                raise LearningConflict("reopen the completed project before adding a unit")
            existing = self._unit_rows(state, project_id)
            current_ids = {unit["id"] for unit in existing}
            if any(ref not in current_ids for ref in prerequisites):
                raise LearningConflict("prerequisite unit is not in this project")
            timestamp = now_iso()
            unit = {
                "id": uid("lu"),
                "schema": "uos.learning.unit.g1a.v1",
                "project_id": project_id,
                "title": title,
                "objective": objective,
                "materials": materials,
                "practice": practice,
                "success_criteria": criteria,
                "prerequisite_unit_refs": prerequisites,
                "position": len(existing),
                "status": "PLANNED",
                "workflow_state": "NOT_STARTED",
                "source_state": "DISCOVERED",
                "mastery": "UNKNOWN",
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["units"].append(unit)
            project["updated_at"] = timestamp
            return unit

        result, _ = self.storage.mutate(
            mutate,
            lambda unit, _state: {
                "event_type": "learning.unit.created",
                "project_id": project_id,
                "unit_id": unit["id"],
                "payload": {"position": unit["position"]},
            },
        )
        return result

    def update_unit(self, unit_id: str, patch: dict) -> dict:
        allowed = {"title", "objective", "materials", "practice", "success_criteria", "prerequisite_unit_refs"}
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(f"unknown unit fields: {', '.join(sorted(unknown))}")

        def mutate(state):
            unit = self._unit(state, unit_id)
            if "title" in patch:
                unit["title"] = _text(patch["title"], "title", required=True, max_length=240)
            if "objective" in patch:
                unit["objective"] = _text(patch["objective"], "objective", required=True)
            if "materials" in patch:
                unit["materials"] = _refs(patch["materials"], "materials")
            if "practice" in patch:
                unit["practice"] = _text(patch["practice"], "practice")
            if "success_criteria" in patch:
                unit["success_criteria"] = _lines(patch["success_criteria"], "success_criteria")
            if "prerequisite_unit_refs" in patch:
                unit["prerequisite_unit_refs"] = _refs(patch["prerequisite_unit_refs"], "prerequisite_unit_refs")
            unit["updated_at"] = now_iso()
            project = self._project(state, unit["project_id"])
            project["updated_at"] = unit["updated_at"]
            return copy.deepcopy(unit)

        result, _ = self.storage.mutate(
            mutate,
            lambda unit, _state: {
                "event_type": "learning.unit.updated",
                "project_id": unit["project_id"],
                "unit_id": unit["id"],
                "payload": {"fields": sorted(patch)},
            },
        )
        return result

    def reorder_units(self, project_id: str, ordered_unit_ids: list[str]) -> dict:
        ordered = [str(value) for value in ordered_unit_ids]
        if len(ordered) != len(set(ordered)):
            raise LearningValidationError("ordered_unit_ids contains duplicates")

        def mutate(state):
            project = self._project(state, project_id)
            units = self._unit_rows(state, project_id)
            if set(ordered) != {unit["id"] for unit in units}:
                raise LearningConflict("reorder must contain every unit in the project exactly once")
            timestamp = now_iso()
            for position, unit_id in enumerate(ordered):
                unit = self._unit(state, unit_id)
                unit["position"] = position
                unit["updated_at"] = timestamp
            project["updated_at"] = timestamp
            return {"project_id": project_id, "ordered_unit_ids": ordered}

        result, _ = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.units.reordered",
                "project_id": project_id,
                "payload": value,
            },
        )
        return result

    def _prerequisites_satisfied(self, state: dict, unit: dict) -> bool:
        prerequisites = unit.get("prerequisite_unit_refs") or []
        if not prerequisites:
            return True
        evidence_units = {row["unit_id"] for row in state["evidence"]}
        return all(ref in evidence_units for ref in prerequisites)

    def start_session(self, unit_id: str) -> dict:
        def mutate(state):
            unit = self._unit(state, unit_id)
            project = self._project(state, unit["project_id"])
            if project["status"] != "ACTIVE":
                raise LearningConflict("project must be ACTIVE to start a study session")
            open_sessions = [
                row for row in state["sessions"] if row["status"] == "OPEN"
            ]
            same_unit_session = next(
                (
                    row for row in reversed(open_sessions)
                    if row["unit_id"] == unit_id
                ),
                None,
            )
            if same_unit_session:
                return copy.deepcopy(same_unit_session)
            if open_sessions:
                raise LearningConflict(
                    "another study session is already open; resume or end it first"
                )
            if not self._prerequisites_satisfied(state, unit):
                raise LearningConflict("prerequisite units need recorded evidence first")
            timestamp = now_iso()
            if unit["status"] == "PLANNED":
                unit["status"] = "STUDYING"
            elif unit["status"] in {"STUDYING", "PRACTICING", "NEEDS_REVIEW"}:
                unit["status"] = "STUDYING"
            else:
                raise LearningConflict(f"unit cannot start from {unit['status']}")
            unit["workflow_state"] = "IN_PROGRESS"
            unit["updated_at"] = timestamp
            project["updated_at"] = timestamp
            session = {
                "id": uid("ls"),
                "schema": "uos.learning.study-session.g1a.v1",
                "project_id": unit["project_id"],
                "unit_id": unit_id,
                "status": "OPEN",
                "started_at": timestamp,
                "completed_at": None,
                "ended_at": None,
                "duration_minutes": None,
                "duration_seconds": None,
                "notes": "",
            }
            state["sessions"].append(session)
            return session

        result, _ = self.storage.mutate(
            mutate,
            lambda session, _state: {
                "event_type": "learning.session.started",
                "project_id": session["project_id"],
                "unit_id": session["unit_id"],
                "session_id": session["id"],
                "payload": {"status": session["status"]},
            },
        )
        return result

    def get_session(self, session_id: str) -> dict:
        state = self.storage.load()
        session = find_by_id(state["sessions"], session_id)
        if not session:
            raise LearningNotFound("Study session not found")
        result = copy.deepcopy(session)
        result["unit"] = copy.deepcopy(self._unit(state, session["unit_id"]))
        result["project"] = copy.deepcopy(self._project(state, session["project_id"]))
        result["evidence"] = [
            copy.deepcopy(row) for row in state["evidence"]
            if row.get("session_id") == session_id
        ]
        result["activities"] = [
            copy.deepcopy(row) for row in state.get("activities", [])
            if row.get("session_id") == session_id
        ]
        return result

    def end_session(self, session_id: str, *, notes: str = "") -> dict:
        notes = _text(notes, "notes", max_length=50000)

        def mutate(state):
            session = find_by_id(state["sessions"], session_id)
            if not session:
                raise LearningNotFound("Study session not found")
            if session["status"] == "COMPLETED":
                return copy.deepcopy(session)
            if session["status"] != "OPEN":
                raise LearningConflict("only an open study session can be ended")
            project = self._project(state, session["project_id"])
            if project["status"] != "ACTIVE":
                raise LearningConflict("project must be ACTIVE to end a study session")
            timestamp = now_iso()
            try:
                started = datetime.fromisoformat(str(session["started_at"]).replace("Z", "+00:00"))
                ended = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                wall_clock_seconds = max(0, round((ended - started).total_seconds()))
            except (TypeError, ValueError):
                wall_clock_seconds = 0
            stale_open = wall_clock_seconds > 24 * 60 * 60
            duration_seconds = 0 if stale_open else wall_clock_seconds
            session["status"] = "CANCELLED" if stale_open else "COMPLETED"
            session["completed_at"] = timestamp
            session["ended_at"] = timestamp
            session["duration_seconds"] = duration_seconds
            session["duration_minutes"] = round(duration_seconds / 60, 2)
            session["wall_clock_elapsed_seconds"] = wall_clock_seconds
            if stale_open:
                session["interruption_reason"] = "STALE_OPEN_SESSION_EXCEEDED_24H"
            if notes:
                session["notes"] = notes
            project["updated_at"] = timestamp
            return copy.deepcopy(session)

        result, _ = self.storage.mutate(
            mutate,
            lambda session, _state: {
                "event_type": "learning.session.ended",
                "project_id": session["project_id"],
                "unit_id": session["unit_id"],
                "session_id": session["id"],
                "payload": {
                    "status": session["status"],
                    "duration_seconds": session.get("duration_seconds"),
                    "duration_minutes": session.get("duration_minutes"),
                },
            },
        )
        return result

    def save_evidence(self, session_id: str, *, answer: str = "", notes: str = "",
                      self_assessment: str = "READ") -> dict:
        answer = _text(answer, "answer", max_length=100000)
        notes = _text(notes, "notes", max_length=50000)
        if not answer and not notes:
            raise LearningValidationError("answer or notes is required")
        assessment = str(self_assessment or "").upper()
        if assessment not in SELF_ASSESSMENTS:
            raise LearningValidationError(
                "self_assessment must be READ, FAMILIAR or UNDERSTOOD; "
                "VERIFIED/RETAINED require an independent evaluator"
            )
        mastery_effect = "UNDERSTOOD" if assessment == "UNDERSTOOD" else "EMERGING"

        def mutate(state):
            session = find_by_id(state["sessions"], session_id)
            if not session:
                raise LearningNotFound("Study session not found")
            if session["status"] != "OPEN":
                raise LearningConflict("study session is already completed")
            unit = self._unit(state, session["unit_id"])
            project = self._project(state, session["project_id"])
            if project["status"] != "ACTIVE":
                raise LearningConflict("project must be ACTIVE to save evidence")
            timestamp = now_iso()
            evidence = {
                "id": uid("lev"),
                "schema": "uos.learning.evidence.g1a.v1",
                "project_id": session["project_id"],
                "unit_id": session["unit_id"],
                "session_id": session["id"],
                "raw_answer": answer,
                "notes": notes,
                "self_assessment": assessment,
                "mastery_effect": mastery_effect,
                "status": "RESPONSE_RECORDED",
                "created_at": timestamp,
            }
            state["evidence"].append(evidence)
            session["notes"] = notes
            session["status"] = "COMPLETED"
            session["completed_at"] = timestamp
            session["ended_at"] = timestamp
            try:
                started = datetime.fromisoformat(
                    str(session["started_at"]).replace("Z", "+00:00")
                )
                ended = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                duration_seconds = max(0, round((ended - started).total_seconds()))
            except (TypeError, ValueError):
                duration_seconds = 0
            session["duration_seconds"] = duration_seconds
            session["duration_minutes"] = round(duration_seconds / 60, 2)
            unit["status"] = "PRACTICING"
            if unit.get("workflow_state") != "NEEDS_REVIEW":
                unit["workflow_state"] = "IN_PROGRESS"
            if MASTERY_ORDER[mastery_effect] > MASTERY_ORDER[unit["mastery"]]:
                unit["mastery"] = mastery_effect
            unit["updated_at"] = timestamp
            project["updated_at"] = timestamp
            return evidence

        result, _ = self.storage.mutate(
            mutate,
            lambda evidence, _state: {
                "event_type": "learning.evidence.recorded",
                "project_id": evidence["project_id"],
                "unit_id": evidence["unit_id"],
                "session_id": evidence["session_id"],
                "evidence_id": evidence["id"],
                "payload": {
                    "self_assessment": evidence["self_assessment"],
                    "mastery_effect": evidence["mastery_effect"],
                    "status": evidence["status"],
                },
            },
        )
        return result

    def record_interaction(self, interaction: dict) -> dict:
        """Persist one original-message + compiled-task trace."""
        if not isinstance(interaction, dict):
            raise LearningValidationError("interaction must be an object")
        original = _text(
            interaction.get("original_user_message"),
            "original_user_message",
            required=True,
            max_length=12000,
        )
        spec = interaction.get("task_spec")
        prompt = interaction.get("compiled_prompt")
        if not isinstance(spec, dict):
            raise LearningValidationError("task_spec must be an object")
        if not isinstance(prompt, str) or not prompt.strip():
            raise LearningValidationError("compiled_prompt is required")

        def mutate(state):
            timestamp = now_iso()
            row = copy.deepcopy(interaction)
            row["id"] = row.get("id") or uid("lint")
            row["schema"] = "uos.learning.interaction.g1a.v1"
            row["original_user_message"] = original
            row["status"] = row.get("status") or "COMPILED"
            row["created_at"] = timestamp
            row["updated_at"] = timestamp
            row.setdefault("correction_history", [])
            state["interactions"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.interaction.compiled",
                "project_id": row.get("task_spec", {}).get("learning_project_ref") or "",
                "unit_id": row.get("task_spec", {}).get("learning_unit_ref") or "",
                "interaction_id": row["id"],
                "payload": {
                    "task_type": row.get("task_spec", {}).get("task_type"),
                    "selected_agent_role": row.get("task_spec", {}).get(
                        "selected_agent_role"
                    ),
                    "status": row["status"],
                },
            },
        )
        return result

    def get_interaction(self, interaction_id: str) -> dict:
        row = find_by_id(self.storage.load().get("interactions", []), interaction_id)
        if not row:
            raise LearningNotFound("Learning interaction not found")
        return copy.deepcopy(row)

    def update_interaction(self, interaction_id: str, patch: dict) -> dict:
        allowed = {
            "status",
            "task_spec",
            "compiled_prompt",
            "context_summary",
            "interpretation",
            "result",
            "result_history",
            "correction_history",
            "assessment_operation_id",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown interaction fields: {', '.join(sorted(unknown))}"
            )
        if "task_spec" in patch and not isinstance(patch["task_spec"], dict):
            raise LearningValidationError("task_spec must be an object")
        if "compiled_prompt" in patch:
            _text(patch["compiled_prompt"], "compiled_prompt", required=True)

        def mutate(state):
            row = find_by_id(state.get("interactions", []), interaction_id)
            if not row:
                raise LearningNotFound("Learning interaction not found")
            for key, value in patch.items():
                row[key] = copy.deepcopy(value)
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.interaction.updated",
                "project_id": row.get("task_spec", {}).get("learning_project_ref") or "",
                "unit_id": row.get("task_spec", {}).get("learning_unit_ref") or "",
                "interaction_id": interaction_id,
                "payload": {
                    "status": row.get("status"),
                    "task_type": row.get("task_spec", {}).get("task_type"),
                    "selected_agent_role": row.get("task_spec", {}).get(
                        "selected_agent_role"
                    ),
                },
            },
        )
        return result

    def interactions(self, *, limit: int = 30) -> list[dict]:
        rows = self.storage.load().get("interactions", [])
        rows = sorted(rows, key=lambda row: row.get("updated_at", ""), reverse=True)
        return [copy.deepcopy(row) for row in rows[: max(1, min(int(limit or 30), 100))]]

    def record_project_proposal(self, proposal: dict) -> dict:
        if not isinstance(proposal, dict):
            raise LearningValidationError("project proposal must be an object")
        demand = _text(
            proposal.get("original_demand"),
            "original_demand",
            required=True,
            max_length=12000,
        )

        def mutate(state):
            timestamp = now_iso()
            row = copy.deepcopy(proposal)
            row["id"] = row.get("id") or uid("lprop")
            row["schema"] = "uos.learning.project_proposal.g1b.v1"
            row["original_demand"] = demand
            row["status"] = row.get("status") or "DRAFT"
            row["stage"] = row.get("stage") or "CONTEXT_ASSEMBLING"
            row["revision_history"] = row.get("revision_history") or []
            row["created_at"] = timestamp
            row["updated_at"] = timestamp
            state["project_proposals"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.project_proposal.created",
                "project_id": "",
                "proposal_id": row["id"],
                "payload": {"status": row["status"], "stage": row["stage"]},
            },
        )
        return result

    def get_project_proposal(self, proposal_id: str) -> dict:
        row = find_by_id(self.storage.load().get("project_proposals", []), proposal_id)
        if not row:
            raise LearningNotFound("Learning project proposal not found")
        return copy.deepcopy(row)

    def update_project_proposal(self, proposal_id: str, patch: dict) -> dict:
        if not isinstance(patch, dict):
            raise LearningValidationError("proposal patch must be an object")
        allowed = {
            "status",
            "stage",
            "context",
            "blueprint",
            "resources",
            "resource_errors",
            "handbook_id",
            "handbook_markdown",
            "assumptions",
            "unknowns",
            "error",
            "approved_project_id",
            "revision_history",
            "constraints",
            "mapper_run",
            "tutor_run",
            "stage_history",
            "selected_round_refs",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown proposal fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = find_by_id(state.get("project_proposals", []), proposal_id)
            if not row:
                raise LearningNotFound("Learning project proposal not found")
            for key, value in patch.items():
                row[key] = copy.deepcopy(value)
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.project_proposal.updated",
                "project_id": row.get("approved_project_id") or "",
                "proposal_id": proposal_id,
                "payload": {
                    "status": row.get("status"),
                    "stage": row.get("stage"),
                    "fields": sorted(patch),
                },
            },
        )
        return result

    def project_proposals(self, *, status: str = "", limit: int = 30) -> list[dict]:
        rows = self.storage.load().get("project_proposals", [])
        if status:
            rows = [row for row in rows if row.get("status") == status]
        rows = sorted(rows, key=lambda row: row.get("updated_at", ""), reverse=True)
        return [copy.deepcopy(row) for row in rows[: max(1, min(int(limit or 30), 100))]]

    def record_handbook(self, handbook: dict) -> dict:
        if not isinstance(handbook, dict):
            raise LearningValidationError("handbook must be an object")
        markdown = str(handbook.get("markdown") or "").strip()
        if not markdown:
            raise LearningValidationError("handbook markdown is required")

        def mutate(state):
            timestamp = now_iso()
            row = copy.deepcopy(handbook)
            row["id"] = row.get("id") or uid("lhb")
            row["schema"] = "uos.learning.handbook.g1b.v1"
            row["markdown"] = markdown
            row["created_at"] = timestamp
            row["family_id"] = (
                row.get("family_id")
                or row.get("proposal_id")
                or row["id"]
            )
            same = [
                item for item in state["handbooks"]
                if (
                    item.get("family_id")
                    or item.get("proposal_id")
                    or item.get("id")
                ) == row["family_id"]
            ]
            row["version"] = max(
                [int(item.get("version") or 0) for item in same] or [0]
            ) + 1
            state["handbooks"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.handbook.created",
                "project_id": row.get("project_id") or "",
                "proposal_id": row.get("proposal_id") or "",
                "handbook_id": row["id"],
                "payload": {"version": row["version"]},
            },
        )
        return result

    def get_handbook(self, handbook_id: str) -> dict:
        row = find_by_id(self.storage.load().get("handbooks", []), handbook_id)
        if not row:
            raise LearningNotFound("Learning handbook not found")
        return copy.deepcopy(row)

    def create_handbook_version(
        self,
        source_handbook_id: str,
        *,
        markdown: str,
        title: str = "",
        metadata: dict | None = None,
        resources=None,
    ) -> dict:
        source = self.get_handbook(source_handbook_id)
        merged_metadata = copy.deepcopy(source.get("metadata") or {})
        merged_metadata.update(copy.deepcopy(metadata or {}))
        merged_metadata["base_handbook_id"] = source_handbook_id
        merged_resources = _refs(
            list(source.get("resources") or []) + list(resources or []),
            "resources",
        )
        return self.record_handbook({
            "family_id": source.get("family_id")
            or source.get("proposal_id")
            or source["id"],
            "proposal_id": source.get("proposal_id", ""),
            "project_id": source.get("project_id", ""),
            "title": title or source.get("title", ""),
            "markdown": markdown,
            "resources": merged_resources,
            "metadata": merged_metadata,
        })

    def update_handbook(self, handbook_id: str, patch: dict) -> dict:
        allowed = {"project_id", "title", "markdown", "resources", "metadata"}
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown handbook fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = find_by_id(state.get("handbooks", []), handbook_id)
            if not row:
                raise LearningNotFound("Learning handbook not found")
            for key, value in patch.items():
                row[key] = copy.deepcopy(value)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.handbook.updated",
                "project_id": row.get("project_id") or "",
                "proposal_id": row.get("proposal_id") or "",
                "handbook_id": handbook_id,
                "payload": {"fields": sorted(patch)},
            },
        )
        return result

    def handbooks(self, *, project_id: str = "", proposal_id: str = "",
                  limit: int = 30) -> list[dict]:
        rows = self.storage.load().get("handbooks", [])
        if project_id:
            rows = [row for row in rows if row.get("project_id") == project_id]
        if proposal_id:
            rows = [row for row in rows if row.get("proposal_id") == proposal_id]
        rows = sorted(rows, key=lambda row: row.get("created_at", ""), reverse=True)
        return [copy.deepcopy(row) for row in rows[: max(1, min(int(limit or 30), 100))]]

    def events(self, *, project_id: str = "", limit: int = 50) -> list[dict]:
        rows = self.storage.events.tail(max(1, min(int(limit or 50), 500)))
        if project_id:
            rows = [row for row in rows if row.get("project_id") == project_id]
        return rows

    def page_state(self) -> dict:
        home = self.home()
        return {
            "home": home,
            "data_dir_kind": "isolated-learning-workspace" if self.data_dir else "unknown",
            "evaluator_available": False,
            "mastery_ceiling": "UNDERSTOOD",
        }
