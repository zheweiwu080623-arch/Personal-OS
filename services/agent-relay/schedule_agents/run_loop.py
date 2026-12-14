"""Mini Collaboration Loop runner.

Consumes intake JSONL lines (with an offset cursor for crash-safe, idempotent
replays), applies the Ingest -> Planner -> Validator -> HITL policy pipeline,
and consumes human decisions from the decision inbox. Offline mode uses the
deterministic fallbacks; live mode calls the configured model providers.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import policy as policy_mod
from university_os.schedule_loop import projection as projection_mod
from university_os.schedule_loop import store as store_mod
from university_os.schedule_loop import validator as validator_mod
from university_os.schedule_loop import writeback as writeback_mod

from .completion import (
    complete_task,
    consume_completions,
    intents_from_uos_planning,
    postpone_task,
)
from .ids import deterministic_changeset_id, deterministic_task_id
from .providers import ProviderRouter
from .roles import IngestAgent, PlannerAgent


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def read_cursor(path: pathlib.Path) -> int:
    if not path.exists():
        return 0
    try:
        return int(path.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0


def write_cursor(path: pathlib.Path, offset: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(str(offset), encoding="utf-8")
    tmp.replace(path)


def read_lines(path: pathlib.Path, offset: int) -> tuple[list[tuple[int, dict]], int]:
    if not path.exists():
        return [], offset
    lines = []
    with path.open("r", encoding="utf-8") as handle:
        handle.seek(offset)
        position = offset
        for raw in handle:
            next_position = position + len(raw.encode("utf-8"))
            text = raw.strip()
            position = next_position
            if not text:
                continue
            try:
                lines.append((position, json.loads(text)))
            except json.JSONDecodeError:
                continue
    return lines, position


def ingest_offline(text: str, *, split_multi: bool = False) -> list[dict]:
    """Deterministic offline fallback: one task per intake line.

    With ``split_multi`` the line is split on explicit newlines only (never on
    punctuation), giving one task per line.  Default stays one task per line.
    """
    chunks = [text]
    if split_multi:
        chunks = [chunk.strip() for chunk in str(text).splitlines() if chunk.strip()]
    return [
        {
            "title": (chunk or "untitled intake")[:80].strip() or "untitled intake",
            "deadline": None,
            "estimated_minutes": 30,
            "priority": "MEDIUM",
            "source_index": index,
        }
        for index, chunk in enumerate(chunks)
    ]


def _intake_source_id(intake_id: str) -> str:
    return f"ingest:{intake_id}"


def process_line(store, router, line, *, offline: bool, now=None, tz: str = "+08:00") -> dict:
    now_fn = now or utc_now_iso
    text = str(line.get("text") or "").strip()
    intake_id = line.get("id") or hashlib.sha256(text.encode("utf-8")).hexdigest()
    source_id = _intake_source_id(intake_id)
    existing_tasks = [
        task
        for task in store.list_tasks()
        if (task.get("source_ref") or {}).get("source_id") == source_id
    ]

    specs = []
    fallback_used = True
    if offline:
        specs = ingest_offline(text, split_multi=bool(line.get("split_multi")))
    else:
        ingest = IngestAgent(router.for_role("ingest"), now=now_fn, tz=tz)
        result = ingest.ingest([text])
        specs = result.get("tasks") or []
        fallback_used = not specs
        if not specs:
            specs = ingest_offline(text, split_multi=bool(line.get("split_multi")))
    if not specs:
        return {"task_id": None, "changeset_id": None, "duplicate": False, "reason": "no-tasks"}

    first_task_id = deterministic_task_id(f"{intake_id}:{specs[0].get('source_index', 0)}")
    preexisting_ids = {task["task_id"] for task in existing_tasks}
    new_task_ids = []
    for spec in specs:
        task_id = deterministic_task_id(f"{intake_id}:{spec.get('source_index', 0)}")
        if task_id in preexisting_ids or store.get_task(task_id):
            continue
        store.create_task(
            {
                "task_id": task_id,
                "title": spec.get("title", "").strip() or "untitled intake",
                "source_ref": {
                    "source_id": source_id,
                    "raw_excerpt": text[:300],
                    "captured_at": line.get("ts", ""),
                },
                "deadline": spec.get("deadline"),
                "estimated_minutes": int(spec.get("estimated_minutes") or 30),
                "priority": spec.get("priority", "MEDIUM"),
                "proposed_by": "ingest-agent",
            }
        )
        new_task_ids.append(task_id)

    planner = PlannerAgent(router.for_role("planner"), now=now_fn, tz=tz)
    plan = planner.plan(store.list_tasks(), store.list_blocks()) if not offline else {"diff": {"added": [], "moved": [], "removed": []}}
    if offline or plan.get("fallback_used") or not plan["diff"].get("added"):
        plan = planner.deterministic_fallback(store.list_tasks(), store.list_blocks(), now=now_fn())
    diff = plan["diff"]
    if not (diff.get("added") or diff.get("moved") or diff.get("removed")):
        return {
            "task_id": first_task_id,
            "changeset_id": None,
            "duplicate": not new_task_ids,
            "reason": "empty-diff",
        }

    changeset_id = deterministic_changeset_id(store.revision(), diff)
    record = store.get_changeset(changeset_id)
    if record is not None:
        if record["status"] == "Draft":
            validation = validator_mod.validate_changeset(
                record, store.list_tasks(), store.list_blocks()
            )
            policy_mod.apply_or_hold(store, record, validation, actor="runner")
            return {
                "task_id": first_task_id,
                "changeset_id": changeset_id,
                "duplicate": False,
                "recovered_draft": True,
            }
        return {
            "task_id": first_task_id,
            "changeset_id": changeset_id,
            "duplicate": True,
            "existing_status": record["status"],
        }

    snapshot = store.checkpoint(f"before intake {intake_id}", actor="runner")
    changeset = {
        "changeset_id": changeset_id,
        "base_revision": store.revision(),
        "diff": diff,
        "risk_level": "HIGH",
        "proposed_by": "planner-agent",
        "reasons": plan.get("reasons", []),
        "snapshot_id": snapshot["snapshot_id"],
    }
    validation = validator_mod.validate_changeset(
        changeset, store.list_tasks(), store.list_blocks()
    )
    changeset["risk_level"] = validation["risk_level"]
    store.propose_changeset(changeset, actor="planner-agent")
    policy_mod.apply_or_hold(store, changeset, validation, actor="runner")
    applied = (store.get_changeset(changeset_id) or {}).get("status") == "Applied"
    return {
        "task_id": first_task_id,
        "changeset_id": changeset_id,
        "duplicate": False,
        "created_tasks": new_task_ids,
        "fallback_used": fallback_used,
        "held": not applied,
    }


def consume_decisions(store, inbox: pathlib.Path) -> int:
    if not inbox.exists():
        return 0
    applied = 0
    for file in sorted(inbox.glob("*.json")):
        payload = {}
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
            decision = payload.get("decision")
            if decision == "approve" and payload.get("edited_diff") and payload.get("changeset_id"):
                result = store.apply_edited_changeset(
                    payload["changeset_id"],
                    payload["edited_diff"],
                    decided_by="human",
                    decision_note=payload.get("note", ""),
                )
                if not result.get("ok"):
                    store.append_event(
                        "approval_requested",
                        actor="runner",
                        refs={"changeset_id": payload["changeset_id"]},
                        payload={"edited_approve_invalid": True, "errors": result.get("errors")},
                    )
                    continue
            elif decision == "approve" and payload.get("changeset_id"):
                store.apply_changeset(payload["changeset_id"], decided_by="human", decision_note=payload.get("note", ""))
            elif decision == "reject" and payload.get("changeset_id"):
                record = store.get_changeset(payload["changeset_id"])
                if record:
                    record.update({"status": "Rejected", "decided_by": "human", "decided_at": store._now(), "decision_note": payload.get("note", "")})
                    store.update_changeset(payload["changeset_id"], record)
            elif decision == "rollback" and payload.get("snapshot_id"):
                store.rollback(payload["snapshot_id"], actor="human")
            else:
                continue
            applied += 1
            file.unlink()
        except store_mod.RevisionConflict as exc:
            # A stale approval must not overwrite newer ledger state.  Keep the
            # decision file for re-evaluation and record the conflict explicitly.
            store.append_event(
                "approval_requested",
                actor="runner",
                refs={"changeset_id": payload.get("changeset_id")},
                payload={"stale_approval": True, "detail": str(exc)},
            )
            continue
        except (OSError, KeyError, json.JSONDecodeError):
            continue
    return applied


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="schedule-loop-runner")
    parser.add_argument("--data-dir", default=os.environ.get("SCHEDULE_LOOP_DATA_DIR"))
    parser.add_argument("--intake", default=os.environ.get("SCHEDULE_LOOP_INTAKE_PATH"))
    parser.add_argument("--cursor", default=None)
    parser.add_argument("--decision-inbox", default=os.environ.get("SCHEDULE_LOOP_INBOX_DIR"))
    parser.add_argument("--projection", default=None)
    parser.add_argument(
        "--writeback-dir",
        default=os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR") or "",
        help="UOS data dir the loop projections are written back to (optional)",
    )
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args(argv)
    if not args.data_dir:
        raise SystemExit("--data-dir or SCHEDULE_LOOP_DATA_DIR is required")
    data_dir = pathlib.Path(args.data_dir)
    intake = pathlib.Path(args.intake) if args.intake else data_dir / "intake.jsonl"
    cursor = pathlib.Path(args.cursor) if args.cursor else data_dir / "intake.cursor"
    inbox = pathlib.Path(args.decision_inbox) if args.decision_inbox else data_dir / "decision-inbox"
    projection = pathlib.Path(args.projection) if args.projection else data_dir / "proposal_view.json"
    store = store_mod.ScheduleLoopStore(data_dir)
    router = ProviderRouter.from_config({})
    processed = 0
    while True:
        offset = read_cursor(cursor)
        entries, next_offset = read_lines(intake, offset)
        for position, line in entries:
            result = process_line(store, router, line, offline=args.mode == "offline")
            if not result.get("duplicate") and result.get("task_id"):
                processed += 1
            write_cursor(cursor, position)
        write_cursor(cursor, next_offset)
        consume_decisions(store, inbox)
        consume_completions(store, router, inbox, offline=args.mode == "offline")
        if args.writeback_dir:
            for intent in intents_from_uos_planning(store, args.writeback_dir):
                if intent["action"] == "complete":
                    complete_task(store, router, intent, offline=args.mode == "offline")
                elif intent["action"] == "postpone":
                    postpone_task(store, intent)
        projection_mod.write_view(store, projection)
        if args.writeback_dir:
            writeback_mod.sync(store, args.writeback_dir)
        if not args.watch:
            break
        time.sleep(5)
    final_revision = store.revision()
    store.close()
    print(json.dumps({"ok": True, "processed": processed, "revision": final_revision}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
