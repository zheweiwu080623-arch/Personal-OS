"""Publication records for external PDF representations of Learning handbooks."""
from __future__ import annotations

import copy
import os

from .learning import LearningNotFound, LearningValidationError, _text, find_by_id
from .store import now_iso, uid


class LearningPublishingService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def record(self, payload: dict) -> dict:
        handbook_id = _text(
            payload.get("handbook_id"), "handbook_id", required=True, max_length=120
        )
        handbook = self.workspace.get_handbook(handbook_id)
        expected_version = int(payload.get("handbook_version") or 0)
        if expected_version and expected_version != int(handbook.get("version") or 0):
            raise LearningValidationError("handbook version changed before publication")
        status = str(payload.get("status") or "PUBLISHED").upper()
        if status not in {"PUBLISHED", "FAILED", "MISSING", "STALE"}:
            raise LearningValidationError("invalid publication status")
        path = _text(
            payload.get("path") or "",
            "path",
            required=status == "PUBLISHED",
            max_length=2000,
        )
        folder = _text(
            payload.get("folder") or "",
            "folder",
            max_length=500,
        )
        file_sha256 = _text(
            payload.get("file_sha256") or "",
            "file_sha256",
            required=status == "PUBLISHED",
            max_length=128,
        ).upper()
        size_bytes = max(0, int(payload.get("size_bytes") or 0))

        def mutate(state):
            existing = next(
                (
                    row for row in state.get("handbook_publications", [])
                    if row.get("handbook_id") == handbook_id
                    and row.get("file_sha256") == file_sha256
                    and row.get("status") == status
                ),
                None,
            )
            if existing:
                return copy.deepcopy(existing)
            timestamp = now_iso()
            row = {
                "id": uid("lpub"),
                "schema": "uos.learning.handbook-publication.v1",
                "handbook_id": handbook_id,
                "handbook_family_id": handbook.get("family_id") or handbook_id,
                "handbook_version": int(handbook.get("version") or 0),
                "project_id": handbook.get("project_id", ""),
                "folder": folder,
                "path": path,
                "file_sha256": file_sha256,
                "size_bytes": size_bytes,
                "status": status,
                "published_at": timestamp,
                "checked_at": timestamp,
                "error": _text(
                    payload.get("error") or "",
                    "error",
                    max_length=1000,
                ),
            }
            state["handbook_publications"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.handbook.published_external",
                "project_id": row["project_id"],
                "handbook_id": handbook_id,
                "payload": {
                    "publication_id": row["id"],
                    "version": row["handbook_version"],
                    "sha256": row["file_sha256"],
                    "status": row["status"],
                },
            },
        )
        return result

    def latest(self, handbook_id: str) -> dict | None:
        handbook = self.workspace.get_handbook(handbook_id)
        family_id = (
            handbook.get("family_id")
            or handbook.get("proposal_id")
            or handbook_id
        )
        rows = [
            copy.deepcopy(row)
            for row in self.storage.load().get("handbook_publications", [])
            if (
                row.get("handbook_family_id") == family_id
                or (
                    not row.get("handbook_family_id")
                    and row.get("handbook_id") == handbook_id
                )
            )
            and row.get("status") == "PUBLISHED"
        ]
        rows.sort(
            key=lambda row: (row.get("handbook_version", 0), row.get("published_at", "")),
            reverse=True,
        )
        if not rows:
            return None
        row = rows[0]
        row["external_file_exists"] = bool(
            row.get("path") and os.path.isfile(row.get("path"))
        )
        return row

    def status(self, handbook_id: str) -> dict:
        handbook = self.workspace.get_handbook(handbook_id)
        latest = self.latest(handbook_id)
        family_id = (
            handbook.get("family_id")
            or handbook.get("proposal_id")
            or handbook_id
        )
        family_versions = [
            int(row.get("version") or 0)
            for row in self.storage.load().get("handbooks", [])
            if (
                row.get("family_id")
                or row.get("proposal_id")
                or row.get("id")
            ) == family_id
        ]
        current_version = max(family_versions or [int(handbook.get("version") or 0)])
        if not latest:
            return {
                "handbook_id": handbook_id,
                "status": "NOT_EXPORTED",
                "current_version": current_version,
                "latest": None,
            }
        status = (
            "EXTERNAL_FILE_MISSING"
            if not latest["external_file_exists"]
            else "UPDATE_AVAILABLE"
            if int(latest.get("handbook_version") or 0) < current_version
            else "PUBLISHED"
        )
        return {
            "handbook_id": handbook_id,
            "status": status,
            "current_version": current_version,
            "latest": latest,
        }
