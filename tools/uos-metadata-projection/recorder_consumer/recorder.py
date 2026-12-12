#!/usr/bin/env python3
"""Minimal, synthetic-only Personal OS Dataset Recorder.

This is a batch prototype.  It intentionally does not connect to Cairn,
University OS, Pigeon, Agent Relay, or any other production store.  Source
records are synthetic JSONL fixtures, and the adapter boundary prevents raw
payloads from entering the capture file.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


RECORDER_VERSION = "0.1.1+owner-projection.1"
ENVELOPE_SCHEMA_VERSION = "dataset-event.v1"
MANIFEST_SCHEMA_VERSION = "dataset-manifest.v1"
CURSOR_SCHEMA_VERSION = "dataset-cursor.v1"
PRIVACY_PROFILE = "METADATA_ONLY"
REDACTION_PROFILE = "METADATA_ALLOWLIST_V1"
OWNER_PROJECTION_SCHEMA = "uos.owner_projection_event.v1"
OWNER_PROJECTION_VERSION = "1.0.0"
EXPECTED_PROJECTION_SCHEMA_SHA256 = (
    "3a0175ea7fc276dc87117aa957979f1c88cc453548d722c680608e7e25eea4a9"
)
EXPECTED_PROJECTION_ALLOWLIST_SHA256 = (
    "d1ee1f8161bed143e189c82060ce1b77ca66a8689ce81707e6b80a5e9acecc03"
)
OWNER_PROJECTED_FIELDS = {
    "schema",
    "kind",
    "run_id",
    "source_id",
    "source_ids",
    "trigger_type",
    "started_at",
    "finished_at",
    "status",
    "ok",
    "items_seen",
    "items_changed",
    "items_deduplicated",
    "candidates_created",
    "actions_proposed",
    "actions_executed",
    "actions_requiring_approval",
    "last_success_at",
    "next_run_at",
}
DEFAULT_CONFIG = Path("fixtures/config.json")
SYNTHETIC_ONLY_MARKER = ".synthetic-only"
SUPPORTED_ADAPTERS = {
    "owner_projected_uos_offset",
}
SUPPORTED_OWNERS = {"university-os", "agent-relay", "cairn"}
SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,255}$")
TIME_TEXT_RE = re.compile(r"^[0-9TZ:+\-. ]{1,64}$")
CANARY_RE = re.compile(r"CANARY_|MUST_NOT_BE_CAPTURED", re.IGNORECASE)
EMPTY_BOUNDARY_HASH = (
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
)
MAX_RECORD_BYTES = 1024 * 1024


class RecorderError(RuntimeError):
    """Base class for expected recorder failures."""


class SourceFailure(RecorderError):
    """A source stream could not be fully consumed."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        offset: int | None = None,
        line_number: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.offset = offset
        self.line_number = line_number

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "offset": self.offset,
            "line_number": self.line_number,
        }


class CaptureCorruption(RecorderError):
    """The recorder's own capture file is structurally invalid."""


