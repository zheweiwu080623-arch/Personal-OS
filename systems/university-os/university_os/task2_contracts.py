"""Shared Task 2 contract helpers and owner-boundary errors."""

from __future__ import annotations

import hashlib
import json
from typing import Any


OWNER_COMMAND_SCHEMA = "personal-os.owner-command.v1"
STATE_CHANGE_SET_SCHEMA = "personal-os.state-change-set.v1"
ACTION_RECEIPT_SCHEMA = "personal-os.action-receipt.v1"
VERIFICATION_SCHEMA = "personal-os.verification-result.v1"
RECOVERY_SCHEMA = "personal-os.recovery-record.v1"


class Task2Error(RuntimeError):
    code = "TASK2_ERROR"

    def __init__(self, message: str, *, code: str | None = None, detail: Any = None):
        super().__init__(message)
        if code:
            self.code = str(code)
        self.detail = detail


class RevisionConflict(Task2Error):
    code = "REVISION_CONFLICT"


class IdempotencyConflict(Task2Error):
    code = "IDEMPOTENCY_CONFLICT"


class NeedsContext(Task2Error):
    code = "NEEDS_CONTEXT"


class OwnerUnavailable(Task2Error):
    code = "OWNER_UNAVAILABLE"


class ApprovalRequired(Task2Error):
    code = "APPROVAL_REQUIRED"


def canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): canonical(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [canonical(item) for item in value]
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest().upper()


def deterministic_id(prefix: str, value: Any, length: int = 24) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()[:length]
    return f"{prefix}_{digest}"


def owner_command_fingerprint(command: dict) -> str:
    semantic = {
        "owner": command.get("owner"),
        "action": command.get("action"),
        "target_ref": command.get("target_ref"),
        "expected_revision": command.get("expected_revision"),
        "payload": command.get("payload"),
    }
    return sha256_json(semantic)


def require_owner_command(command: dict, owner: str) -> tuple[str, str, int]:
    if not isinstance(command, dict) or command.get("schema") != OWNER_COMMAND_SCHEMA:
        raise Task2Error(
            f"{OWNER_COMMAND_SCHEMA} is required",
            code="INVALID_OWNER_COMMAND",
        )
    if command.get("owner") != owner:
        raise Task2Error(
            f"command owner must be {owner}",
            code="OWNER_MISMATCH",
        )
    for field in (
        "command_id",
        "correlation_id",
        "state_change_set_id",
        "operation_id",
        "submitted_at",
    ):
        if not str(command.get(field) or "").strip():
            raise Task2Error(
                f"{field} is required",
                code="INVALID_OWNER_COMMAND",
            )
    key = str(command.get("idempotency_key") or "").strip()
    action = str(command.get("action") or "").strip()
    expected = command.get("expected_revision")
    if len(key) < 3 or len(key) > 240:
        raise Task2Error("idempotency_key is invalid", code="INVALID_IDEMPOTENCY_KEY")
    if not action:
        raise Task2Error("action is required", code="INVALID_ACTION")
    if not isinstance(expected, int) or isinstance(expected, bool) or expected < 0:
        raise Task2Error(
            "expected_revision must be a non-negative integer",
            code="INVALID_REVISION",
        )
    target = command.get("target_ref")
    if not isinstance(target, dict) or not target.get("kind"):
        raise Task2Error("target_ref.kind is required", code="INVALID_TARGET")
    if not isinstance(command.get("payload"), dict):
        raise Task2Error("payload must be an object", code="INVALID_OWNER_COMMAND")
    return key, action, expected
