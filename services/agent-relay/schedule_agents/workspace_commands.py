"""Relay consumer for human workspace decisions that target an owned record."""

from __future__ import annotations

import datetime as dt
import json
import pathlib

COMMAND_SCHEMA = "personal-os.workspace-command.v1"
RECEIPT_ACCEPT_SCHEMA = "personal-os.workspace-receipt-accept.v1"
WORKSPACE_COMMAND_SCHEMAS = {COMMAND_SCHEMA, RECEIPT_ACCEPT_SCHEMA}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _reject(file: pathlib.Path) -> None:
    try:
        file.replace(file.with_suffix(".rejected.json"))
    except OSError:
        pass


def _accept_receipt(payload: dict, store, roots: list[pathlib.Path]) -> tuple[bool, str]:
    task_id = str(payload.get("task_id") or "")
    receipt_id = str(payload.get("receipt_id") or "")
    if not task_id or not receipt_id or not store.get_task(task_id):
        return False, "task or receipt reference is invalid"
    for root in roots:
        for folder in (root / "learning_loop" / "receipts", root / "research_loop" / "receipts"):
            file = folder / f"{receipt_id}.json"
            if not file.is_file():
                continue
            try:
                receipt = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False, "receipt is not readable"
            if str(receipt.get("task_id") or "") != task_id:
                return False, "receipt belongs to another Task"
            if str(receipt.get("accepted_status") or "") == "Accepted":
                return True, "already accepted"
            if receipt.get("stale") is True:
                return False, "stale receipt cannot be accepted"
            if str(receipt.get("execution_status") or "").lower() != "succeeded":
                return False, "failed or blocked receipt cannot be accepted"
            if str(receipt.get("verification_status") or "").lower() != "verified":
                return False, "unverified receipt cannot be accepted"
            receipt["accepted_status"] = "Accepted"
            receipt["acceptance_status"] = "accepted"
            receipt["accepted_at"] = _now_iso()
            receipt["accepted_by"] = "user"
            tmp = file.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            tmp.replace(file)
            return True, "accepted"
    return False, "receipt not found in owner storage"


def consume_workspace_commands(store, inbox: pathlib.Path, *, receipt_roots=None) -> int:
    """Apply supported workspace commands and retain rejected envelopes."""
    if not inbox.is_dir():
        return 0
    roots = [pathlib.Path(root) for root in (receipt_roots or []) if root]
    processed = 0
    for file in sorted(inbox.glob("*.json")):
        if file.name.endswith(".rejected.json"):
            continue
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        schema = payload.get("schema")
        if schema not in WORKSPACE_COMMAND_SCHEMAS:
            continue
        if schema == COMMAND_SCHEMA:
            try:
                result = store.apply_task_command(
                    str(payload.get("task_id") or ""),
                    str(payload.get("command") or ""),
                    expected_revision=int(payload.get("expected_revision")),
                    command_id=str(payload.get("command_id") or ""),
                    actor="user",
                    note=str(payload.get("note") or ""),
                )
                accepted = bool(result.get("ok"))
            except (KeyError, TypeError, ValueError, RuntimeError):
                accepted = False
        else:
            accepted, _reason = _accept_receipt(payload, store, roots)
        if accepted:
            processed += 1
            try:
                file.unlink()
            except OSError:
                pass
        else:
            _reject(file)
    return processed
