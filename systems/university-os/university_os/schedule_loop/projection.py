"""Read-only masked projection of the loop state for the Cairn console."""

from __future__ import annotations

import json
import pathlib

EXCERPT_MAX_CHARS = 80


def mask_task(task: dict) -> dict:
    masked = dict(task)
    source_ref = dict(masked.get("source_ref") or {})
    excerpt = str(source_ref.get("raw_excerpt") or "")
    source_ref["raw_excerpt"] = excerpt[:EXCERPT_MAX_CHARS]
    masked["source_ref"] = source_ref
    return masked


def mask_changeset(changeset: dict) -> dict:
    masked = dict(changeset)
    reasons = []
    for reason in masked.get("reasons") or []:
        item = dict(reason)
        item["evidence_refs"] = list(item.get("evidence_refs") or [])
        reasons.append(item)
    masked["reasons"] = reasons
    return masked


def build_view(store) -> dict:
    changesets = []
    for row in store._conn.execute(
        "SELECT payload FROM changesets ORDER BY json_extract(payload,'$.created_at') DESC"
    ).fetchall():
        record = json.loads(row["payload"])
        if record.get("status") not in ("Applied", "Rejected", "RolledBack"):
            changesets.append(mask_changeset(record))
    events = [
        {
            "event_id": e["event_id"],
            "ts": e["ts"],
            "kind": e["kind"],
            "actor": e["actor"],
            "refs": e["refs"],
        }
        for e in store.list_events(limit=20)
    ]
    return {
        "schema": "personal-os.schedule-loop.view.v1",
        "state": store.get_meta("workflow_state") or "DRAFTING",
        "revision": store.revision(),
        "tasks": [mask_task(t) for t in store.list_tasks()],
        "blocks": store.list_blocks(),
        "research_decisions": store.list_research_records("decision"),
        "research_memos": store.list_research_records("memo"),
        "pending_changesets": changesets,
        "checkpoints": [
            {"snapshot_id": c["snapshot_id"], "taken_at": c["taken_at"], "reason": c["reason"]}
            for c in store.list_checkpoints()
        ],
        "recent_events": events,
    }


def write_view(store, path: str | pathlib.Path) -> pathlib.Path:
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(build_view(store), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
