"""Winter Preparation learning layer on top of the existing Learning store.

The service intentionally writes into ``learning_workspace.json``. It does not
own a second database, a calendar, an evaluator model or a scheduler.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from .learning import (
    LearningConflict,
    LearningNotFound,
    LearningValidationError,
    MASTERY_ORDER,
    find_by_id,
)
from .store import now_iso, uid

SNAPSHOT_SCHEMA = "uos.learning.winter.snapshot.v1"
PLAN_SCHEMA = "uos.learning.winter-plan.v1"
RESOURCE_SCHEMA = "uos.learning.resource.v1"
CONCEPT_SCHEMA = "uos.learning.concept.v1"
TASK_SCHEMA = "uos.learning.winter-task.v1"
EVIDENCE_SCHEMA = "uos.learning.winter-evidence.v1"

EVIDENCE_TYPES = {
    "WRITTEN_SOLUTION",
    "EXERCISE",
    "IMPLEMENTATION",
    "EXPLANATION",
    "REVIEW",
}
OUTCOMES = {"SUCCESSFUL", "NEEDS_REWORK"}
SCOPES = {"STANDARD", "UNFAMILIAR"}
VERIFICATIONS = {"SELF_CHECK", "PEER_OR_TUTOR_REVIEWED"}
WORKFLOW_VALUES = {"NOT_STARTED", "IN_PROGRESS", "NEEDS_REVIEW", "COMPLETED"}
LEVEL_EVIDENCE = {
    1: {"EXPLANATION", "WRITTEN_SOLUTION", "REVIEW"},
    2: {"WRITTEN_SOLUTION", "EXERCISE", "IMPLEMENTATION", "REVIEW"},
    3: EVIDENCE_TYPES,
}


def _curriculum() -> dict:
    path = Path(__file__).with_name("winter_preparation_curriculum.v1.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LearningValidationError("winter curriculum manifest cannot be loaded") from exc
    if not isinstance(data, dict) or data.get("schema") != "uos.learning.winter-curriculum.v1":
        raise LearningValidationError("winter curriculum manifest schema is invalid")
    return data


def _stable_id(prefix: str, key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _text(value, field: str, *, required: bool = False, max_length: int = 12000) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise LearningValidationError(f"{field} is required")
    if len(text) > max_length:
        raise LearningValidationError(f"{field} is too long")
    return text


def _string_list(value, field: str, *, max_items: int = 100) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise LearningValidationError(f"{field} must be a list")
    result: list[str] = []
    for item in value:
        text = _text(item, field, max_length=800)
        if text and text not in result:
            result.append(text)
    if len(result) > max_items:
        raise LearningValidationError(f"{field} has too many items")
    return result


def _eligible(evidence_type: str, target_level: int, scope: str) -> bool:
    if target_level not in LEVEL_EVIDENCE or evidence_type not in LEVEL_EVIDENCE[target_level]:
        return False
    if target_level == 3:
        return scope == "UNFAMILIAR"
    return scope == "STANDARD"


def _winter_project(state: dict) -> dict | None:
    return next(
        (
            project
            for project in state.get("projects", [])
            if isinstance(project.get("winter_plan"), dict)
        ),
        None,
    )


def _task_units(state: dict, project_id: str) -> list[dict]:
    return [
        unit
        for unit in state.get("units", [])
        if unit.get("project_id") == project_id
        and isinstance(unit.get("winter_task"), dict)
    ]


def _unit_by_key(state: dict, task_key: str) -> dict | None:
    key = str(task_key or "").upper()
    return next(
        (
            unit
            for unit in state.get("units", [])
            if isinstance(unit.get("winter_task"), dict)
            and unit["winter_task"].get("task_key") == key
        ),
        None,
    )


def _winter_evidence(state: dict, unit_id: str | None = None) -> list[dict]:
    rows = [
        evidence
        for evidence in state.get("evidence", [])
        if isinstance(evidence.get("winter_evidence"), dict)
        and (unit_id is None or evidence.get("unit_id") == unit_id)
    ]
    return sorted(rows, key=lambda row: row.get("created_at", ""), reverse=True)


def validate_winter_state(state: dict) -> None:
    """Validate the additive Winter layer without changing legacy Learning data."""
    resources = state.get("learning_resources", [])
    concepts = state.get("knowledge_concepts", [])
    projects = [p for p in state.get("projects", []) if isinstance(p.get("winter_plan"), dict)]
    if len(projects) > 1:
        raise LearningValidationError("only one Winter Preparation project is supported")
    if not isinstance(resources, list) or not isinstance(concepts, list):
        raise LearningValidationError("Winter resource and concept collections must be arrays")

    resource_ids: set[str] = set()
    resource_keys: set[str] = set()
    for resource in resources:
        resource_id = resource.get("id")
        key = resource.get("resource_key")
        if not isinstance(resource_id, str) or not resource_id or resource_id in resource_ids:
            raise LearningValidationError("invalid or duplicate Winter resource id")
        if resource.get("schema") != RESOURCE_SCHEMA:
            raise LearningValidationError("invalid Winter resource schema")
        if not isinstance(key, str) or not key or key in resource_keys:
            raise LearningValidationError("invalid or duplicate Winter resource key")
        if resource.get("status") not in {"AVAILABLE", "PENDING"}:
            raise LearningValidationError("invalid Winter resource status")
        if resource.get("origin") not in {
            "ORIGINAL_MATERIAL", "OFFICIAL_SOURCE", "PENDING_OFFICIAL_MATERIAL"
        }:
            raise LearningValidationError("invalid Winter resource origin")
        resource_ids.add(resource_id)
        resource_keys.add(key)

    concept_ids: set[str] = set()
    concept_keys: set[str] = set()
    for concept in concepts:
        concept_id = concept.get("id")
        key = concept.get("concept_key")
        if not isinstance(concept_id, str) or not concept_id or concept_id in concept_ids:
            raise LearningValidationError("invalid or duplicate knowledge concept id")
        if concept.get("schema") != CONCEPT_SCHEMA:
            raise LearningValidationError("invalid knowledge concept schema")
        if not isinstance(key, str) or not key or key in concept_keys:
            raise LearningValidationError("invalid or duplicate knowledge concept key")
        level = concept.get("mastery_level")
        target = concept.get("target_level")
        if isinstance(level, bool) or not isinstance(level, int) or level not in {0, 1, 2, 3}:
            raise LearningValidationError("concept mastery_level must be L0..L3")
        if isinstance(target, bool) or not isinstance(target, int) or target not in {1, 2, 3}:
            raise LearningValidationError("concept target_level must be L1..L3")
        concept_ids.add(concept_id)
        concept_keys.add(key)

    if not projects:
        return
    project = projects[0]
    plan = project["winter_plan"]
    if plan.get("schema") != PLAN_SCHEMA or plan.get("scope") != "WINTER_PREPARATION_ONLY":
        raise LearningValidationError("invalid Winter plan scope or schema")
    if plan.get("spring_timetable_created") is not False:
        raise LearningValidationError("Winter plan cannot create a spring timetable")
    tracks = plan.get("tracks")
    if not isinstance(tracks, list) or len(tracks) != 4:
        raise LearningValidationError("Winter plan requires exactly four learning tracks")
    track_ids = {track.get("id") for track in tracks}
    if len(track_ids) != 4 or "integration_project" in track_ids:
        raise LearningValidationError("Winter track ids are invalid")

    units = _task_units(state, project.get("id", ""))
    task_keys: set[str] = set()
    unit_by_key: dict[str, dict] = {}
    for unit in units:
        task = unit["winter_task"]
        key = task.get("task_key")
        if task.get("schema") != TASK_SCHEMA:
            raise LearningValidationError("invalid Winter task schema")
        if not isinstance(key, str) or not key or key in task_keys:
            raise LearningValidationError("invalid or duplicate Winter task key")
        if task.get("track_id") not in track_ids | {"integration_project"}:
            raise LearningValidationError("Winter task references an unknown track")
        minutes = task.get("estimated_minutes")
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 60 or minutes > 180:
            raise LearningValidationError("Winter task estimate must be 60..180 minutes")
        if not isinstance(task.get("optional"), bool):
            raise LearningValidationError("Winter task optional flag must be boolean")
        if any(ref not in concept_ids for ref in task.get("concept_ids", [])):
            raise LearningValidationError("Winter task references an unknown concept")
        if any(ref not in concept_ids for ref in task.get("prerequisite_concept_ids", [])):
            raise LearningValidationError("Winter task references an unknown prerequisite concept")
        if any(ref not in resource_ids for ref in unit.get("materials", [])):
            raise LearningValidationError("Winter task references an unknown resource")
        task_keys.add(key)
        unit_by_key[key] = unit

    for key, unit in unit_by_key.items():
        task = unit["winter_task"]
        if any(ref not in task_keys for ref in task.get("prerequisite_task_keys", [])):
            raise LearningValidationError("Winter task references an unknown prerequisite task")
        if unit.get("workflow_state") not in WORKFLOW_VALUES:
            raise LearningValidationError("Winter task workflow state is invalid")
        if unit.get("workflow_state") != "NOT_STARTED":
            if any(
                unit_by_key[ref]["workflow_state"] != "COMPLETED"
                for ref in task.get("prerequisite_task_keys", [])
            ):
                raise LearningValidationError("Winter task cannot start before prerequisites are completed")

    evidence_rows = _winter_evidence(state)
    for evidence in evidence_rows:
        meta = evidence["winter_evidence"]
        if meta.get("schema") != EVIDENCE_SCHEMA:
            raise LearningValidationError("invalid Winter evidence schema")
        unit = find_by_id(units, evidence.get("unit_id"))
        if not unit or meta.get("task_key") != unit["winter_task"].get("task_key"):
            raise LearningValidationError("Winter evidence references an unknown task")
        if meta.get("evidence_type") not in EVIDENCE_TYPES:
            raise LearningValidationError("invalid Winter evidence type")
        if meta.get("outcome") not in OUTCOMES or meta.get("scope") not in SCOPES:
            raise LearningValidationError("invalid Winter evidence outcome or scope")
        target = meta.get("target_level")
        if isinstance(target, bool) or not isinstance(target, int) or target not in {1, 2, 3}:
            raise LearningValidationError("Winter evidence target level is invalid")
        selected = meta.get("concept_ids")
        if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)):
            raise LearningValidationError("Winter evidence must select unique concepts")
        if any(ref not in unit["winter_task"].get("concept_ids", []) for ref in selected):
            raise LearningValidationError("Winter evidence selects a concept not linked to its task")
        if meta.get("outcome") == "SUCCESSFUL" and not _eligible(
            meta["evidence_type"], target, meta["scope"]
        ):
            raise LearningValidationError("this evidence cannot support the requested mastery level")

    for key, unit in unit_by_key.items():
        rows = _winter_evidence(state, unit["id"])
        has_success = any(row["winter_evidence"]["outcome"] == "SUCCESSFUL" for row in rows)
        if unit.get("workflow_state") == "COMPLETED" and not has_success:
            raise LearningValidationError("a Winter task requires successful evidence before completion")
        if unit.get("workflow_state") == "NEEDS_REVIEW" and not rows:
            raise LearningValidationError("a Winter review state requires recorded evidence")

    for concept in concepts:
        expected = 0
        for evidence in evidence_rows:
            meta = evidence["winter_evidence"]
            if meta["outcome"] == "SUCCESSFUL" and concept["id"] in meta["concept_ids"]:
                if _eligible(meta["evidence_type"], meta["target_level"], meta["scope"]):
                    expected = max(expected, meta["target_level"])
        if concept.get("mastery_level") != expected:
            raise LearningValidationError("concept mastery must be derived from supporting evidence")


class WinterPreparationService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def bootstrap(self) -> dict:
        manifest = _curriculum()
        plan_source = manifest["plan"]

        def mutate(state):
            existing = _winter_project(state)
            if existing:
                return {"project_id": existing["id"], "created": False}
            timestamp = now_iso()
            resource_map: dict[str, str] = {}
            for source in manifest["resources"]:
                resource_id = _stable_id("lr", f"winter-resource:{source['resource_key']}")
                if find_by_id(state.get("learning_resources", []), resource_id):
                    raise LearningConflict("Winter resource id already belongs to another record")
                resource_map[source["resource_key"]] = resource_id
                resource = copy.deepcopy(source)
                resource.update({
                    "id": resource_id,
                    "schema": RESOURCE_SCHEMA,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                })
                state.setdefault("learning_resources", []).append(resource)

            concept_map: dict[str, str] = {}
            for source in manifest["concepts"]:
                concept_id = _stable_id("kc", f"winter-concept:{source['concept_key']}")
                if find_by_id(state.get("knowledge_concepts", []), concept_id):
                    raise LearningConflict("knowledge concept id already belongs to another record")
                concept_map[source["concept_key"]] = concept_id
                state.setdefault("knowledge_concepts", []).append({
                    "id": concept_id,
                    "schema": CONCEPT_SCHEMA,
                    "concept_key": source["concept_key"],
                    "title": source["title"],
                    "summary": source["summary"],
                    "target_level": source["target_level"],
                    "mastery_level": 0,
                    "supporting_evidence_ids": [],
                    "mastery_history": [],
                    "needs_review": False,
                    "last_review_note": "",
                    "created_at": timestamp,
                    "updated_at": timestamp,
                })

            project_id = uid("lp")
            plan = copy.deepcopy(plan_source)
            plan["bootstrap_key"] = ""
            plan["track_order"] = [track["id"] for track in manifest["tracks"]]
            plan["tracks"] = copy.deepcopy(manifest["tracks"])
            project = {
                "id": project_id,
                "schema": "uos.learning.project.g1a.v1",
                "title": plan_source["title"],
                "objective": plan_source["objective"],
                "motivation": plan_source["motivation"],
                "resource_refs": [resource_map[item["resource_key"]] for item in manifest["resources"]],
                "status": "ACTIVE",
                "kind": "GENERAL",
                "portfolio_visible": True,
                "bootstrap_key": plan_source["bootstrap_key"],
                "winter_plan": plan,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["projects"].append(project)

            per_track_position: dict[str, int] = {}
            key_to_unit_id: dict[str, str] = {}
            for source in manifest["tasks"]:
                track_id = source["track_id"]
                position_in_track = per_track_position.get(track_id, 0)
                stored_order = 100 + position_in_track if source["optional"] else position_in_track
                per_track_position[track_id] = position_in_track + 1
                unit_id = uid("lu")
                key_to_unit_id[source["task_key"]] = unit_id
                prerequisites = [key_to_unit_id[key] for key in source["prerequisite_task_keys"]]
                resource_ids = [resource_map[key] for key in source["resource_keys"]]
                winter_task = {
                    "schema": TASK_SCHEMA,
                    "task_key": source["task_key"],
                    "track_id": track_id,
                    "why_matters": source["why_matters"],
                    "steps": list(source["steps"]),
                    "required_exercises": list(source["required_exercises"]),
                    "expected_output": source["expected_output"],
                    "estimated_minutes": source["estimated_minutes"],
                    "optional": source["optional"],
                    "suggested_week": source["suggested_week"],
                    "priority": source["priority"],
                    "order": stored_order,
                    "concept_ids": [concept_map[key] for key in source["concept_keys"]],
                    "prerequisite_concept_ids": [
                        concept_map[key] for key in source["prerequisite_concept_keys"]
                    ],
                    "prerequisite_task_keys": list(source["prerequisite_task_keys"]),
                    "related_task_keys": [],
                    "definition_of_done": list(source["acceptance_criteria"]),
                }
                state["units"].append({
                    "id": unit_id,
                    "schema": "uos.learning.unit.g1a.v1",
                    "project_id": project_id,
                    "title": source["title"],
                    "objective": source["objective"],
                    "materials": resource_ids,
                    "practice": "\n".join(source["required_exercises"]),
                    "success_criteria": list(source["acceptance_criteria"]),
                    "prerequisite_unit_refs": prerequisites,
                    "position": len(state["units"]),
                    "status": "PLANNED",
                    "workflow_state": "NOT_STARTED",
                    "source_state": "MAPPED",
                    "mastery": "UNKNOWN",
                    "bootstrap_key": f"winter-task:{source['task_key']}",
                    "winter_task": winter_task,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                })
            return {
                "project_id": project_id,
                "created": True,
                "tasks": len(manifest["tasks"]),
                "resources": len(manifest["resources"]),
                "concepts": len(manifest["concepts"]),
            }

        result, _state = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.winter.bootstrapped",
                "project_id": value["project_id"],
                "payload": value,
            },
        )
        snapshot = self.snapshot()
        snapshot["last_action"] = {"kind": "bootstrap", **result}
        return snapshot

    def snapshot(self) -> dict:
        state = self.storage.load()
        project = _winter_project(state)
        manifest = _curriculum()
        if not project:
            return {
                "schema": SNAPSHOT_SCHEMA,
                "generated_at": now_iso(),
                "initialized": False,
                "preview": {
                    "title": manifest["plan"]["title"],
                    "weeks": manifest["plan"]["weeks"],
                    "weekly_target_minutes": manifest["plan"]["weekly_target_minutes"],
                    "tasks": len(manifest["tasks"]),
                    "resources": len(manifest["resources"]),
                    "concepts": len(manifest["concepts"]),
                },
            }
        plan = project["winter_plan"]
        units = _task_units(state, project["id"])
        unit_by_ref = {unit["id"]: unit for unit in units}
        unit_by_key = {unit["winter_task"]["task_key"]: unit for unit in units}
        resources_by_id = {
            row["id"]: row for row in state.get("learning_resources", [])
        }
        concepts_by_id = {
            row["id"]: row for row in state.get("knowledge_concepts", [])
        }
        evidence_rows = _winter_evidence(state)
        evidence_by_unit: dict[str, list[dict]] = {}
        for evidence in evidence_rows:
            evidence_by_unit.setdefault(evidence["unit_id"], []).append(evidence)

        track_order = list(plan.get("track_order") or [track["id"] for track in plan["tracks"]])
        track_order.append("integration_project")
        ordered_units = sorted(
            units,
            key=lambda unit: (
                track_order.index(unit["winter_task"]["track_id"])
                if unit["winter_task"]["track_id"] in track_order else 99,
                unit["winter_task"].get("order", 999),
                unit["id"],
            ),
        )

        concept_usage: dict[str, list[str]] = {}
        for unit in units:
            for concept_id in unit["winter_task"]["concept_ids"]:
                concept_usage.setdefault(concept_id, []).append(unit["winter_task"]["task_key"])

        tasks: list[dict] = []
        missing_by_task: dict[str, list[str]] = {}
        evidence_by_key: dict[str, list[dict]] = {}
        for unit in ordered_units:
            task = unit["winter_task"]
            key = task["task_key"]
            rows = evidence_by_unit.get(unit["id"], [])
            evidence_by_key[key] = rows
            missing = [
                ref
                for ref in task.get("prerequisite_task_keys", [])
                if ref not in unit_by_key
                or unit_by_key[ref].get("workflow_state") != "COMPLETED"
            ]
            missing_by_task[key] = missing
            successful = [row for row in rows if row["winter_evidence"]["outcome"] == "SUCCESSFUL"]
            if unit.get("workflow_state") == "COMPLETED":
                status = "COMPLETED"
            elif unit.get("workflow_state") == "NEEDS_REVIEW":
                status = "NEEDS_REVIEW"
            elif unit.get("workflow_state") == "IN_PROGRESS":
                status = "IN_PROGRESS"
            elif task.get("optional"):
                status = "BLOCKED_OPTIONAL" if missing else "AVAILABLE_OPTIONAL"
            else:
                status = "BLOCKED" if missing else "AVAILABLE"

            task_resources = []
            for resource_id in unit.get("materials", []):
                resource = resources_by_id.get(resource_id)
                if not resource:
                    continue
                binding = next(
                    (
                        item for item in resource.get("bindings", [])
                        if key in item.get("task_keys", [])
                    ),
                    {},
                )
                task_resources.append({
                    "id": resource["id"],
                    "resource_key": resource["resource_key"],
                    "title": resource["title"],
                    "resource_type": resource["resource_type"],
                    "course_code": resource.get("course_code", ""),
                    "origin": resource.get("origin"),
                    "status": resource.get("status"),
                    "source_url": resource.get("source_url", ""),
                    "source_name": resource.get("source_name", ""),
                    "location": copy.deepcopy(binding.get("location", {})),
                    "reading_objective": binding.get("reading_objective", ""),
                    "topics": list(binding.get("topics", [])),
                    "notes": resource.get("notes", ""),
                    "notes_origin": resource.get("notes_origin", ""),
                    "file_name": resource.get("file_name", ""),
                    "sha256": resource.get("sha256", ""),
                })

            linked_concepts = []
            for concept_id in task.get("concept_ids", []):
                concept = concepts_by_id.get(concept_id)
                if concept:
                    linked_concepts.append({
                        "id": concept_id,
                        "concept_key": concept["concept_key"],
                        "title": concept["title"],
                        "mastery_level": concept["mastery_level"],
                        "target_level": concept["target_level"],
                        "needs_review": bool(concept.get("needs_review")),
                    })
            prerequisite_concepts = [
                {
                    "id": concept_id,
                    "concept_key": concepts_by_id[concept_id]["concept_key"],
                    "title": concepts_by_id[concept_id]["title"],
                    "mastery_level": concepts_by_id[concept_id]["mastery_level"],
                }
                for concept_id in task.get("prerequisite_concept_ids", [])
                if concept_id in concepts_by_id
            ]

            related = []
            seen_related = set()
            for other in ordered_units:
                other_task = other["winter_task"]
                other_key = other_task["task_key"]
                if other_key == key or other_key in seen_related:
                    continue
                shared = sorted(set(task.get("concept_ids", [])) & set(other_task.get("concept_ids", [])))
                relation = ""
                if key in other_task.get("prerequisite_task_keys", []):
                    relation = "DEPENDENT_TASK"
                elif other_key in task.get("prerequisite_task_keys", []):
                    relation = "PREREQUISITE_TASK"
                elif shared:
                    relation = "SHARED_CONCEPT"
                if relation:
                    seen_related.add(other_key)
                    related.append({
                        "id": other["id"],
                        "task_key": other_key,
                        "title": other["title"],
                        "relation": relation,
                        "shared_concepts": [
                            concepts_by_id[ref]["title"] for ref in shared if ref in concepts_by_id
                        ],
                    })

            tasks.append({
                "id": unit["id"],
                "task_key": key,
                "title": unit["title"],
                "objective": unit["objective"],
                "why_matters": task["why_matters"],
                "track_id": task["track_id"],
                "estimated_minutes": task["estimated_minutes"],
                "optional": task["optional"],
                "suggested_week": task.get("suggested_week"),
                "priority": task["priority"],
                "order": task["order"],
                "workflow_state": unit.get("workflow_state", "NOT_STARTED"),
                "derived_status": status,
                "blocked_by_task_keys": missing,
                "prerequisite_tasks": [
                    {
                        "task_key": ref,
                        "id": unit_by_key[ref]["id"] if ref in unit_by_key else "",
                        "title": unit_by_key[ref]["title"] if ref in unit_by_key else ref,
                        "completed": ref not in missing,
                    }
                    for ref in task.get("prerequisite_task_keys", [])
                ],
                "prerequisite_concepts": prerequisite_concepts,
                "steps": list(task["steps"]),
                "required_exercises": list(task["required_exercises"]),
                "expected_output": task["expected_output"],
                "acceptance_criteria": list(task.get("definition_of_done", unit.get("success_criteria", []))),
                "resources": task_resources,
                "linked_concepts": linked_concepts,
                "related_tasks": related,
                "evidence_count": len(rows),
                "successful_evidence_count": len(successful),
                "evidence_missing": unit.get("workflow_state") in {"IN_PROGRESS", "NEEDS_REVIEW", "COMPLETED"}
                and not successful,
                "evidence": [self._public_evidence(row, concepts_by_id) for row in rows[:12]],
                "can_move_up": False,
                "can_move_down": False,
            })

        task_by_key = {task["task_key"]: task for task in tasks}

        def order_can_change(track_id: str, ordered: list[str]) -> bool:
            position = {key: index for index, key in enumerate(ordered)}
            for key in ordered:
                task = task_by_key[key]
                for prerequisite in task["prerequisite_tasks"]:
                    ref = prerequisite["task_key"]
                    if ref in position and position[ref] > position[key]:
                        return False
            return True

        for track_id in track_order:
            movable = [
                task["task_key"] for task in tasks
                if task["track_id"] == track_id and not task["optional"]
            ]
            for index, key in enumerate(movable):
                task = task_by_key[key]
                if index > 0:
                    candidate = movable[:]
                    candidate[index - 1], candidate[index] = candidate[index], candidate[index - 1]
                    task["can_move_up"] = order_can_change(track_id, candidate)
                if index + 1 < len(movable):
                    candidate = movable[:]
                    candidate[index], candidate[index + 1] = candidate[index + 1], candidate[index]
                    task["can_move_down"] = order_can_change(track_id, candidate)

        tracks = []
        for track in plan.get("tracks", []):
            members = [task for task in tasks if task["track_id"] == track["id"]]
            tracks.append({
                **copy.deepcopy(track),
                "task_ids": [task["id"] for task in members],
                "task_keys": [task["task_key"] for task in members],
                "required_minutes": sum(
                    task["estimated_minutes"] for task in members if not task["optional"]
                ),
                "required_count": sum(not task["optional"] for task in members),
                "completed_count": sum(task["derived_status"] == "COMPLETED" for task in members),
            })

        public_evidence_all = [
            self._public_evidence(row, concepts_by_id) for row in evidence_rows[:100]
        ]
        for task in tasks:
            task["evidence"] = task["evidence"][:12]
            for item in task["evidence"]:
                item["task_id"] = task["id"]

        public_concepts = []
        for concept in sorted(
            state.get("knowledge_concepts", []),
            key=lambda row: (row.get("needs_review", False), row["mastery_level"] < row["target_level"])
            , reverse=True,
        ):
            public_concepts.append({
                **copy.deepcopy(concept),
                "mastery_label": f"L{concept['mastery_level']}",
                "linked_task_keys": concept_usage.get(concept["id"], []),
                "is_weak": concept["mastery_level"] < concept["target_level"],
                "evidence_count": sum(
                    concept["id"] in row["winter_evidence"]["concept_ids"]
                    for row in evidence_rows
                ),
            })

        public_resources = []
        for resource in state.get("learning_resources", []):
            keys = []
            for binding in resource.get("bindings", []):
                for key in binding.get("task_keys", []):
                    if key not in keys:
                        keys.append(key)
            public_resources.append({
                **copy.deepcopy(resource),
                "related_task_keys": keys,
                "related_tasks": [
                    {"id": task_by_key[key]["id"], "task_key": key, "title": task_by_key[key]["title"]}
                    for key in keys if key in task_by_key
                ],
            })

        weekly_target = plan.get("weekly_target_minutes", [480, 600])
        journey = []
        for week in range(1, int(plan.get("weeks", 6)) + 1):
            members = [
                task for task in tasks
                if not task["optional"] and task.get("suggested_week") == week
            ]
            journey.append({
                "week": week,
                "label": f"Week {week}",
                "target_min_minutes": weekly_target[0],
                "target_max_minutes": weekly_target[1],
                "planned_minutes": sum(task["estimated_minutes"] for task in members),
                "completed_minutes": sum(
                    task["estimated_minutes"] for task in members
                    if task["derived_status"] == "COMPLETED"
                ),
                "task_ids": [task["id"] for task in members],
                "task_keys": [task["task_key"] for task in members],
                "mostly_completed": bool(members) and all(
                    task["derived_status"] == "COMPLETED" for task in members
                ),
            })

        required_tasks = [task for task in tasks if not task["optional"]]
        completed = [task for task in required_tasks if task["derived_status"] == "COMPLETED"]
        active = [task for task in required_tasks if task["derived_status"] == "IN_PROGRESS"]
        needs_review = [task for task in required_tasks if task["derived_status"] == "NEEDS_REVIEW"]
        available = [task for task in required_tasks if task["derived_status"] == "AVAILABLE"]
        blocked = [task for task in required_tasks if task["derived_status"] == "BLOCKED"]
        evidence_missing = [task for task in tasks if task["evidence_missing"]]
        successful_evidence_count = sum(
            row["winter_evidence"]["outcome"] == "SUCCESSFUL" for row in evidence_rows
        )
        mastery_distribution = {
            f"L{level}": sum(concept["mastery_level"] == level for concept in state.get("knowledge_concepts", []))
            for level in range(4)
        }
        progress = {
            "required_total": len(required_tasks),
            "completed_required": len(completed),
            "in_progress_required": len(active),
            "needs_review_required": len(needs_review),
            "available_required": len(available),
            "blocked_required": len(blocked),
            "evidence_recorded": len(evidence_rows),
            "successful_evidence": successful_evidence_count,
            "total_required_minutes": sum(task["estimated_minutes"] for task in required_tasks),
            "completed_required_minutes": sum(task["estimated_minutes"] for task in completed),
            "mastery_distribution": mastery_distribution,
            "evidence_not_mastery": True,
            "task_completion_requires_successful_evidence": True,
        }

        review_candidates = [
            {
                "id": concept["id"],
                "concept_key": concept["concept_key"],
                "title": concept["title"],
                "mastery_level": concept["mastery_level"],
                "target_level": concept["target_level"],
                "last_review_note": concept.get("last_review_note", ""),
                "linked_task_keys": concept_usage.get(concept["id"], []),
            }
            for concept in public_concepts
            if concept.get("needs_review")
        ]
        weak_concepts = [
            {
                "id": concept["id"],
                "concept_key": concept["concept_key"],
                "title": concept["title"],
                "mastery_level": concept["mastery_level"],
                "target_level": concept["target_level"],
                "linked_task_keys": concept["linked_task_keys"],
            }
            for concept in public_concepts
            if concept["is_weak"]
        ]

        next_member = (
            active[0] if active else needs_review[0] if needs_review
            else sorted(available, key=lambda row: row["priority"])[0] if available else None
        )
        if next_member:
            reason = (
                "继续正在进行的任务" if next_member in active
                else "先用新证据处理需要复习的概念" if next_member in needs_review
                else "前置已完成，这是当前优先级最高的可做任务"
            )
            next_action = {
                "kind": "TASK",
                "task_id": next_member["id"],
                "task_key": next_member["task_key"],
                "title": next_member["title"],
                "reason": reason,
            }
        elif len(completed) == len(required_tasks) and required_tasks:
            next_action = {
                "kind": "REVIEW",
                "task_id": "",
                "task_key": "",
                "title": "Review weak concepts with new evidence",
                "reason": "所有必修任务已有成功证据；下一步用新情境证据巩固仍低于目标等级的概念。",
            }
        else:
            next_action = {
                "kind": "NONE",
                "task_id": "",
                "task_key": "",
                "title": "No available action",
                "reason": "没有满足前置条件的任务。",
            }

        return {
            "schema": SNAPSHOT_SCHEMA,
            "generated_at": now_iso(),
            "initialized": True,
            "project": {
                "id": project["id"],
                "title": project["title"],
                "objective": project["objective"],
                "motivation": project["motivation"],
                "status": project["status"],
                "bootstrap_key": project.get("bootstrap_key", ""),
            },
            "plan": copy.deepcopy(plan),
            "tracks": tracks,
            "integration_project": {
                **copy.deepcopy(plan.get("integration_project", {})),
                "tasks": [
                    task for task in tasks if task["track_id"] == "integration_project"
                ],
                "required_minutes": sum(
                    task["estimated_minutes"] for task in tasks
                    if task["track_id"] == "integration_project"
                ),
            },
            "tasks": tasks,
            "resources": public_resources,
            "concepts": public_concepts,
            "evidence": public_evidence_all,
            "journey": journey,
            "progress": progress,
            "available_now": [task["task_key"] for task in sorted(available, key=lambda row: row["priority"])],
            "blocked": [task["task_key"] for task in blocked],
            "needs_review": [task["task_key"] for task in needs_review],
            "evidence_missing": [task["task_key"] for task in evidence_missing],
            "review_concepts": review_candidates,
            "weak_concepts": weak_concepts,
            "next_action": next_action,
        }

    def _public_evidence(self, evidence: dict, concepts_by_id: dict[str, dict]) -> dict:
        meta = evidence["winter_evidence"]
        content = str(evidence.get("raw_answer") or "")
        return {
            "id": evidence["id"],
            "session_id": evidence.get("session_id", ""),
            "task_key": meta.get("task_key", ""),
            "title": meta.get("title", ""),
            "evidence_type": meta.get("evidence_type", ""),
            "outcome": meta.get("outcome", ""),
            "scope": meta.get("scope", ""),
            "target_level": meta.get("target_level"),
            "concept_ids": list(meta.get("concept_ids", [])),
            "concepts": [
                {
                    "id": ref,
                    "title": concepts_by_id.get(ref, {}).get("title", ref),
                }
                for ref in meta.get("concept_ids", [])
            ],
            "verification": meta.get("verification", "SELF_CHECK"),
            "basis": "USER_REPORTED",
            "reflection": evidence.get("notes", ""),
            "content_excerpt": content[:500],
            "content_truncated": len(content) > 500,
            "created_at": evidence.get("created_at", ""),
            "status": evidence.get("status", "RESPONSE_RECORDED"),
        }

    def update_task(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise LearningValidationError("payload must be an object")
        unit_id = _text(payload.get("task_id"), "task_id", required=True, max_length=120)
        target = _text(payload.get("workflow_state"), "workflow_state", required=True).upper()
        if target not in WORKFLOW_VALUES:
            raise LearningValidationError("workflow_state is invalid")

        def mutate(state):
            unit = find_by_id(state.get("units", []), unit_id)
            if not unit or not isinstance(unit.get("winter_task"), dict):
                raise LearningNotFound("Winter task not found")
            task = unit["winter_task"]
            key = task["task_key"]
            previous = unit.get("workflow_state", "NOT_STARTED")
            rows = _winter_evidence(state, unit_id)
            successful = any(row["winter_evidence"]["outcome"] == "SUCCESSFUL" for row in rows)
            missing = []
            for ref in task.get("prerequisite_task_keys", []):
                prerequisite = _unit_by_key(state, ref)
                if not prerequisite or prerequisite.get("workflow_state") != "COMPLETED":
                    missing.append(ref)
            if target != "NOT_STARTED" and missing:
                raise LearningConflict(
                    f"prerequisite tasks must be completed first: {', '.join(missing)}"
                )
            if target == "NOT_STARTED":
                if rows or previous != "NOT_STARTED":
                    raise LearningConflict("started or evidence-bearing tasks cannot be reset to not started")
            elif target == "NEEDS_REVIEW" and not rows and previous == "NOT_STARTED":
                raise LearningConflict("record evidence or start the task before marking it for review")
            elif target == "COMPLETED" and not successful:
                raise LearningConflict("record successful evidence before completing this task")
            unit["workflow_state"] = target
            if target == "IN_PROGRESS":
                unit["status"] = "STUDYING"
            elif target == "NEEDS_REVIEW":
                unit["status"] = "NEEDS_REVIEW"
            elif target == "COMPLETED":
                unit["status"] = "PRACTICING"
            else:
                unit["status"] = "PLANNED"
            timestamp = now_iso()
            unit["updated_at"] = timestamp
            project = self.workspace._project(state, unit["project_id"])
            project["updated_at"] = timestamp
            return {"task_key": key, "from": previous, "to": target}

        result, _state = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.winter.task_workflow.updated",
                "project_id": _winter_project(_state)["id"],
                "unit_id": unit_id,
                "payload": value,
            },
        )
        snapshot = self.snapshot()
        snapshot["last_action"] = {"kind": "update_task", **result}
        return snapshot

    def reorder_tasks(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise LearningValidationError("payload must be an object")
        track_id = _text(payload.get("track_id"), "track_id", required=True, max_length=120)
        ordered_ids = _string_list(payload.get("ordered_task_ids"), "ordered_task_ids", max_items=80)

        def mutate(state):
            project = _winter_project(state)
            if not project:
                raise LearningConflict("Winter Preparation is not initialized")
            units = _task_units(state, project["id"])
            members = [
                unit for unit in units
                if unit["winter_task"]["track_id"] == track_id
                and not unit["winter_task"].get("optional")
            ]
            expected = {unit["id"] for unit in members}
            if not members:
                raise LearningValidationError("track has no reorderable tasks")
            if len(ordered_ids) != len(expected) or set(ordered_ids) != expected:
                raise LearningValidationError("reorder must contain every required task in the track once")
            position = {unit_id: index for index, unit_id in enumerate(ordered_ids)}
            for unit in members:
                for ref in unit["winter_task"].get("prerequisite_task_keys", []):
                    prerequisite = _unit_by_key(state, ref)
                    if (
                        prerequisite
                        and prerequisite["id"] in position
                        and position[prerequisite["id"]] > position[unit["id"]]
                    ):
                        raise LearningConflict(
                            f"{ref} must stay before {unit['winter_task']['task_key']} in the recommended order"
                        )
            timestamp = now_iso()
            for index, unit_id in enumerate(ordered_ids):
                unit = find_by_id(members, unit_id)
                unit["winter_task"]["order"] = index
                unit["updated_at"] = timestamp
            project["winter_plan"]["last_reordered_track"] = track_id
            project["winter_plan"]["last_reordered_at"] = timestamp
            project["updated_at"] = timestamp
            return {
                "track_id": track_id,
                "ordered_task_keys": [
                    find_by_id(members, unit_id)["winter_task"]["task_key"] for unit_id in ordered_ids
                ],
            }

        result, _state = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.winter.tasks.reordered",
                "project_id": _winter_project(_state)["id"],
                "payload": value,
            },
        )
        snapshot = self.snapshot()
        snapshot["last_action"] = {"kind": "reorder_tasks", **result}
        return snapshot

    def record_evidence(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise LearningValidationError("payload must be an object")
        unit_id = _text(payload.get("task_id"), "task_id", required=True, max_length=120)
        evidence_type = _text(payload.get("evidence_type"), "evidence_type", required=True).upper()
        outcome = _text(payload.get("outcome"), "outcome", required=True).upper()
        scope = _text(payload.get("scope", "STANDARD"), "scope", required=True).upper()
        verification = _text(
            payload.get("verification", "SELF_CHECK"), "verification", required=True
        ).upper()
        try:
            target_level = int(payload.get("target_level"))
        except (TypeError, ValueError) as exc:
            raise LearningValidationError("target_level must be 1, 2 or 3") from exc
        if isinstance(payload.get("target_level"), bool) or target_level not in {1, 2, 3}:
            raise LearningValidationError("target_level must be 1, 2 or 3")
        if evidence_type not in EVIDENCE_TYPES:
            raise LearningValidationError("evidence_type is invalid")
        if outcome not in OUTCOMES:
            raise LearningValidationError("outcome is invalid")
        if scope not in SCOPES:
            raise LearningValidationError("scope is invalid")
        if verification not in VERIFICATIONS:
            raise LearningValidationError("verification is invalid")
        if outcome == "SUCCESSFUL" and not _eligible(evidence_type, target_level, scope):
            raise LearningValidationError(
                "successful evidence type/scope cannot support the selected mastery level"
            )
        title = _text(payload.get("title"), "title", max_length=240)
        content = _text(payload.get("content"), "content", required=True, max_length=100000)
        if len(content) < 10:
            raise LearningValidationError("evidence content must be substantive")
        reflection = _text(payload.get("reflection"), "reflection", max_length=50000)
        concept_ids = _string_list(payload.get("concept_ids"), "concept_ids", max_items=20)
        if not concept_ids:
            raise LearningValidationError("select at least one linked concept")

        def mutate(state):
            unit = find_by_id(state.get("units", []), unit_id)
            if not unit or not isinstance(unit.get("winter_task"), dict):
                raise LearningNotFound("Winter task not found")
            task = unit["winter_task"]
            allowed_concepts = set(task.get("concept_ids", []))
            if any(ref not in allowed_concepts for ref in concept_ids):
                raise LearningValidationError("evidence may only select concepts linked to this task")
            project = self.workspace._project(state, unit["project_id"])
            timestamp = now_iso()
            session_id = uid("ls")
            evidence_id = uid("lev")
            session = {
                "id": session_id,
                "schema": "uos.learning.study-session.g1a.v1",
                "project_id": unit["project_id"],
                "unit_id": unit_id,
                "status": "COMPLETED",
                "started_at": timestamp,
                "completed_at": timestamp,
                "ended_at": timestamp,
                "duration_seconds": 0,
                "duration_minutes": 0,
                "notes": "Winter evidence capture; zero timed-study duration recorded.",
                "source": "WINTER_EVIDENCE_CAPTURE",
            }
            winter_evidence = {
                "schema": EVIDENCE_SCHEMA,
                "task_key": task["task_key"],
                "title": title or f"{task['task_key']} · {evidence_type.replace('_', ' ').title()}",
                "evidence_type": evidence_type,
                "outcome": outcome,
                "scope": scope,
                "target_level": target_level,
                "concept_ids": concept_ids,
                "verification": verification,
                "recorded_at": timestamp,
            }
            evidence = {
                "id": evidence_id,
                "schema": "uos.learning.evidence.g1a.v1",
                "project_id": unit["project_id"],
                "unit_id": unit_id,
                "session_id": session_id,
                "raw_answer": content,
                "notes": reflection,
                "self_assessment": "UNDERSTOOD" if outcome == "SUCCESSFUL" else "FAMILIAR",
                "mastery_effect": "UNDERSTOOD" if outcome == "SUCCESSFUL" else "EMERGING",
                "status": "RESPONSE_RECORDED",
                "source": "WINTER_EVIDENCE_CAPTURE",
                "created_at": timestamp,
                "winter_evidence": winter_evidence,
            }
            state["sessions"].append(session)
            state["evidence"].append(evidence)

            # The evidence capture starts or flags the standard Unit workflow but
            # never marks the task completed.
            previous_workflow = unit.get("workflow_state", "NOT_STARTED")
            if previous_workflow == "NOT_STARTED":
                missing = [
                    ref for ref in task.get("prerequisite_task_keys", [])
                    if not _unit_by_key(state, ref)
                    or _unit_by_key(state, ref).get("workflow_state") != "COMPLETED"
                ]
                if missing:
                    raise LearningConflict(
                        f"prerequisite tasks must be completed first: {', '.join(missing)}"
                    )
                unit["workflow_state"] = "IN_PROGRESS"
                unit["status"] = "STUDYING"
            if outcome == "NEEDS_REWORK":
                unit["workflow_state"] = "NEEDS_REVIEW"
                unit["status"] = "NEEDS_REVIEW"
            effect = evidence["mastery_effect"]
            if MASTERY_ORDER[effect] > MASTERY_ORDER[unit.get("mastery", "UNKNOWN")]:
                unit["mastery"] = effect
            unit["updated_at"] = timestamp
            project["updated_at"] = timestamp

            history_rows = []
            for concept in state.get("knowledge_concepts", []):
                if concept["id"] not in concept_ids:
                    continue
                concept["supporting_evidence_ids"].append(evidence_id)
                before = int(concept.get("mastery_level", 0))
                after = before
                if outcome == "SUCCESSFUL":
                    concept["needs_review"] = False
                    concept["last_review_note"] = ""
                    if target_level > before and _eligible(evidence_type, target_level, scope):
                        after = target_level
                        concept["mastery_level"] = after
                        concept["mastery_history"].append({
                            "evidence_id": evidence_id,
                            "from": before,
                            "to": after,
                            "recorded_at": timestamp,
                            "basis": "USER_REPORTED_EVIDENCE",
                            "verification": verification,
                        })
                else:
                    concept["needs_review"] = True
                    note = reflection or title or content[:180]
                    concept["last_review_note"] = note[:500]
                concept["updated_at"] = timestamp
                history_rows.append({
                    "concept_key": concept["concept_key"],
                    "from": before,
                    "to": after,
                })
            return {
                "evidence_id": evidence_id,
                "session_id": session_id,
                "task_key": task["task_key"],
                "outcome": outcome,
                "concept_changes": history_rows,
                "task_completed": False,
            }

        result, _state = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.winter.evidence.recorded",
                "project_id": _winter_project(_state)["id"],
                "unit_id": unit_id,
                "session_id": value["session_id"],
                "evidence_id": value["evidence_id"],
                "payload": {
                    "task_key": value["task_key"],
                    "outcome": value["outcome"],
                    "concept_changes": value["concept_changes"],
                    "evidence_type": evidence_type,
                    "target_level": target_level,
                    "scope": scope,
                },
            },
        )
        snapshot = self.snapshot()
        snapshot["last_action"] = {"kind": "record_evidence", **result}
        return snapshot
