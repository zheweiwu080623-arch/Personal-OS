#!/usr/bin/env python3
"""Offline adapter from agent_relay.receipt.v1 to a pending UOS request.

This module never imports or writes University OS. It prepares a request that a
user may approve through the existing YELLOW permission workflow.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TASK_ID_RE = re.compile(r"^relay_[0-9a-f]{16}$")
IDEMPOTENCY_RE = re.compile(r"^[0-9a-f]{64}$")


class AdapterError(RuntimeError):
    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_receipt(receipt: dict[str, Any]) -> None:
    if receipt.get("schema") != "agent_relay.receipt.v1":
        raise AdapterError("INVALID_RECEIPT", "unexpected receipt schema")
    task_id = str(receipt.get("task_id") or "")
    if not TASK_ID_RE.fullmatch(task_id):
        raise AdapterError("INVALID_TASK_ID", f"invalid task_id: {task_id!r}")
    key = str(receipt.get("idempotency_key") or "")
    if not IDEMPOTENCY_RE.fullmatch(key):
        raise AdapterError("INVALID_IDEMPOTENCY_KEY", "invalid idempotency key")
    if not receipt.get("quality_status", {}).get("status"):
        raise AdapterError("INVALID_QUALITY_STATUS", "quality status is missing")
    if not receipt.get("test_result", {}).get("artifact_refs"):
        raise AdapterError("INVALID_TEST_EVIDENCE", "test artifact refs are missing")
    if not receipt.get("dsh_verdict", {}).get("artifact_refs"):
        raise AdapterError("INVALID_DSH_EVIDENCE", "DSH artifact refs are missing")


def build_request(
    receipt: dict[str, Any],
    *,
    uos_task_ref: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    validate_receipt(receipt)
    task_id = receipt["task_id"]
    action_ref = f"agent-relay:{task_id}"
    quality = receipt["quality_status"]["status"]
    verdict = receipt["dsh_verdict"]["verdict"]
    tests = receipt["test_result"]
    status = "completed" if quality == "PASS" and tests.get("passed") else "failed"
    request = {
        "schema": "uos.receipt.append.request.v1",
        "status": "PENDING_USER_APPROVAL",
        "created_at": created_at or _utc_now(),
        "idempotency_key": receipt["idempotency_key"],
        "task_id": task_id,
        "action_ref": action_ref,
        "uos_task_ref": uos_task_ref,
        "tool": "uos.receipt.append",
        "approval": {
            "required": True,
            "level": "YELLOW",
            "reason": "Recording an external execution receipt as UOS Evidence",
        },
        "arguments": {
            "executor": "agent-relay",
            "action_ref": action_ref,
            "result": (
                f"quality={quality}; tests_exit={tests.get('exit_code')}; "
                f"dsh={verdict}"
            ),
            "status": status,
            "raw_ref": str(receipt.get("patch_ref") or ""),
        },
        "source_receipt": {
            "receipt_id": receipt.get("receipt_id"),
            "base_commit": receipt.get("base_commit"),
            "patch_ref": receipt.get("patch_ref"),
            "timestamp": receipt.get("timestamp"),
        },
    }
    semantic_request = {
        key: value
        for key, value in request.items()
        if key not in {"created_at", "request_hash"}
    }
    canonical = json.dumps(
        semantic_request,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    request["request_hash"] = hashlib.sha256(canonical).hexdigest()
    return request


def _read_existing(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        raise AdapterError(
            "IDEMPOTENCY_CONFLICT",
            f"Existing idempotency record is unreadable: {error}",
        ) from error
    if not isinstance(value, dict):
        raise AdapterError(
            "IDEMPOTENCY_CONFLICT",
            "Existing idempotency record is not a JSON object",
        )
    return value


def write_pending_request(
    receipt_path: Path,
    *,
    output_dir: Path,
    uos_task_ref: str | None = None,
) -> dict[str, Any]:
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        raise AdapterError("INVALID_RECEIPT", str(error)) from error
    request = build_request(receipt, uos_task_ref=uos_task_ref)
    destination = output_dir / request["task_id"] / f"{request['idempotency_key']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(
        f".{destination.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    )
    try:
        with temp.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(request, indent=2, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp, destination)
        except FileExistsError:
            existing = _read_existing(destination)
            if existing.get("request_hash") != request["request_hash"]:
                raise AdapterError(
                    "IDEMPOTENCY_CONFLICT",
                    "The existing request differs for the same idempotency key",
                )
            return {
                "status": "DUPLICATE",
                "request_path": str(destination),
                "request": existing,
            }
        return {
            "status": "CREATED",
            "request_path": str(destination),
            "request": request,
        }
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--uos-task-ref", default="")
    args = parser.parse_args()
    try:
        result = write_pending_request(
            Path(args.receipt),
            output_dir=Path(args.output_dir),
            uos_task_ref=args.uos_task_ref or None,
        )
    except AdapterError as error:
        print(
            json.dumps(
                {"status": "error", "category": error.category, "error": str(error)},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