@contextlib.contextmanager
def _writer_lock(path: Path):
    """Hold an OS-backed exclusive lock for the duration of one batch."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
            os.fsync(handle.fileno())
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RecorderError(
                    f"another recorder writer holds {path}"
                ) from exc
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RecorderError(
                    f"another recorder writer holds {path}"
                ) from exc
        yield
    finally:
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        handle.close()


def utc_now(clock: str | None = None) -> datetime:
    if clock is None:
        return datetime.now(timezone.utc)
    value = clock.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid --clock value: {clock!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError("--clock must include an explicit timezone")
    return parsed.astimezone(timezone.utc)


def iso_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json(value))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        _fsync_directory(path.parent)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _fsync_directory(path: Path) -> None:
    """Best-effort directory fsync on platforms that support it."""
    if os.name == "nt":
        return
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def append_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = b"".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"
        for record in records
    )
    if not payload:
        return
    with path.open("ab") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_directory(path.parent)


def read_capture(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise CaptureCorruption(
            f"capture file has an incomplete trailing record: {path}"
        )
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CaptureCorruption(
                f"capture file line {line_number} is invalid: {exc}"
            ) from exc
        if not isinstance(value, dict):
            raise CaptureCorruption(
                f"capture file line {line_number} is not a JSON object"
            )
        records.append(value)
    return records


def recover_incomplete_capture_tail(
    capture_path: Path, recovery_log_path: Path, recovered_at: str
) -> dict[str, Any] | None:
    """Drop only an unterminated tail left by a crash during append."""
    if not capture_path.exists():
        return None
    raw = capture_path.read_bytes()
    if not raw or raw.endswith(b"\n"):
        return None
    cutoff = raw.rfind(b"\n") + 1
    discarded = len(raw) - cutoff
    with capture_path.open("r+b") as handle:
        handle.truncate(cutoff)
        handle.flush()
        os.fsync(handle.fileno())
    event = {
        "schema_version": "dataset-capture-recovery.v1",
        "recovered_at": recovered_at,
        "discarded_incomplete_bytes": discarded,
        "retained_complete_bytes": cutoff,
    }
    event["recovery_id"] = "rec_" + sha256_json(event)[:24]
    append_jsonl(recovery_log_path, [event])
    return event


def _first_string(source: dict[str, Any], names: Iterable[str]) -> str:
    for name in names:
        value = source.get(name)
        if isinstance(value, str):
            token = _safe_token(value)
            if token:
                return token
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
    return ""


def _safe_token(value: Any, limit: int = 256) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    token = value.strip()
    if (
        not token
        or len(token) > limit
        or not SAFE_TOKEN_RE.fullmatch(token)
        or CANARY_RE.search(token)
    ):
        return None
    return token


def _safe_refs(source: dict[str, Any], *, prefix: str) -> list[str]:
    refs: list[str] = []
    raw_refs = source.get("source_refs")
    if isinstance(raw_refs, list):
        for value in raw_refs[:12]:
            token = _safe_token(value, limit=256)
            if token:
                refs.append(token)
    for key in ("task_id", "revision_id", "bundle_id", "evidence_id", "run_id", "job_id"):
        value = source.get(key)
        text = _safe_token(value, limit=240)
        if text:
            refs.append(f"{key}:{text}")
    if prefix:
        refs.insert(0, prefix)
    seen: set[str] = set()
    unique: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            unique.append(ref)
    return unique[:20]


def normalize_timestamp(value: Any) -> tuple[str | None, str | None, str | None, str | None]:
    """Return (UTC ISO, raw, source offset, unknown code).

    Missing and malformed values stay unknown.  A timestamp without an explicit
    timezone is not silently interpreted as UTC.
    """
    if value is None:
        return None, None, None, "MISSING_TIMESTAMP"
    raw: str
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        raw = str(value)
        seconds = float(value)
        if abs(seconds) >= 100_000_000_000:
            seconds /= 1000.0
        try:
            parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None, raw, None, "MALFORMED_TIMESTAMP"
        return iso_utc(parsed), raw, None, "SOURCE_TIMEZONE_UNKNOWN"
    if not isinstance(value, str):
        return None, None, None, "MALFORMED_TIMESTAMP"
    raw = value
    text = value.strip()
    if not text:
        return None, raw, None, "MISSING_TIMESTAMP"
    if not TIME_TEXT_RE.fullmatch(text):
        return None, None, None, "MALFORMED_TIMESTAMP"
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        parsed_numeric = normalize_timestamp(int(text))
        return parsed_numeric[0], raw, parsed_numeric[2], parsed_numeric[3]
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, raw, None, "MALFORMED_TIMESTAMP"
    offset = parsed.utcoffset()
    if parsed.tzinfo is None or offset is None:
        return None, raw, None, "TIMEZONE_MISSING"
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    offset_text = f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}"
    return iso_utc(parsed), raw, offset_text, None


def _time_window(source: dict[str, Any], names: Iterable[str]) -> tuple[Any, Any]:
    for name in names:
        if name in source and source[name] not in (None, ""):
            return source[name], normalize_timestamp(source[name])
    return None, normalize_timestamp(None)


def _string_or_none(value: Any, limit: int = 256) -> str | None:
    return _safe_token(value, limit=limit)


def _runtime_metadata(source: dict[str, Any]) -> dict[str, str | None]:
    runtime = source.get("agent_runtime")
    runtime = runtime if isinstance(runtime, dict) else {}
    return {
        "model_id": _string_or_none(
            source.get("model_id")
            or source.get("model")
            or runtime.get("model_id")
            or runtime.get("model")
        ),
        "prompt_hash": _string_or_none(
            source.get("prompt_hash") or runtime.get("prompt_hash")
        ),
        "workflow_name": _string_or_none(
            source.get("workflow_name") or runtime.get("workflow_name")
        ),
        "workflow_version": _string_or_none(
            source.get("workflow_version") or runtime.get("workflow_version")
        ),
    }


def _validate_schema_subset(
    value: Any,
    schema: dict[str, Any],
    *,
    path: str = "$",
) -> None:
    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = (
            expected_type if isinstance(expected_type, list) else [expected_type]
        )
        checks = {
            "object": lambda item: isinstance(item, dict),
            "array": lambda item: isinstance(item, list),
            "string": lambda item: isinstance(item, str),
            "integer": lambda item: isinstance(item, int)
            and not isinstance(item, bool),
            "number": lambda item: isinstance(item, (int, float))
            and not isinstance(item, bool),
            "boolean": lambda item: isinstance(item, bool),
            "null": lambda item: item is None,
        }
        if not any(checks[name](value) for name in allowed_types):
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_INVALID",
                f"projected payload {path} has the wrong type",
            )
    if "enum" in schema and value not in schema["enum"]:
        raise SourceFailure(
            "OWNER_PROJECTION_SCHEMA_INVALID",
            f"projected payload {path} is outside its controlled enum",
        )
    if isinstance(value, dict):
        required = schema.get("required") or []
        if any(name not in value for name in required):
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_INVALID",
                f"projected payload {path} is missing required properties",
            )
        properties = schema.get("properties") or {}
        additional = schema.get("additionalProperties", True)
        for name, item in value.items():
            if name in properties:
                _validate_schema_subset(
                    item, properties[name], path=f"{path}.{name}"
                )
            elif additional is False:
                raise SourceFailure(
                    "OWNER_PROJECTION_SCHEMA_INVALID",
                    f"projected payload {path} contains an unapproved property",
                )
    if isinstance(value, list):
        if "minItems" in schema and len(value) < int(schema["minItems"]):
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_INVALID",
                f"projected payload {path} has too few items",
            )
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate_schema_subset(
                    item, item_schema, path=f"{path}[{index}]"
                )
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_INVALID",
                f"projected payload {path} is below its minimum",
            )
    if isinstance(value, str):
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_INVALID",
                f"projected payload {path} is too long",
            )


def _load_consumer_projection_contract() -> tuple[dict[str, Any], dict[str, Any]]:
    contract_dir = Path(__file__).with_name("contract")
    schema_path = contract_dir / "projection_schema.json"
    allowlist_path = contract_dir / "allowlist.json"
    if sha256_file(schema_path) != EXPECTED_PROJECTION_SCHEMA_SHA256:
        raise SourceFailure(
            "OWNER_PROJECTION_SCHEMA_HASH_MISMATCH",
            "consumer projection schema does not match the frozen hash",
        )
    if sha256_file(allowlist_path) != EXPECTED_PROJECTION_ALLOWLIST_SHA256:
        raise SourceFailure(
            "OWNER_PROJECTION_ALLOWLIST_HASH_MISMATCH",
            "consumer projection allowlist does not match the frozen hash",
        )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    allowlist = json.loads(allowlist_path.read_text(encoding="utf-8"))
    if schema.get("$id") != OWNER_PROJECTION_SCHEMA:
        raise SourceFailure(
            "OWNER_PROJECTION_SCHEMA_INVALID",
            "consumer projection schema ID is not frozen",
        )
    if allowlist.get("projection_version") != OWNER_PROJECTION_VERSION:
        raise SourceFailure(
            "OWNER_PROJECTION_VERSION_INVALID",
            "consumer projection version is not frozen",
        )
    return schema, allowlist


def _validate_projected_metadata_values(
    metadata: dict[str, Any],
    allowlist: dict[str, Any],
    *,
    byte_offset: int,
    line_number: int,
) -> None:
    for field_name, field_spec in allowlist["allowed_fields"].items():
        value = metadata.get(field_name)
        if value is None:
            continue
        field_type = field_spec.get("type")
        if field_type == "token":
            token = "*" if value == "*" else _safe_token(value, limit=256)
            if not token or value != token:
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is not a canonical safe token",
                    offset=byte_offset,
                    line_number=line_number,
                )
            allowed = field_spec.get("enum")
            if allowed is not None and token not in allowed:
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is outside its controlled enum",
                    offset=byte_offset,
                    line_number=line_number,
                )
            allowed_ids = field_spec.get("items_enum")
            if allowed_ids is not None and token not in allowed_ids:
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is outside the approved source IDs",
                    offset=byte_offset,
                    line_number=line_number,
                )
        elif field_type == "token_list":
            if not isinstance(value, list) or len(value) > 128:
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is not a bounded token list",
                    offset=byte_offset,
                    line_number=line_number,
                )
            tokens: list[str] = []
            for item in value:
                token = "*" if item == "*" else _safe_token(item, limit=256)
                if not token:
                    raise SourceFailure(
                        "OWNER_PROJECTION_VALUE_INVALID",
                        f"projected field {field_name} contains an unsafe token",
                        offset=byte_offset,
                        line_number=line_number,
                    )
                allowed_ids = field_spec.get("items_enum")
                if allowed_ids is not None and token not in allowed_ids:
                    raise SourceFailure(
                        "OWNER_PROJECTION_VALUE_INVALID",
                        f"projected field {field_name} contains an unapproved source ID",
                        offset=byte_offset,
                        line_number=line_number,
                    )
                tokens.append(token)
            if value != tokens or len(tokens) != len(set(tokens)):
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is not a canonical unique list",
                    offset=byte_offset,
                    line_number=line_number,
                )
        elif field_type == "boolean":
            if not isinstance(value, bool):
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is not boolean",
                    offset=byte_offset,
                    line_number=line_number,
                )
        elif field_type == "integer":
            minimum = int(field_spec.get("minimum", 0))
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < minimum
            ):
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} is not a bounded integer",
                    offset=byte_offset,
                    line_number=line_number,
                )
        elif field_type == "time":
            if not isinstance(value, dict) or set(value) != {
                "utc",
                "raw",
                "source_offset",
            }:
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} has an invalid time object",
                    offset=byte_offset,
                    line_number=line_number,
                )
            normalized_utc, _, source_offset, timestamp_unknown = (
                normalize_timestamp(value.get("raw"))
            )
            if (
                normalized_utc is None
                or timestamp_unknown
                or normalized_utc != value.get("utc")
                or source_offset != value.get("source_offset")
            ):
                raise SourceFailure(
                    "OWNER_PROJECTION_VALUE_INVALID",
                    f"projected field {field_name} contains an invalid timestamp",
                    offset=byte_offset,
                    line_number=line_number,
                )
        else:
            raise SourceFailure(
                "OWNER_PROJECTION_ALLOWLIST_HASH_MISMATCH",
                f"projected field {field_name} has an unsupported frozen type",
                offset=byte_offset,
                line_number=line_number,
            )


def _projection_revision_identity(
    source_revision: str | None, metadata_digest: str
) -> dict[str, str]:
    if source_revision is None:
        return {"kind": "DERIVED", "value": metadata_digest}
    return {"kind": "SOURCE", "value": source_revision}


def _normalize_owner_projected_event(
    *,
    source: dict[str, Any],
    adapter_version: str,
    line_number: int,
    byte_offset: int,
    captured_at: str,
) -> dict[str, Any]:
    """Map a pre-projected owner event into the existing capture envelope."""
    schema, allowlist = _load_consumer_projection_contract()
    _validate_schema_subset(source, schema)
    if source.get("schema") != OWNER_PROJECTION_SCHEMA:
        raise SourceFailure(
            "OWNER_PROJECTION_SCHEMA_INVALID",
            "projected stream event has an unsupported schema",
            offset=byte_offset,
            line_number=line_number,
        )
    if source.get("owner") != "university-os":
        raise SourceFailure(
            "OWNER_PROJECTION_OWNER_INVALID",
            "projected stream owner is not university-os",
            offset=byte_offset,
            line_number=line_number,
        )
    if source.get("source_stream") != "observation_runs.jsonl":
        raise SourceFailure(
            "OWNER_PROJECTION_STREAM_INVALID",
            "projected stream is not observation_runs.jsonl",
            offset=byte_offset,
            line_number=line_number,
        )
    raw_source_record_id = source.get("source_record_id")
    raw_projection_event_id = source.get("projection_event_id")
    raw_metadata_digest = source.get("metadata_digest")
    source_record_id = _safe_token(raw_source_record_id, limit=256)
    projection_event_id = _safe_token(
        raw_projection_event_id, limit=256
    )
    projection_version = _safe_token(
        source.get("projection_version"), limit=64
    )
    metadata_digest = _safe_token(raw_metadata_digest, limit=128)
    if not source_record_id or not projection_event_id:
        raise SourceFailure(
            "OWNER_PROJECTION_ID_MISSING",
            "projected stream event is missing a stable source or projection ID",
            offset=byte_offset,
            line_number=line_number,
        )
    if (
        source_record_id != raw_source_record_id
        or projection_event_id != raw_projection_event_id
        or metadata_digest != raw_metadata_digest
    ):
        raise SourceFailure(
            "OWNER_PROJECTION_VALUE_INVALID",
            "top-level projection tokens must be canonical",
            offset=byte_offset,
            line_number=line_number,
        )
    if not projection_version or not metadata_digest:
        raise SourceFailure(
            "OWNER_PROJECTION_PROVENANCE_MISSING",
            "projected stream event is missing projection provenance",
            offset=byte_offset,
            line_number=line_number,
        )
    if projection_version != OWNER_PROJECTION_VERSION:
        raise SourceFailure(
            "OWNER_PROJECTION_VERSION_INVALID",
            "projected stream event uses an unapproved projection version",
            offset=byte_offset,
            line_number=line_number,
        )
    metadata = source.get("metadata")
    if not isinstance(metadata, dict) or set(metadata) != OWNER_PROJECTED_FIELDS:
        raise SourceFailure(
            "OWNER_PROJECTION_METADATA_INVALID",
            "projected metadata fields do not match the frozen allowlist",
            offset=byte_offset,
            line_number=line_number,
        )
    if set(allowlist["allowed_fields"]) != set(metadata):
        raise SourceFailure(
            "OWNER_PROJECTION_METADATA_INVALID",
            "projected metadata differs from the frozen consumer allowlist",
            offset=byte_offset,
            line_number=line_number,
        )
    _validate_projected_metadata_values(
        metadata,
        allowlist,
        byte_offset=byte_offset,
        line_number=line_number,
    )
    canonical_metadata_text = canonical_json(metadata).decode("utf-8")
    if CANARY_RE.search(canonical_metadata_text):
        raise SourceFailure(
            "OWNER_PROJECTION_CANARY_IN_METADATA",
            "projected metadata contains a prohibited canary marker",
            offset=byte_offset,
            line_number=line_number,
        )
    recomputed_metadata_digest = sha256_json(metadata)
    if recomputed_metadata_digest != metadata_digest:
        raise SourceFailure(
            "OWNER_PROJECTION_DIGEST_MISMATCH",
            "projected metadata digest does not match its content",
            offset=byte_offset,
            line_number=line_number,
        )
    run_id = _safe_token(metadata.get("run_id"), limit=256)
    if not run_id:
        raise SourceFailure(
            "OWNER_PROJECTION_RUN_ID_MISSING",
            "projected metadata has no stable run_id",
            offset=byte_offset,
            line_number=line_number,
        )
    raw_source_revision = source.get("source_revision")
    if raw_source_revision is not None:
        if (
            not isinstance(raw_source_revision, str)
            or _safe_token(raw_source_revision, limit=256)
            != raw_source_revision
        ):
            raise SourceFailure(
                "OWNER_PROJECTION_VALUE_INVALID",
                "source_revision must be null or a canonical safe token",
                offset=byte_offset,
                line_number=line_number,
            )
    expected_event_identity = {
        "owner": source.get("owner"),
        "source_stream": source.get("source_stream"),
        "source_record_id": source_record_id,
        "source_revision": _projection_revision_identity(
            raw_source_revision, metadata_digest
        ),
        "metadata_digest": metadata_digest,
    }
    expected_projection_event_id = (
        "projev_" + sha256_json(expected_event_identity)[:40]
    )
    if projection_event_id != expected_projection_event_id:
        raise SourceFailure(
            "OWNER_PROJECTION_EVENT_ID_MISMATCH",
            "projection event ID does not match projected provenance",
            offset=byte_offset,
            line_number=line_number,
        )
    projected_at, projected_at_raw, projected_at_offset, projected_at_unknown = (
        normalize_timestamp(source.get("projected_at"))
    )
    if projected_at is None or projected_at_unknown:
        raise SourceFailure(
            "OWNER_PROJECTION_TIME_INVALID",
            "projected_at must be a timezone-aware timestamp",
            offset=byte_offset,
            line_number=line_number,
        )
    source_event = source.get("source_event_time")
    occurred_at = None
    occurred_raw = None
    occurred_offset = None
    unknown_codes: list[str] = []
    if source_event is None:
        present_times = [
            name
            for name in ("started_at", "finished_at", "last_success_at")
            if isinstance(metadata.get(name), dict)
        ]
        if present_times:
            raise SourceFailure(
                "OWNER_PROJECTION_EVENT_TIME_INVALID",
                "source_event_time is null while projected time fields are present",
                offset=byte_offset,
                line_number=line_number,
            )
        unknown_codes.append("SOURCE_EVENT_TIME_MISSING")
    elif isinstance(source_event, dict):
        occurred_at, occurred_raw, occurred_offset, occurred_unknown = (
            normalize_timestamp(source_event.get("utc"))
        )
        if occurred_at is None or occurred_unknown:
            raise SourceFailure(
                "OWNER_PROJECTION_EVENT_TIME_INVALID",
                "source_event_time is not a normalized timestamp",
                offset=byte_offset,
                line_number=line_number,
            )
        occurred_raw = source_event.get("raw")
        occurred_offset = source_event.get("source_offset")
        source_field = source_event.get("source_field")
        if source_field not in {"started_at", "finished_at", "last_success_at"}:
            raise SourceFailure(
                "OWNER_PROJECTION_EVENT_TIME_INVALID",
                "source_event_time uses an unsupported source field",
                offset=byte_offset,
                line_number=line_number,
            )
        metadata_time = metadata.get(source_field)
        if not isinstance(metadata_time, dict) or any(
            metadata_time.get(key) != source_event.get(key)
            for key in ("utc", "raw", "source_offset")
        ):
            raise SourceFailure(
                "OWNER_PROJECTION_EVENT_TIME_INVALID",
                "source_event_time does not match projected metadata",
                offset=byte_offset,
                line_number=line_number,
            )
    else:
        raise SourceFailure(
            "OWNER_PROJECTION_EVENT_TIME_INVALID",
            "source_event_time must be an object or null",
            offset=byte_offset,
            line_number=line_number,
        )
    source_revision = raw_source_revision
    if source_revision is None:
        source_revision = f"projection:{metadata_digest}"
        unknown_codes.append("SOURCE_REVISION_NOT_PRESENT")
    projected_fields = source.get("projected_fields")
    if not isinstance(projected_fields, list) or not all(
        isinstance(item, str) and item in OWNER_PROJECTED_FIELDS
        for item in projected_fields
    ):
        raise SourceFailure(
            "OWNER_PROJECTION_FIELDS_INVALID",
            "projected_fields contains an unapproved field",
            offset=byte_offset,
            line_number=line_number,
        )
    if (
        len(projected_fields) > len(OWNER_PROJECTED_FIELDS)
        or len(projected_fields) != len(set(projected_fields))
    ):
        raise SourceFailure(
            "OWNER_PROJECTION_FIELDS_INVALID",
            "projected_fields must be a bounded unique field list",
            offset=byte_offset,
            line_number=line_number,
        )
    expected_present_fields = {
        name for name, value in metadata.items() if value is not None
    }
    if set(projected_fields) != expected_present_fields:
        raise SourceFailure(
            "OWNER_PROJECTION_FIELDS_INVALID",
            "projected_fields does not equal the present metadata fields",
            offset=byte_offset,
            line_number=line_number,
        )
    event_type = _safe_token(
        metadata.get("kind") or metadata.get("status") or "owner_projection",
        limit=128,
    )
    if not event_type:
        event_type = "owner_projection"
    refs = [f"run_id:{run_id}", f"projection:{projection_event_id}"]
    source_id = _safe_token(metadata.get("source_id"), limit=256)
    if source_id:
        refs.append(f"source_id:{source_id}")
    raw_source_ids = metadata.get("source_ids")
    if isinstance(raw_source_ids, list):
        for value in raw_source_ids[:12]:
            token = _safe_token(value, limit=256)
            if token:
                refs.append(f"source_ids:{token}")
    dedup_identity = "|".join(
        (
            "university-os",
            "observation_runs",
            source_record_id,
            (
                f"SOURCE:{raw_source_revision}"
                if raw_source_revision is not None
                else f"DERIVED:{metadata_digest}"
            ),
        )
    )
    dedup_key = f"dedup_{sha256_bytes(dedup_identity.encode('utf-8'))[:40]}"
    dataset_event_id = f"dsev_{sha256_bytes(dedup_identity.encode('utf-8'))[:32]}"
    projected_unknowns = source.get("unknowns")
    projected_flags = source.get("quality_flags")
    for field_name, values in (
        ("unknowns", projected_unknowns),
        ("quality_flags", projected_flags),
    ):
        if (
            not isinstance(values, list)
            or len(values) > 64
            or len(values) != len(set(values))
            or any(
                not isinstance(value, str)
                or _safe_token(value, limit=128) != value
                for value in values
            )
        ):
            raise SourceFailure(
                "OWNER_PROJECTION_VALUE_INVALID",
                f"{field_name} must be a bounded unique token list",
                offset=byte_offset,
                line_number=line_number,
            )
    for value in projected_unknowns or []:
        if isinstance(value, str) and _safe_token(value, limit=128):
            unknown_codes.append(value)
    quality_flags: list[str] = ["OWNER_PROJECTED_STREAM"]
    if occurred_at is None:
        quality_flags.append("OCCURRED_AT_UNKNOWN")
    for value in projected_flags or []:
        if isinstance(value, str) and _safe_token(value, limit=128):
            quality_flags.append(value)
    completeness = source.get("completeness")
    if completeness not in {"COMPLETE", "PARTIAL"}:
        raise SourceFailure(
            "OWNER_PROJECTION_COMPLETENESS_INVALID",
            "projection completeness is not controlled",
            offset=byte_offset,
            line_number=line_number,
        )
    return {
        "dataset_event_id": dataset_event_id,
        "source_owner": "university-os",
        "source_stream": "observation_runs",
        "source_event_id": source_record_id,
        "source_revision": source_revision,
        "source_refs": refs[:20],
        "event_type": event_type,
        "occurred_at": occurred_at,
        "occurred_at_raw": occurred_raw,
        "occurred_at_source_offset": occurred_offset,
        "source_recorded_at": projected_at,
        "source_recorded_at_raw": projected_at_raw,
        "source_recorded_at_offset": projected_at_offset,
        "captured_at": captured_at,
        "recorded_at": captured_at,
        "actor": "owner-projector",
        "model_id": None,
        "prompt_hash": None,
        "workflow_name": None,
        "workflow_version": None,
        "schema_version": ENVELOPE_SCHEMA_VERSION,
        "adapter_version": adapter_version,
        "privacy_class": PRIVACY_PROFILE,
        "redaction_profile": REDACTION_PROFILE,
        "dedup_key": dedup_key,
        "source_line_number": line_number,
        "source_byte_offset": byte_offset,
        "unknowns": sorted(set(unknown_codes)),
        "quality_flags": sorted(set(quality_flags)),
        "owner_projection": {
            "projection_event_id": projection_event_id,
            "projection_version": projection_version,
            "projected_at": projected_at,
            "projected_fields": sorted(set(projected_fields)),
            "completeness": completeness,
            "metadata_digest": metadata_digest,
            "source_event_time": source_event,
            "source_physical_line_number": source.get(
                "source_physical_line_number"
            ),
        },
        "owner_projected_metadata": metadata,
    }


def normalize_source_event(
    *,
    source_owner: str,
    source_stream: str,
    adapter_version: str,
    source: dict[str, Any],
    line_number: int,
    byte_offset: int,
    captured_at: str,
    expected_adapter: str | None = None,
) -> dict[str, Any]:
    if expected_adapter == "owner_projected_uos_offset":
        if source.get("schema") != OWNER_PROJECTION_SCHEMA:
            raise SourceFailure(
                "OWNER_PROJECTION_SCHEMA_REQUIRED",
                "the projected adapter accepts only projected projection events",
                offset=byte_offset,
                line_number=line_number,
            )
        return _normalize_owner_projected_event(
            source=source,
            adapter_version=adapter_version,
            line_number=line_number,
            byte_offset=byte_offset,
            captured_at=captured_at,
        )
    if source.get("schema") == OWNER_PROJECTION_SCHEMA:
        raise SourceFailure(
            "OWNER_PROJECTION_ADAPTER_REQUIRED",
            "projected events require the owner_projected_uos_offset adapter",
            offset=byte_offset,
            line_number=line_number,
        )
    if source_owner == "university-os":
        source_event_id = _first_string(source, ("id", "event_id", "run_id", "job_id"))
        raw_revision = _first_string(source, ("source_revision", "revision"))
        event_type = _first_string(source, ("event_type", "kind", "status"))
        _, occurred = _time_window(
            source,
            (
                "occurred_at",
                "timestamp",
                "started_at",
                "scheduled_at",
                "created_at",
                "finished_at",
            ),
        )
        source_recorded = source.get("recorded_at")
        actor = _first_string(source, ("actor", "agent"))
        refs = _safe_refs(source, prefix="")
        capture_mode = "SOURCE_LOG"
    elif source_owner == "agent-relay":
        source_event_id = _first_string(source, ("event_id", "id"))
        raw_revision = _first_string(source, ("source_revision", "revision", "revision_id"))
        event_type = _first_string(source, ("event_type", "from_status"))
        _, occurred = _time_window(
            source, ("occurred_at", "timestamp", "created_at", "finished_at")
        )
        source_recorded = source.get("recorded_at")
        actor = _first_string(source, ("actor", "agent"))
        refs = _safe_refs(source, prefix="")
        capture_mode = "SOURCE_LOG"
    elif source_owner == "cairn":
        source_event_id = _first_string(source, ("id", "dedup_key", "subject_id"))
        raw_revision = _first_string(source, ("source_revision", "revision"))
        event_type = "decision_snapshot"
        _, occurred = _time_window(source, ("occurred_at", "at", "last_at"))
        source_recorded = source.get("recorded_at")
        actor = _first_string(source, ("actor",))
        refs = _safe_refs(source, prefix=f"decision:{source_event_id}" if source_event_id else "")
        capture_mode = "SNAPSHOT_DERIVED"
    else:
        raise SourceFailure(
            "UNKNOWN_SOURCE_OWNER",
            f"unsupported source_owner: {source_owner}",
            offset=byte_offset,
            line_number=line_number,
        )

    if not source_event_id:
        raise SourceFailure(
            "MISSING_SOURCE_EVENT_ID",
            "source record has no stable ID",
            offset=byte_offset,
            line_number=line_number,
        )
    if not event_type:
        event_type = "unknown"

    unknown_codes: list[str] = []
    quality_flags: list[str] = [capture_mode]
    occurred_at, occurred_raw, occurred_offset, occurred_unknown = occurred
    if occurred_unknown:
        unknown_codes.append(occurred_unknown)
        if occurred_at is None:
            quality_flags.append("OCCURRED_AT_UNKNOWN")

    source_recorded_at, source_recorded_raw, source_offset, recorded_unknown = (
        normalize_timestamp(source_recorded)
    )
    if recorded_unknown:
        unknown_codes.append(
            recorded_unknown
            if recorded_unknown.startswith("SOURCE_")
            else f"SOURCE_{recorded_unknown}"
        )

    runtime = _runtime_metadata(source)
    metadata_seed = {
        "source_event_id": source_event_id,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "occurred_at_raw": occurred_raw,
        "occurred_at_source_offset": occurred_offset,
        "source_recorded_at": source_recorded_at,
        "source_recorded_at_raw": source_recorded_raw,
        "source_recorded_at_offset": source_offset,
        "actor": actor or "unknown",
        "source_refs": refs,
        "runtime": runtime,
    }
    metadata_digest = sha256_json(metadata_seed)

    if raw_revision:
        source_revision = raw_revision
    elif source_owner == "cairn":
        seen_count = source.get("seen_count")
        last_at = source.get("last_at")
        if not isinstance(seen_count, int) or isinstance(seen_count, bool):
            seen_count = "UNKNOWN"
            unknown_codes.append("CAIRN_SEEN_COUNT_UNKNOWN")
        if not isinstance(last_at, (int, float)) or isinstance(last_at, bool):
            last_at = "UNKNOWN"
            unknown_codes.append("CAIRN_LAST_AT_UNKNOWN")
        source_revision = (
            f"seen_count={seen_count};last_at={last_at};digest={metadata_digest}"
        )
        quality_flags.append("REVISION_DERIVED_FROM_MUTABLE_SNAPSHOT")
    else:
        source_revision = f"metadata:{metadata_digest}"
        quality_flags.append("SOURCE_REVISION_INFERRED")

    for field, code in (
        ("model_id", "MODEL_ID_UNKNOWN"),
        ("prompt_hash", "PROMPT_HASH_UNKNOWN"),
        ("workflow_version", "WORKFLOW_VERSION_UNKNOWN"),
    ):
        if runtime[field] is None:
            unknown_codes.append(code)
    if source_owner == "cairn":
        quality_flags.extend(
            ["MUTABLE_SOURCE_SNAPSHOT", "NOT_AN_IMMUTABLE_EVENT_HISTORY"]
        )
    identity = "|".join(
        (source_owner, source_stream, source_event_id, source_revision)
    )
    dedup_key = f"dedup_{sha256_bytes(identity.encode('utf-8'))[:40]}"
    dataset_event_id = f"dsev_{sha256_bytes(identity.encode('utf-8'))[:32]}"
    recorded_at = captured_at
    normalized: dict[str, Any] = {
        "dataset_event_id": dataset_event_id,
        "source_owner": source_owner,
        "source_stream": source_stream,
        "source_event_id": source_event_id,
        "source_revision": source_revision,
        "source_refs": refs,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "occurred_at_raw": occurred_raw,
        "occurred_at_source_offset": occurred_offset,
        "source_recorded_at": source_recorded_at,
        "source_recorded_at_raw": source_recorded_raw,
        "source_recorded_at_offset": source_offset,
        "captured_at": captured_at,
        "recorded_at": recorded_at,
        "actor": actor or "unknown",
        "model_id": runtime["model_id"],
        "prompt_hash": runtime["prompt_hash"],
        "workflow_name": runtime["workflow_name"],
        "workflow_version": runtime["workflow_version"],
        "schema_version": ENVELOPE_SCHEMA_VERSION,
        "adapter_version": adapter_version,
        "privacy_class": PRIVACY_PROFILE,
        "redaction_profile": REDACTION_PROFILE,
        "dedup_key": dedup_key,
        "source_line_number": line_number,
        "source_byte_offset": byte_offset,
        "unknowns": sorted(set(unknown_codes)),
        "quality_flags": sorted(set(quality_flags)),
    }
    return normalized


def _metadata_fingerprint(record: dict[str, Any]) -> str:
    excluded = {
        "captured_at",
        "recorded_at",
        "source_record_sha256",
        "source_line_number",
        "source_byte_offset",
        "quality_flags",
    }
    projected = {key: value for key, value in record.items() if key not in excluded}
    return sha256_json(projected)


def build_capture_index(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for record in records:
        dedup_key = record.get("dedup_key")
        if not isinstance(dedup_key, str) or not dedup_key:
            raise CaptureCorruption("capture record is missing dedup_key")
        fingerprint = _metadata_fingerprint(record)
        prior = index.get(dedup_key)
        if prior and prior["metadata_fingerprint"] != fingerprint:
            raise CaptureCorruption(
                f"capture contains conflicting revisions for {dedup_key}"
            )
        index[dedup_key] = {
            "metadata_fingerprint": fingerprint,
            "record": record,
        }
    return index


def source_file_identity(path: Path) -> str:
    stat = path.stat()
    identity = f"{path.resolve()}|{stat.st_dev}|{stat.st_ino}"
    return sha256_bytes(identity.encode("utf-8"))


def last_record_at_offset(path: Path, offset: int) -> tuple[bytes, int] | None:
    """Read the complete record immediately before an absolute byte offset."""
    if offset <= 0:
        return None
    window = min(offset, 1024 * 1024)
    start = offset - window
    with path.open("rb") as handle:
        handle.seek(start)
        chunk = handle.read(window)
    if not chunk:
        return None
    line_offset = start
    lines: list[tuple[bytes, int]] = []
    for raw_line in chunk.splitlines(keepends=True):
        lines.append((raw_line, line_offset))
        line_offset += len(raw_line)
    for index in range(len(lines) - 1, -1, -1):
        raw_line, record_start = lines[index]
        content = raw_line.rstrip(b"\r\n")
        if content.strip():
            return content, record_start
        if start > 0 and index == 0:
            break
    if start > 0:
        raise SourceFailure(
            "RECORD_TOO_LARGE",
            "cannot verify the last record within the 1 MiB safety window",
        )
    return None


def record_at_offset(path: Path, offset: int) -> tuple[bytes, int] | None:
    """Read the complete non-empty record whose byte start is ``offset``."""
    if offset < 0:
        raise SourceFailure(
            "CURSOR_NEGATIVE_OFFSET",
            "saved anchor offset is negative",
            offset=offset,
        )
    size = path.stat().st_size
    if offset > size:
        raise SourceFailure(
            "CURSOR_BOUNDARY_INVALID",
            "saved anchor starts after the end of the source",
            offset=offset,
        )
    with path.open("rb") as handle:
        handle.seek(offset)
        raw_line = handle.readline(MAX_RECORD_BYTES + 1)
    if not raw_line:
        return None
    if len(raw_line) > MAX_RECORD_BYTES or not raw_line.endswith(b"\n"):
        raise SourceFailure(
            "RECORD_TOO_LARGE",
            "cannot verify the anchored record as one complete JSONL line",
            offset=offset,
        )
    content = raw_line.rstrip(b"\r\n")
    if not content.strip():
        return None
    return content, offset


def physical_line_count(path: Path, offset: int) -> int:
    """Count complete physical lines before a byte boundary."""
    if offset <= 0:
        return 0
    size = path.stat().st_size
    if offset > size:
        raise SourceFailure(
            "SOURCE_FILE_TRUNCATED",
            "source is shorter than the requested line boundary",
            offset=offset,
        )
    remaining = offset
    newline_count = 0
    with path.open("rb") as handle:
        while remaining:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                raise SourceFailure(
                    "SOURCE_FILE_TRUNCATED",
                    "source ended before the requested line boundary",
                    offset=offset,
                )
            remaining -= len(chunk)
            newline_count += chunk.count(b"\n")
    return newline_count


def make_record_anchor(
    raw_record: bytes, line_number: int, byte_offset: int
) -> dict[str, Any]:
    return {
        "byte_offset": byte_offset,
        "line_number": line_number,
        "sha256": sha256_bytes(raw_record),
    }


def upgrade_legacy_cursor_state(path: Path, state: dict[str, Any]) -> None:
    """Add explicit boundary/anchor fields to a dataset-cursor.v1 state."""
    if "boundary_kind" in state:
        return
    cursor_offset = int(state.get("last_byte_offset") or 0)
    anchor = state.get("last_record_anchor")
    if not isinstance(anchor, dict):
        expected_hash = state.get("last_record_hash")
        anchor_offset = state.get("last_record_offset")
        anchor_line = state.get("last_line_number")
        if (
            isinstance(expected_hash, str)
            and expected_hash
            and expected_hash != EMPTY_BOUNDARY_HASH
            and anchor_offset is not None
        ):
            anchor = {
                "byte_offset": int(anchor_offset),
                "line_number": (
                    int(anchor_line) if anchor_line is not None else None
                ),
                "sha256": expected_hash,
            }
        elif expected_hash == EMPTY_BOUNDARY_HASH and cursor_offset > 0:
            # Recorder 0.1.0 could discard a real anchor when it consumed only
            # blank lines. Recover the preceding record for future checks. The
            # first migrated run cannot prove that record was unchanged since
            # the old cursor was written, so the migration remains explicit.
            boundary = last_record_at_offset(path, cursor_offset)
            if boundary is not None:
                raw_record, byte_offset = boundary
                anchor = make_record_anchor(
                    raw_record,
                    physical_line_count(path, byte_offset) + 1,
                    byte_offset,
                )
                state["last_record_hash"] = anchor["sha256"]
                state["last_record_offset"] = anchor["byte_offset"]
                state["last_line_number"] = anchor["line_number"]
                state["cursor_migration"] = (
                    "LEGACY_EMPTY_ANCHOR_RECOVERED_UNVERIFIED"
                )
            else:
                anchor = None
        else:
            anchor = None
    state["last_record_anchor"] = anchor
    state["boundary_kind"] = "RECORD" if anchor else "EMPTY"
    state.setdefault(
        "last_consumed_line_number",
        physical_line_count(path, cursor_offset),
    )


def verify_cursor_boundary(
    path: Path, offset: int, state: dict[str, Any]
) -> SourceFailure | None:
    if offset < 0:
        return SourceFailure(
            "CURSOR_NEGATIVE_OFFSET",
            "saved cursor offset is negative",
            offset=offset,
        )
    if offset <= 0:
        return None
    expected_hash = state.get("last_record_hash")
    if not expected_hash:
        return SourceFailure(
            "CURSOR_BOUNDARY_HASH_MISSING",
            "nonzero cursor has no last-record hash",
            offset=offset,
        )
    anchor = state.get("last_record_anchor")
    if anchor is None:
        if state.get("boundary_kind") == "EMPTY":
            return None
        return SourceFailure(
            "CURSOR_BOUNDARY_INVALID",
            "saved cursor has no record anchor or explicit empty boundary",
            offset=offset,
        )
    if not isinstance(anchor, dict):
        return SourceFailure(
            "CURSOR_BOUNDARY_INVALID",
            "saved record anchor has an invalid shape",
            offset=offset,
        )
    try:
        anchor_offset = int(anchor["byte_offset"])
        anchor_hash = str(anchor["sha256"])
    except (KeyError, TypeError, ValueError):
        return SourceFailure(
            "CURSOR_BOUNDARY_INVALID",
            "saved record anchor is missing byte_offset or sha256",
            offset=offset,
        )
    if anchor_offset < 0 or anchor_offset > offset:
        return SourceFailure(
            "CURSOR_BOUNDARY_MOVED",
            "saved record anchor is outside the consumed source range",
            offset=anchor_offset,
        )
    if anchor_hash != expected_hash:
        return SourceFailure(
            "CURSOR_BOUNDARY_MISMATCH",
            "top-level cursor hash disagrees with the retained record anchor",
            offset=anchor_offset,
        )
    try:
        anchored = record_at_offset(path, anchor_offset)
    except SourceFailure as exc:
        return exc
    if anchored is None:
        return SourceFailure(
            "CURSOR_BOUNDARY_INVALID",
            "saved anchor no longer points to a non-empty source record",
            offset=anchor_offset,
        )
    record, record_offset = anchored
    if record_offset != anchor_offset:
        return SourceFailure(
            "CURSOR_BOUNDARY_MOVED",
            "last validated record moved while the file identity remained unchanged",
            offset=anchor_offset,
        )
    if sha256_bytes(record) != anchor_hash:
        return SourceFailure(
            "CURSOR_RECORD_HASH_MISMATCH",
            "last validated source record no longer matches the saved hash",
            offset=anchor_offset,
        )
    return None


def _cursor_consumed_line_number(
    path: Path, offset: int, state: dict[str, Any]
) -> int:
    value = state.get("last_consumed_line_number")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return physical_line_count(path, offset)


def _cursor_anchor(state: dict[str, Any]) -> dict[str, Any] | None:
    anchor = state.get("last_record_anchor")
    return anchor if isinstance(anchor, dict) else None


def _cursor_anchor_fields(anchor: dict[str, Any] | None) -> dict[str, Any]:
    if anchor is None:
        return {
            "boundary_kind": "EMPTY",
            "last_record_hash": EMPTY_BOUNDARY_HASH,
            "last_record_offset": None,
            "last_line_number": None,
            "last_record_anchor": None,
        }
    line_number = (
        int(anchor["line_number"])
        if anchor.get("line_number") is not None
        else None
    )
    return {
        "boundary_kind": "RECORD",
        "last_record_hash": str(anchor["sha256"]),
        "last_record_offset": int(anchor["byte_offset"]),
        "last_line_number": line_number,
        "last_record_anchor": {
            "byte_offset": int(anchor["byte_offset"]),
            "line_number": line_number,
            "sha256": str(anchor["sha256"]),
        },
    }


def _line_after_consumed_bytes(
    base_line_number: int, raw: bytes, consumed_bytes: int
) -> int:
    if consumed_bytes <= 0:
        return base_line_number
    return base_line_number + raw[:consumed_bytes].count(b"\n")


def _write_cursor_state(
    *,
    stream: dict[str, Any],
    identity: str,
    consumed_offset: int,
    consumed_line_number: int,
    anchor: dict[str, Any] | None,
    last_event_id: Any,
    prior: dict[str, Any],
    failure: SourceFailure | None,
    captured_at: str,
) -> dict[str, Any]:
    value = {
        "source_owner": stream["source_owner"],
        "source_stream": stream["source_stream"],
        "adapter": stream["adapter"],
        "source_locator": stream["path"],
        "source_file_identity": identity,
        "last_byte_offset": consumed_offset,
        "last_event_id": last_event_id,
        **_cursor_anchor_fields(anchor),
        "last_consumed_line_number": consumed_line_number,
        "consumed_boundary": {
            "byte_offset": consumed_offset,
            "line_number": consumed_line_number,
        },
        "last_successful_capture": (
            prior.get("last_successful_capture") if failure else captured_at
        ),
        "failure_state": failure.as_dict() if failure else None,
    }
    migration = prior.get("cursor_migration")
    if migration:
        value["cursor_migration"] = migration
    return value


@dataclass
class StreamResult:
    stream_id: str
    source_owner: str
    source_stream: str
    adapter: str
    adapter_version: str
    capture_mode: str
    status: str
    read_count: int = 0
    appended_count: int = 0
    duplicate_count: int = 0
    quarantined_count: int = 0
    failure: SourceFailure | None = None
    cursor: dict[str, Any] | None = None
    source_locator: str = ""
    source_file_identity: str | None = None
    source_file_sha256: str | None = None

    def coverage(self) -> dict[str, Any]:
        return {
            "stream_id": self.stream_id,
            "source_owner": self.source_owner,
            "source_stream": self.source_stream,
            "adapter": self.adapter,
            "adapter_version": self.adapter_version,
            "capture_mode": self.capture_mode,
            "source_locator": self.source_locator,
            "source_file_identity": self.source_file_identity,
            "source_file_sha256": self.source_file_sha256,
            "status": self.status,
            "completeness": "COMPLETE" if self.status == "OK" else "PARTIAL",
            "records_read": self.read_count,
            "records_appended": self.appended_count,
            "duplicates_skipped": self.duplicate_count,
            "quarantined": self.quarantined_count,
            "failure": self.failure.as_dict() if self.failure else None,
        }


class Recorder:
    def __init__(
        self,
        *,
        source_root: Path,
        output_dir: Path,
        dataset_id: str,
        dataset_name: str,
        clock: str | None = None,
    ) -> None:
        self.source_root = source_root.resolve()
        self.output_dir = output_dir.resolve()
        self.dataset_id = dataset_id
        self.dataset_name = dataset_name
        self.clock = clock
        self.now = utc_now(clock)
        self.captured_at = iso_utc(self.now)
        self.capture_path = self.output_dir / "capture.jsonl"
        self.cursor_path = self.output_dir / "cursor.json"
        self.manifest_path = self.output_dir / "manifest.json"
        self.quarantine_path = self.output_dir / "quarantine.jsonl"
        self.recovery_path = self.output_dir / "capture-recovery.jsonl"
        self.lock_path = self.output_dir / ".recorder.lock"

    def _source_path(self, stream: dict[str, Any]) -> Path:
        raw = stream.get("path")
        if not isinstance(raw, str) or not raw.strip():
            raise SourceFailure("INVALID_SOURCE_PATH", "source path must be a string")
        relative = Path(raw)
        if relative.is_absolute():
            raise SourceFailure(
                "UNSAFE_SOURCE_PATH", "absolute source paths are not allowed"
            )
        candidate = (self.source_root / relative).resolve()
        try:
            candidate.relative_to(self.source_root)
        except ValueError as exc:
            raise SourceFailure(
                "UNSAFE_SOURCE_PATH", "source path escapes the fixture root"
            ) from exc
        return candidate

    def _load_cursor(self) -> dict[str, Any]:
        if not self.cursor_path.exists():
            return {
                "schema_version": CURSOR_SCHEMA_VERSION,
                "updated_at": None,
                "streams": {},
            }
        value = json.loads(self.cursor_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("streams"), dict):
            raise CaptureCorruption("cursor.json has an invalid shape")
        return value

    def _write_cursor(self, cursor: dict[str, Any]) -> None:
        cursor["schema_version"] = CURSOR_SCHEMA_VERSION
        cursor["updated_at"] = self.captured_at
        cursor["streams"] = dict(sorted(cursor.get("streams", {}).items()))
        atomic_write_json(self.cursor_path, cursor)

    def _append_quarantine(
        self, stream: dict[str, Any], failure: SourceFailure
    ) -> None:
        item = {
            "schema_version": "dataset-quarantine.v1",
            "source_owner": stream["source_owner"],
            "source_stream": stream["source_stream"],
            "stream_id": stream["id"],
            "first_seen_at": self.captured_at,
            "failure": failure.as_dict(),
        }
        identity = {
            "source_owner": item["source_owner"],
            "source_stream": item["source_stream"],
            "stream_id": item["stream_id"],
            "failure": item["failure"],
        }
        item["quarantine_id"] = "qtn_" + sha256_json(identity)[:24]
        if self.quarantine_path.exists():
            for line in self.quarantine_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    prior = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if prior.get("quarantine_id") == item["quarantine_id"]:
                    return
        append_jsonl(self.quarantine_path, [item])

    def _parse_jsonl_prefix(
        self, raw: bytes, base_offset: int, base_line_number: int = 0
    ) -> tuple[list[tuple[dict[str, Any], bytes, int, int]], int, SourceFailure | None]:
        parsed: list[tuple[dict[str, Any], bytes, int, int]] = []
        consumed = 0
        line_number = base_line_number
        for raw_line in raw.splitlines(keepends=True):
            line_number += 1
            line_offset = base_offset + consumed
            if not raw_line.endswith(b"\n"):
                failure = SourceFailure(
                    "INCOMPLETE_JSONL_TAIL",
                    "source ends with an incomplete JSONL record",
                    offset=line_offset,
                    line_number=line_number,
                )
                return parsed, consumed, failure
            consumed += len(raw_line)
            content = raw_line.rstrip(b"\r\n")
            if not content.strip():
                continue
            try:
                value = json.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                failure = SourceFailure(
                    "INVALID_JSONL_RECORD",
                    f"source JSONL record is invalid: {type(exc).__name__}",
                    offset=line_offset,
                    line_number=line_number,
                )
                return parsed, consumed - len(raw_line), failure
            if not isinstance(value, dict):
                failure = SourceFailure(
                    "NON_OBJECT_JSONL_RECORD",
                    "source JSONL record is not an object",
                    offset=line_offset,
                    line_number=line_number,
                )
                return parsed, consumed - len(raw_line), failure
            parsed.append((value, content, line_number, line_offset))
        return parsed, consumed, None

    def _existing_index(self) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        records = read_capture(self.capture_path)
        return records, build_capture_index(records)

    def _capture_records(
        self,
        *,
        parsed: list[tuple[dict[str, Any], bytes, int, int]],
        stream: dict[str, Any],
        existing_index: dict[str, dict[str, Any]],
        result: StreamResult,
        extra_flags_by_position: dict[int, list[str]] | None = None,
    ) -> tuple[list[dict[str, Any]], SourceFailure | None, int]:
        to_append: list[dict[str, Any]] = []
        for position, (source, raw_line, line_number, byte_offset) in enumerate(parsed):
            result.read_count += 1
            captured_at = iso_utc(utc_now(self.clock))
            try:
                normalized = normalize_source_event(
                    source_owner=stream["source_owner"],
                    source_stream=stream["source_stream"],
                    adapter_version=stream.get("adapter_version", "1.0.0"),
                    source=source,
                    line_number=line_number,
                    byte_offset=byte_offset,
                    captured_at=captured_at,
                    expected_adapter=stream.get("adapter"),
                )
            except SourceFailure as exc:
                return to_append, exc, position
            extra_flags = (extra_flags_by_position or {}).get(position, [])
            if extra_flags:
                normalized["quality_flags"] = sorted(
                    set(normalized["quality_flags"]) | set(extra_flags)
                )
            dedup_key = normalized["dedup_key"]
            fingerprint = _metadata_fingerprint(normalized)
            prior = existing_index.get(dedup_key)
            if prior:
                if prior["metadata_fingerprint"] != fingerprint:
                    return to_append, SourceFailure(
                        "SOURCE_REVISION_CONTENT_CONFLICT",
                        "the same source identity/revision produced different metadata",
                        offset=byte_offset,
                        line_number=line_number,
                    ), position
                result.duplicate_count += 1
                continue
            existing_index[dedup_key] = {
                "metadata_fingerprint": fingerprint,
                "record": normalized,
            }
            to_append.append(normalized)
            result.appended_count += 1
        return to_append, None, len(parsed)

    def _offset_adapter(
        self,
        *,
        stream: dict[str, Any],
        cursor: dict[str, Any],
        index: dict[str, dict[str, Any]],
    ) -> tuple[StreamResult, list[dict[str, Any]]]:
        result = StreamResult(
            stream_id=stream["id"],
            source_owner=stream["source_owner"],
            source_stream=stream["source_stream"],
            adapter=stream["adapter"],
            adapter_version=stream.get("adapter_version", "1.0.0"),
            capture_mode=stream.get("capture_mode", "SOURCE_LOG"),
            status="OK",
        )
        state = cursor["streams"].get(stream["id"], {})
        try:
            path = self._source_path(stream)
        except SourceFailure as failure:
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, None, state, failure=failure)
            return result, []
        if not path.exists():
            failure = SourceFailure("SOURCE_MISSING", "synthetic source file is missing")
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, None, state, failure=failure)
            return result, []

        identity = source_file_identity(path)
        result.source_locator = stream["path"]
        result.source_file_identity = identity
        result.source_file_sha256 = sha256_file(path)
        size = path.stat().st_size
        prior_identity = state.get("source_file_identity")
        if prior_identity and prior_identity != identity:
            failure = SourceFailure(
                "SOURCE_FILE_IDENTITY_MISMATCH",
                "source file identity changed; refusing automatic cursor reset",
            )
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(
                stream, identity, state, failure=failure
            )
            return result, []

        offset = int(state.get("last_byte_offset") or 0)
        if offset < 0 or offset > size:
            failure = SourceFailure(
                "SOURCE_FILE_TRUNCATED",
                "source is shorter than the saved byte cursor",
                offset=offset,
            )
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, identity, state, failure=failure)
            return result, []
        upgrade_legacy_cursor_state(path, state)
        boundary_failure = verify_cursor_boundary(path, offset, state)
        if boundary_failure:
            result.status = "ERROR"
            result.failure = boundary_failure
            result.cursor = self._cursor_state(
                stream, identity, state, failure=boundary_failure
            )
            return result, []

        with path.open("rb") as handle:
            handle.seek(offset)
            raw_tail = handle.read()
        consumed_line_number = _cursor_consumed_line_number(path, offset, state)
        parsed, consumed, failure = self._parse_jsonl_prefix(
            raw_tail,
            offset,
            consumed_line_number,
        )
        to_append, normalize_failure, usable_count = self._capture_records(
            parsed=parsed,
            stream=stream,
            existing_index=index,
            result=result,
        )
        usable = parsed[:usable_count]
        if normalize_failure is not None:
            if failure is None:
                failure = normalize_failure
            elif (
                normalize_failure.offset is not None
                and failure.offset is not None
                and normalize_failure.offset < failure.offset
            ):
                failure = normalize_failure
        failure_offsets = [
            item.offset
            for item in (failure, normalize_failure)
            if item is not None and item.offset is not None
        ]
        new_offset = min(failure_offsets) if failure_offsets else offset + consumed
        new_consumed_line_number = _line_after_consumed_bytes(
            consumed_line_number, raw_tail, new_offset - offset
        )
        anchor = _cursor_anchor(state)
        if usable:
            anchor = make_record_anchor(
                usable[-1][1], usable[-1][2], usable[-1][3]
            )
        if failure:
            result.status = "PARTIAL" if usable else "ERROR"
            result.failure = failure
            result.quarantined_count = 1
        result.cursor = _write_cursor_state(
            stream=stream,
            identity=identity,
            consumed_offset=new_offset,
            consumed_line_number=new_consumed_line_number,
            anchor=anchor,
            last_event_id=state.get("last_event_id"),
            prior=state,
            failure=failure,
            captured_at=self.captured_at,
        )
        return result, to_append

    def _event_id_adapter(
        self,
        *,
        stream: dict[str, Any],
        cursor: dict[str, Any],
        index: dict[str, dict[str, Any]],
    ) -> tuple[StreamResult, list[dict[str, Any]]]:
        result = StreamResult(
            stream_id=stream["id"],
            source_owner=stream["source_owner"],
            source_stream=stream["source_stream"],
            adapter=stream["adapter"],
            adapter_version=stream.get("adapter_version", "1.0.0"),
            capture_mode=stream.get("capture_mode", "SOURCE_LOG"),
            status="OK",
        )
        state = cursor["streams"].get(stream["id"], {})
        try:
            path = self._source_path(stream)
        except SourceFailure as failure:
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, None, state, failure=failure)
            return result, []
        if not path.exists():
            failure = SourceFailure("SOURCE_MISSING", "synthetic source file is missing")
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, None, state, failure=failure)
            return result, []

        identity = source_file_identity(path)
        result.source_locator = stream["path"]
        result.source_file_identity = identity
        result.source_file_sha256 = sha256_file(path)
        size = path.stat().st_size
        prior_identity = state.get("source_file_identity")
        if prior_identity and prior_identity != identity:
            failure = SourceFailure(
                "SOURCE_FILE_IDENTITY_MISMATCH",
                "source file identity changed; refusing automatic cursor reset",
            )
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, identity, state, failure=failure)
            return result, []
        prior_offset = int(state.get("last_byte_offset") or 0)
        if prior_offset > size:
            failure = SourceFailure(
                "SOURCE_FILE_TRUNCATED",
                "source is shorter than the saved byte cursor",
                offset=prior_offset,
            )
            result.status = "ERROR"
            result.failure = failure
            result.cursor = self._cursor_state(stream, identity, state, failure=failure)
            return result, []
        upgrade_legacy_cursor_state(path, state)
        boundary_failure = verify_cursor_boundary(path, prior_offset, state)
        if boundary_failure:
            result.status = "ERROR"
            result.failure = boundary_failure
            result.cursor = self._cursor_state(
                stream, identity, state, failure=boundary_failure
            )
            return result, []
        with path.open("rb") as handle:
            handle.seek(prior_offset)
            raw = handle.read()
        consumed_line_number = _cursor_consumed_line_number(
            path, prior_offset, state
        )
        parsed, parsed_consumed, failure = self._parse_jsonl_prefix(
            raw,
            prior_offset,
            consumed_line_number,
        )
        valid_parsed: list[tuple[dict[str, Any], bytes, int, int]] = []
        extra_flags_by_position: dict[int, list[str]] = {}
        prior_event_id = int(state.get("last_event_id") or 0)
        for source, raw_line, line_number, byte_offset in parsed:
            value = source.get("event_id")
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
            ):
                invalid_failure = SourceFailure(
                    "INVALID_EVENT_ID",
                    "Relay event_id must be a positive integer",
                    offset=byte_offset,
                    line_number=line_number,
                )
                if (
                    failure is None
                    or failure.offset is None
                    or (
                        invalid_failure.offset is not None
                        and invalid_failure.offset < failure.offset
                    )
                ):
                    failure = invalid_failure
                break
            if value <= prior_event_id:
                extra_flags_by_position[len(valid_parsed)] = [
                    "EVENT_ID_BEHIND_CURSOR"
                ]
            valid_parsed.append((source, raw_line, line_number, byte_offset))
        to_append, normalize_failure, usable_count = self._capture_records(
            parsed=valid_parsed,
            stream=stream,
            existing_index=index,
            result=result,
            extra_flags_by_position=extra_flags_by_position,
        )
        usable = valid_parsed[:usable_count]
        if normalize_failure is not None:
            if failure is None:
                failure = normalize_failure
            elif (
                normalize_failure.offset is not None
                and failure.offset is not None
                and normalize_failure.offset < failure.offset
            ):
                failure = normalize_failure
        event_ids = [
            source["event_id"]
            for source, _, _, _ in usable
            if isinstance(source.get("event_id"), int)
            and not isinstance(source.get("event_id"), bool)
        ]
        last_event_id = max(
            [int(state.get("last_event_id") or 0), *event_ids],
            default=0,
        )
        if failure:
            result.status = "PARTIAL" if usable else "ERROR"
            result.failure = failure
            result.quarantined_count = 1
        failure_offsets = [
            item.offset
            for item in (failure, normalize_failure)
            if item is not None and item.offset is not None
        ]
        if failure_offsets:
            consumed = min(failure_offsets)
        elif parsed_consumed:
            consumed = prior_offset + parsed_consumed
        else:
            consumed = prior_offset
        anchor = _cursor_anchor(state)
        if usable:
            anchor = make_record_anchor(
                usable[-1][1], usable[-1][2], usable[-1][3]
            )
        result.cursor = _write_cursor_state(
            stream=stream,
            identity=identity,
            consumed_offset=consumed,
            consumed_line_number=_line_after_consumed_bytes(
                consumed_line_number, raw, consumed - prior_offset
            ),
            anchor=anchor,
            last_event_id=last_event_id,
            prior=state,
            failure=failure,
            captured_at=self.captured_at,
        )
        return result, to_append

    @staticmethod
    def _cursor_state(
        stream: dict[str, Any],
        identity: str | None,
        prior: dict[str, Any],
        *,
        failure: SourceFailure,
    ) -> dict[str, Any]:
        return {
            "source_owner": stream["source_owner"],
            "source_stream": stream["source_stream"],
            "adapter": stream["adapter"],
            "source_locator": stream["path"],
            "source_file_identity": identity,
            "last_byte_offset": int(prior.get("last_byte_offset") or 0),
            "last_event_id": prior.get("last_event_id"),
            "boundary_kind": prior.get("boundary_kind"),
            "last_record_hash": prior.get("last_record_hash"),
            "last_record_offset": prior.get("last_record_offset"),
            "last_line_number": prior.get("last_line_number"),
            "last_record_anchor": prior.get("last_record_anchor"),
            "last_consumed_line_number": prior.get("last_consumed_line_number"),
            "consumed_boundary": prior.get("consumed_boundary"),
            "last_successful_capture": prior.get("last_successful_capture"),
            "cursor_migration": prior.get("cursor_migration"),
            "failure_state": failure.as_dict(),
        }

    def _manifest(
        self,
        *,
        records: list[dict[str, Any]],
        results: list[StreamResult],
    ) -> dict[str, Any]:
        by_owner: dict[str, int] = {}
        by_stream: dict[str, int] = {}
        by_type: dict[str, int] = {}
        for record in records:
            owner = str(record.get("source_owner") or "unknown")
            stream = str(record.get("source_stream") or "unknown")
            event_type = str(record.get("event_type") or "unknown")
            by_owner[owner] = by_owner.get(owner, 0) + 1
            by_stream[stream] = by_stream.get(stream, 0) + 1
            by_type[event_type] = by_type.get(event_type, 0) + 1

        failures = [result for result in results if result.failure is not None]
        checksums: dict[str, str | None] = {
            "capture_jsonl_sha256": sha256_file(self.capture_path)
            if self.capture_path.exists()
            else None,
            "cursor_json_sha256": sha256_file(self.cursor_path)
            if self.cursor_path.exists()
            else None,
            "quarantine_jsonl_sha256": sha256_file(self.quarantine_path)
            if self.quarantine_path.exists()
            else None,
            "capture_recovery_jsonl_sha256": sha256_file(self.recovery_path)
            if self.recovery_path.exists()
            else None,
        }
        return {
            "dataset_id": self.dataset_id,
            "dataset_name": self.dataset_name,
            "dataset_version": "0.1.0",
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "event_schema_version": ENVELOPE_SCHEMA_VERSION,
            "recorder_version": RECORDER_VERSION,
            "adapter_version": "1.0.0",
            "source_streams": [
                {
                    "stream_id": result.stream_id,
                    "source_owner": result.source_owner,
                    "source_stream": result.source_stream,
                    "adapter": result.adapter,
                    "adapter_version": result.adapter_version,
                    "capture_mode": result.capture_mode,
                    "source_locator": result.source_locator,
                    "source_file_identity": result.source_file_identity,
                    "source_file_sha256": result.source_file_sha256,
                }
                for result in results
            ],
            "capture_time": self.captured_at,
            "privacy_profile": PRIVACY_PROFILE,
            "redaction_profile": REDACTION_PROFILE,
            "data_counts": {
                "total_events": len(records),
                "by_source_owner": dict(sorted(by_owner.items())),
                "by_source_stream": dict(sorted(by_stream.items())),
                "by_event_type": dict(sorted(by_type.items())),
            },
            "source_coverage": [result.coverage() for result in results],
            "completeness": {
                "status": "COMPLETE" if not failures else "PARTIAL",
                "failed_streams": [result.stream_id for result in failures],
            },
            "checksums": checksums,
            "known_limitations": [
                "Synthetic fixtures only; no production system was read.",
                "No human Ground Truth is produced.",
                "Cairn records are mutable snapshots, not an immutable occurrence history.",
                "Model, prompt, and workflow version fields remain unknown when not explicitly supplied.",
                "A source log can preserve only events exposed by its owning system.",
                "Owner-projected records preserve the existing capture envelope plus an additive owner_projection block.",
            ],
        }

    def run(self, streams: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
        validate_streams(streams)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if not (self.source_root / SYNTHETIC_ONLY_MARKER).is_file():
            raise RecorderError(
                f"synthetic-only marker missing: {self.source_root / SYNTHETIC_ONLY_MARKER}"
            )
        with _writer_lock(self.lock_path):
            recover_incomplete_capture_tail(
                self.capture_path, self.recovery_path, self.captured_at
            )
            cursor = self._load_cursor()
            _, index = self._existing_index()
            results: list[StreamResult] = []
            all_to_append: list[dict[str, Any]] = []
            for stream in streams:
                prior = cursor["streams"].get(stream["id"], {})
                if stream.get("adapter") == "relay_event_id":
                    result, to_append = self._event_id_adapter(
                        stream=stream,
                        cursor=cursor,
                        index=index,
                    )
                else:
                    result, to_append = self._offset_adapter(
                        stream=stream,
                        cursor=cursor,
                        index=index,
                    )
                results.append(result)
                all_to_append.extend(to_append)
                cursor["streams"][stream["id"]] = result.cursor or prior
                if result.failure:
                    self._append_quarantine(stream, result.failure)

            if not self.capture_path.exists():
                self.capture_path.touch()
            recorded_at = iso_utc(utc_now(self.clock))
            for record in all_to_append:
                record["recorded_at"] = recorded_at
            append_jsonl(self.capture_path, all_to_append)
            self._write_cursor(cursor)
            final_records = read_capture(self.capture_path)
            manifest = self._manifest(records=final_records, results=results)
            atomic_write_json(self.manifest_path, manifest)
            return (2 if any(result.failure for result in results) else 0), manifest


def load_config(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("config must be a JSON object")
    streams = value.get("streams")
    validate_streams(streams)
    return value


def validate_streams(streams: Any) -> None:
    if not isinstance(streams, list) or not streams:
        raise ValueError("config.streams must be a non-empty array")
    required = {
        "id",
        "source_owner",
        "source_stream",
        "adapter",
        "path",
        "capture_mode",
    }
    seen_ids: set[str] = set()
    for index, stream in enumerate(streams):
        if not isinstance(stream, dict):
            raise ValueError(f"config.streams[{index}] must be an object")
        missing = sorted(required - set(stream))
        if missing:
            raise ValueError(
                f"config.streams[{index}] missing fields: {', '.join(missing)}"
            )
        stream_id = stream["id"]
        owner = stream["source_owner"]
        adapter = stream["adapter"]
        if not _safe_token(stream_id):
            raise ValueError(f"config.streams[{index}].id must be a non-empty string")
        if stream_id in seen_ids:
            raise ValueError(f"duplicate stream id: {stream_id}")
        seen_ids.add(stream_id)
        if owner not in SUPPORTED_OWNERS:
            raise ValueError(f"unsupported source_owner: {owner}")
        if adapter not in SUPPORTED_ADAPTERS:
            raise ValueError(f"unsupported adapter: {adapter}")
        if not _safe_token(stream["source_stream"]):
            raise ValueError(
                f"config.streams[{index}].source_stream must be a non-empty string"
            )
        if not isinstance(stream["path"], str) or not stream["path"].strip():
            raise ValueError(f"config.streams[{index}].path must be a non-empty string")
        if CANARY_RE.search(stream["path"]):
            raise ValueError(f"config.streams[{index}].path contains a canary marker")
        adapter_version = stream.get("adapter_version", "1.0.0")
        if not _safe_token(adapter_version):
            raise ValueError(
                f"config.streams[{index}].adapter_version is invalid"
            )
        expected_mode = "SNAPSHOT_DERIVED" if adapter == "cairn_decision_snapshot" else "SOURCE_LOG"
        if stream["capture_mode"] != expected_mode:
            raise ValueError(
                f"config.streams[{index}].capture_mode must be {expected_mode}"
            )
        if adapter == "relay_event_id" and owner != "agent-relay":
            raise ValueError("relay_event_id requires source_owner=agent-relay")
        if adapter == "cairn_decision_snapshot" and owner != "cairn":
            raise ValueError(
                "cairn_decision_snapshot requires source_owner=cairn"
            )
        if adapter == "owner_projected_uos_offset":
            if owner != "university-os":
                raise ValueError(
                    "owner_projected_uos_offset requires source_owner=university-os"
                )
            if stream["source_stream"] != "observation_runs":
                raise ValueError(
                    "owner_projected_uos_offset requires source_stream=observation_runs"
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="JSON configuration containing synthetic source streams",
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path("fixtures"),
        help="root containing synthetic fixture files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("."),
        help="directory for capture.jsonl, manifest.json, and cursor.json",
    )
    parser.add_argument(
        "--dataset-id",
        default="ds_pos_recorder_synthetic_v1",
        help="stable synthetic dataset identifier",
    )
    parser.add_argument(
        "--dataset-name",
        default="Personal OS Dataset Recorder Synthetic MVP",
        help="human-readable synthetic dataset name",
    )
    parser.add_argument(
        "--clock",
        default=None,
        help="fixed timezone-aware timestamp for deterministic tests",
    )
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        recorder = Recorder(
            source_root=args.source_root,
            output_dir=args.output_dir,
            dataset_id=args.dataset_id,
            dataset_name=args.dataset_name,
            clock=args.clock,
        )
        exit_code, manifest = recorder.run(config["streams"])
        print(
            json.dumps(
                {
                    "status": "COMPLETE"
                    if manifest["completeness"]["status"] == "COMPLETE"
                    else "PARTIAL",
                    "capture": str(recorder.capture_path),
                    "manifest": str(recorder.manifest_path),
                    "cursor": str(recorder.cursor_path),
                    "total_events": manifest["data_counts"]["total_events"],
                    "failed_streams": manifest["completeness"]["failed_streams"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return exit_code
    except (OSError, ValueError, json.JSONDecodeError, RecorderError) as exc:
        print(f"recorder error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
