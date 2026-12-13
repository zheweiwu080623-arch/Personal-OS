"""Deterministic id helpers shared by the loop runner and completion flow."""

from __future__ import annotations

import hashlib
import json


def deterministic_task_id(intake_id: str) -> str:
    return "task_" + hashlib.sha256(f"ingest:{intake_id}".encode("utf-8")).hexdigest()[:12]


def deterministic_changeset_id(base_revision: int, diff: dict) -> str:
    digest = hashlib.sha256(
        json.dumps(diff, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    return f"cs_{base_revision}_{digest}"
