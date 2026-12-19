"""Pending external Learning materials received through Cairn intake."""
from __future__ import annotations

import copy
import re

from .learning import LearningNotFound, LearningValidationError, _text, find_by_id
from .store import now_iso, uid

MATERIAL_SCHEMA = "uos.learning.external-material.v1"
CLASSIFICATION_STATES = {"PENDING", "ACCEPTED", "REJECTED"}
INSPECTION_STATES = {
    "DISCOVERED", "RETRIEVED", "PARSED", "INSPECTED", "MAPPED", "FAILED",
}


class LearningMaterialsService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def record(self, payload: dict) -> dict:
        cairn_ref = _text(
            payload.get("cairn_ref"), "cairn_ref", required=True, max_length=500
        )
        original_filename = _text(
            payload.get("original_filename"),
            "original_filename",
            required=True,
            max_length=260,
        )
        source = _text(
            payload.get("source") or "cairn-external-intake",
            "source",
            required=True,
            max_length=80,
        )
        content_sha256 = _text(
            payload.get("content_sha256") or "",
            "content_sha256",
            max_length=128,
        )
        inspection_state = str(
            payload.get("inspection_state") or "RETRIEVED"
        ).upper()
        if inspection_state not in INSPECTION_STATES:
            raise LearningValidationError("invalid inspection_state")
        suggested = copy.deepcopy(payload.get("suggested_classification") or {})

        def mutate(state):
            existing = next(
                (
                    row for row in state.get("external_materials", [])
                    if row.get("cairn_ref") == cairn_ref
                ),
                None,
            )
            if existing:
                return copy.deepcopy(existing)
            timestamp = now_iso()
            row = {
                "id": uid("lmat"),
                "schema": MATERIAL_SCHEMA,
                "cairn_ref": cairn_ref,
                "source_ref": _text(
                    payload.get("source_ref") or cairn_ref,
                    "source_ref",
                    max_length=500,
                ),
                "source": source,
                "original_filename": original_filename,
                "safe_filename": re.sub(
                    r"[^A-Za-z0-9._-]+", "_", original_filename
                )[:180] or "material.bin",
                "content_sha256": content_sha256.upper(),
                "media_type": _text(
                    payload.get("media_type") or "application/octet-stream",
                    "media_type",
                    max_length=160,
                ),
                "size_bytes": max(0, int(payload.get("size_bytes") or 0)),
                "received_at": _text(
                    payload.get("received_at") or timestamp,
                    "received_at",
                    max_length=80,
                ),
                "source_conversation": _text(
                    payload.get("source_conversation") or "",
                    "source_conversation",
                    max_length=240,
                ),
                "accompanying_text": _text(
                    payload.get("accompanying_text") or "",
                    "accompanying_text",
                    max_length=12000,
                ),
                "transport_receipt_ref": _text(
                    payload.get("transport_receipt_ref") or "",
                    "transport_receipt_ref",
                    max_length=240,
                ),
                "inspection_state": inspection_state,
                "inspected": inspection_state == "INSPECTED",
                "classification_state": "PENDING",
                "project_id": "",
                "domain_id": "",
                "unit_id": "",
                "toefl_skill": "",
                "suggested_classification": suggested,
                "classification_reason": _text(
                    payload.get("classification_reason") or "",
                    "classification_reason",
                    max_length=1000,
                ),
                "decision_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["external_materials"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.external_material.received",
                "project_id": "",
                "unit_id": "",
                "payload": {
                    "material_id": row["id"],
                    "cairn_ref": row["cairn_ref"],
                    "inspection_state": row["inspection_state"],
                },
            },
        )
        return result

    def list(self, *, state: str = "", limit: int = 50) -> list[dict]:
        rows = sorted(
            self.storage.load().get("external_materials", []),
            key=lambda row: row.get("received_at", ""),
            reverse=True,
        )
        if state:
            rows = [
                row for row in rows
                if row.get("classification_state") == state.upper()
            ]
        return [copy.deepcopy(row) for row in rows[:max(1, min(200, int(limit)))]]

    def get(self, material_id: str) -> dict:
        row = find_by_id(
            self.storage.load().get("external_materials", []), material_id
        )
        if not row:
            raise LearningNotFound("External Learning material not found")
        return copy.deepcopy(row)

    def classify(self, material_id: str, payload: dict) -> dict:
        project_id = _text(
            payload.get("project_id"), "project_id", required=True, max_length=120
        )
        domain_id = _text(
            payload.get("domain_id") or "",
            "domain_id",
            max_length=120,
        )
        unit_id = _text(
            payload.get("unit_id") or "",
            "unit_id",
            max_length=120,
        )
        toefl_skill = str(payload.get("toefl_skill") or "").lower()
        if toefl_skill and toefl_skill not in {
            "reading", "listening", "speaking", "writing",
        }:
            raise LearningValidationError("invalid TOEFL skill")

        def mutate(state):
            row = find_by_id(state.get("external_materials", []), material_id)
            if not row:
                raise LearningNotFound("External Learning material not found")
            project = find_by_id(state.get("projects", []), project_id)
            if not project:
                raise LearningValidationError("classification project does not exist")
            if domain_id and not find_by_id(
                state.get("learning_domains", []), domain_id
            ):
                raise LearningValidationError("classification domain does not exist")
            if unit_id:
                unit = find_by_id(state.get("units", []), unit_id)
                if not unit or unit.get("project_id") != project_id:
                    raise LearningValidationError(
                        "classification unit does not belong to project"
                    )
            before = {
                "classification_state": row.get("classification_state"),
                "project_id": row.get("project_id"),
                "unit_id": row.get("unit_id"),
                "toefl_skill": row.get("toefl_skill", ""),
            }
            row["classification_state"] = "ACCEPTED"
            row["project_id"] = project_id
            row["domain_id"] = domain_id
            row["unit_id"] = unit_id
            row["toefl_skill"] = toefl_skill
            row["decision_history"].append({
                "at": now_iso(),
                "decision": "ACCEPTED",
                "before": before,
                "reason": _text(
                    payload.get("reason") or "user_confirmed",
                    "reason",
                    max_length=500,
                ),
            })
            row["updated_at"] = now_iso()
            # Reclassification is a move: a material has one canonical project
            # association. Remove the old back-reference in the same atomic
            # state mutation before adding the new one.
            for other in state.get("projects", []):
                if other.get("id") == project_id:
                    continue
                other["resource_refs"] = [
                    ref for ref in other.get("resource_refs", [])
                    if ref != row["cairn_ref"]
                ]
            if row["cairn_ref"] not in project.setdefault("resource_refs", []):
                project["resource_refs"].append(row["cairn_ref"])
            project["updated_at"] = row["updated_at"]
            for candidate_pack in state.get("preparation_packs", []):
                candidate_pack["resources"] = [
                    resource
                    for resource in candidate_pack.get("resources", [])
                    if resource.get("material_id") != row["id"]
                ]
            if toefl_skill:
                pack = next(
                    (
                        item for item in state.get("preparation_packs", [])
                        if item.get("key") == "toefl_preparation_pack"
                    ),
                    None,
                )
                if pack:
                    pack.setdefault("resources", [])
                    pack["resources"].append({
                        "material_id": row["id"],
                        "cairn_ref": row["cairn_ref"],
                        "title": row["original_filename"],
                        "skill": toefl_skill,
                        "inspection_state": row["inspection_state"],
                    })
                    pack["updated_at"] = row["updated_at"]
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": (
                    "learning.external_material.reclassified"
                    if row.get("decision_history")
                    and row["decision_history"][-1].get("before", {}).get("project_id")
                    and row["decision_history"][-1]["before"].get("project_id") != row.get("project_id")
                    else "learning.external_material.classified"
                ),
                "project_id": row["project_id"],
                "unit_id": row["unit_id"],
                "payload": {
                    "material_id": row["id"],
                    "cairn_ref": row["cairn_ref"],
                    "toefl_skill": row["toefl_skill"],
                    "previous_project_id": row.get("decision_history", [{}])[-1].get("before", {}).get("project_id", ""),
                },
            },
        )
        return result

    def reject(self, material_id: str, reason: str = "") -> dict:
        def mutate(state):
            row = find_by_id(state.get("external_materials", []), material_id)
            if not row:
                raise LearningNotFound("External Learning material not found")
            row["classification_state"] = "REJECTED"
            row["decision_history"].append({
                "at": now_iso(),
                "decision": "REJECTED",
                "reason": _text(reason, "reason", max_length=500),
            })
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.external_material.rejected",
                "project_id": row.get("project_id", ""),
                "unit_id": row.get("unit_id", ""),
                "payload": {"material_id": row["id"]},
            },
        )
        return result
