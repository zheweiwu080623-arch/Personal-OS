"""Human-in-the-loop console for the Mini Collaboration Loop.

Commands: view | list | show | approve | reject | edit-approve | rollback | checkpoint.
All decision actions are recorded in the event ledger.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

from . import policy, projection, store as store_mod, validator as validator_mod, writeback


def _store(args) -> store_mod.ScheduleLoopStore:
    data_dir = args.data_dir or os.environ.get("SCHEDULE_LOOP_DATA_DIR")
    if not data_dir:
        raise SystemExit("--data-dir or SCHEDULE_LOOP_DATA_DIR is required")
    return store_mod.ScheduleLoopStore(pathlib.Path(data_dir))


def _sync_if_configured(store, args) -> None:
    """After any ledger mutation, rebuild the UOS projections when a writeback
    target is configured.  Rebuilding is idempotent and derived-only."""
    if args.writeback_dir or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR"):
        writeback.sync(store, args.writeback_dir)


def cmd_view(args) -> int:
    store = _store(args)
    print(json.dumps(projection.build_view(store), ensure_ascii=False, indent=2))
    store.close()
    return 0


def cmd_list(args) -> int:
    store = _store(args)
    for row in store._conn.execute(
        "SELECT payload FROM changesets "
        "WHERE json_extract(payload,'$.status') NOT IN ('Applied','Rejected','RolledBack') "
        "ORDER BY json_extract(payload,'$.created_at') DESC"
    ).fetchall():
        record = json.loads(row["payload"])
        print(
            f"{record['changeset_id']} risk={record['risk_level']} "
            f"status={record['status']} by={record['proposed_by']} "
            f"added={len(record['diff'].get('added', []))} "
            f"moved={len(record['diff'].get('moved', []))} "
            f"removed={len(record['diff'].get('removed', []))}"
        )
    store.close()
    return 0


def cmd_show(args) -> int:
    store = _store(args)
    record = store.get_changeset(args.changeset_id)
    if not record:
        store.close()
        raise SystemExit(f"unknown changeset: {args.changeset_id}")
    print(json.dumps(projection.mask_changeset(record), ensure_ascii=False, indent=2))
    store.close()
    return 0


def cmd_approve(args) -> int:
    store = _store(args)
    record = store.get_changeset(args.changeset_id)
    if not record:
        store.close()
        raise SystemExit(f"unknown changeset: {args.changeset_id}")
    try:
        store.apply_changeset(
            args.changeset_id,
            decided_by="human-cli",
            decision_note=args.note or "approved via review_cli",
        )
    except store_mod.RevisionConflict as exc:
        store.append_event(
            "approval_requested",
            actor="human-cli",
            refs={"changeset_id": args.changeset_id},
            payload={"stale_approval": True, "detail": str(exc)},
        )
        print(json.dumps({"ok": False, "error": "stale approval", "detail": str(exc)}))
        store.close()
        return 1
    store.append_event(
        "approved", "human-cli", refs={"changeset_id": args.changeset_id}
    )
    _sync_if_configured(store, args)
    print(json.dumps({"ok": True, "changeset_id": args.changeset_id}))
    store.close()
    return 0


def cmd_reject(args) -> int:
    store = _store(args)
    record = store.get_changeset(args.changeset_id)
    if not record:
        store.close()
        raise SystemExit(f"unknown changeset: {args.changeset_id}")
    record.update(
        {
            "status": "Rejected",
            "decided_at": store._now(),
            "decided_by": "human-cli",
            "decision_note": args.note or "rejected via review_cli",
        }
    )
    store.update_changeset(args.changeset_id, record)
    store.append_event(
        "rejected", "human-cli", refs={"changeset_id": args.changeset_id}
    )
    _sync_if_configured(store, args)
    print(json.dumps({"ok": True, "changeset_id": args.changeset_id}))
    store.close()
    return 0


def cmd_edit_approve(args) -> int:
    store = _store(args)
    record = store.get_changeset(args.changeset_id)
    if not record:
        store.close()
        raise SystemExit(f"unknown changeset: {args.changeset_id}")
    edited = json.loads(pathlib.Path(args.replace).read_text(encoding="utf-8"))
    record["diff"] = edited.get("diff", record["diff"])
    validation = validator_mod.validate_changeset(
        record, store.list_tasks(), store.list_blocks()
    )
    if not validation["ok"]:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "edited diff fails deterministic validation",
                    "errors": validation["errors"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        store.close()
        return 1
    record["risk_level"] = validation["risk_level"]
    store.update_changeset(args.changeset_id, record)
    store.apply_changeset(
        args.changeset_id,
        decided_by="human-cli",
        decision_note=args.note or "edited and approved via review_cli",
    )
    store.append_event(
        "edited_approved", "human-cli", refs={"changeset_id": args.changeset_id}
    )
    _sync_if_configured(store, args)
    print(json.dumps({"ok": True, "changeset_id": args.changeset_id}))
    store.close()
    return 0


def cmd_rollback(args) -> int:
    store = _store(args)
    result = store.rollback(args.snapshot_id, actor="human-cli")
    _sync_if_configured(store, args)
    print(json.dumps({"ok": True, **result}))
    store.close()
    return 0


def cmd_checkpoint(args) -> int:
    store = _store(args)
    snapshot = store.checkpoint(args.reason or "manual checkpoint", actor="human-cli")
    _sync_if_configured(store, args)
    print(json.dumps({"ok": True, "snapshot_id": snapshot["snapshot_id"]}))
    store.close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="schedule-loop")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument(
        "--writeback-dir",
        default=os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR") or "",
        help="UOS data dir the loop projections are written back to (optional)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("view")
    sub.add_parser("list")
    show = sub.add_parser("show")
    show.add_argument("changeset_id")
    approve = sub.add_parser("approve")
    approve.add_argument("changeset_id")
    approve.add_argument("--note", default="")
    reject = sub.add_parser("reject")
    reject.add_argument("changeset_id")
    reject.add_argument("--note", default="")
    edit = sub.add_parser("edit-approve")
    edit.add_argument("changeset_id")
    edit.add_argument("--replace", required=True)
    edit.add_argument("--note", default="")
    rb = sub.add_parser("rollback")
    rb.add_argument("snapshot_id")
    cp = sub.add_parser("checkpoint")
    cp.add_argument("--reason", default="")
    args = parser.parse_args(argv)
    handlers = {
        "view": cmd_view,
        "list": cmd_list,
        "show": cmd_show,
        "approve": cmd_approve,
        "reject": cmd_reject,
        "edit-approve": cmd_edit_approve,
        "rollback": cmd_rollback,
        "checkpoint": cmd_checkpoint,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
