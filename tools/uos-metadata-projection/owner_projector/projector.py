#!/usr/bin/env python3
"""Synthetic University OS owner-side metadata projector.

The owner process is the only component allowed to open the raw synthetic
observation-run ledger.  It emits a bounded, schema-validated projected stream
for a separate Recorder consumer process.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


PROJECTOR_VERSION = "1.0.0"
PROJECTION_SCHEMA = "uos.owner_projection_event.v1"
PROJECTED_STREAM_DESCRIPTOR_SCHEMA = "uos.owner_projected_stream_descriptor.v1"
PROJECTION_MANIFEST_SCHEMA = "uos.owner_projection_manifest.v1"
PROJECTION_CURSOR_SCHEMA = "uos.owner_projection_cursor.v1"
SYNTHETIC_MARKER = ".synthetic-only"
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,255}$")
CANARY_RE = re.compile(r"CANARY_|MUST_NOT_BE_CAPTURED", re.IGNORECASE)
MAX_LINE_BYTES = 1024 * 1024


class ProjectionError(RuntimeError):
    """Base error for expected projector failures."""


class ProjectionFailure(ProjectionError):
    """A record or source boundary could not be safely projected."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        byte_offset: int | None = None,
        line_number: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.byte_offset = byte_offset
        self.line_number = line_number

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "byte_offset": self.byte_offset,
            "line_number": self.line_number,
        }


class ProjectionRevoked(ProjectionError):
    """The synthetic projection authorization is not enabled."""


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


def sha256_file_prefix(path: Path, length: int) -> str:
    digest = hashlib.sha256()
    remaining = max(0, length)
    with path.open("rb") as handle:
        while remaining:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ProjectionFailure(
                    "SOURCE_TRUNCATED",
                    "source ended before the consumed prefix boundary",
                )
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def projected_fingerprint(record: dict[str, Any]) -> str:
    """Hash semantic event content while ignoring collection time."""
    return sha256_json(
        {
            key: value
            for key, value in record.items()
            if key not in {"projected_at", "source_physical_line_number"}
        }
    )


def _fsync_directory(path: Path) -> None:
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


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        _fsync_directory(path.parent)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def append_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = b"".join(canonical_json(record) + b"\n" for record in records)
    if not payload:
        return
    with path.open("ab") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_directory(path.parent)


def parse_clock(clock: str | None) -> datetime:
    if clock is None:
        return datetime.now(timezone.utc)
    try:
        value = datetime.fromisoformat(clock.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("--clock must be a valid ISO-8601 timestamp") from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("--clock must include an explicit timezone")
    return value.astimezone(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _safe_token(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise ProjectionFailure(
            "INVALID_TYPE", f"{field_name} must be a string"
        )
    token = value.strip()
    if (
        not token
        or len(token) > 256
        or (token != "*" and not TOKEN_RE.fullmatch(token))
    ):
        raise ProjectionFailure(
            "INVALID_TOKEN", f"{field_name} is not a safe stable token"
        )
    if CANARY_RE.search(token):
        raise ProjectionFailure(
            "CANARY_IN_ALLOWED_FIELD",
            f"{field_name} contains a prohibited canary marker",
        )
    return token


def _safe_token_or_none(value: Any, field_name: str) -> str | None:
    if value in (None, ""):
        return None
    return _safe_token(value, field_name)


def normalize_time(value: Any, field_name: str) -> dict[str, Any] | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ProjectionFailure(
            "INVALID_TIMESTAMP_TYPE", f"{field_name} must be an ISO-8601 string"
        )
    raw = value
    text = value.strip()
    if not text or len(text) > 64:
        raise ProjectionFailure(
            "INVALID_TIMESTAMP", f"{field_name} is not a bounded timestamp"
        )
    if CANARY_RE.search(text):
        raise ProjectionFailure(
            "CANARY_IN_ALLOWED_FIELD",
            f"{field_name} contains a prohibited canary marker",
        )
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ProjectionFailure(
            "INVALID_TIMESTAMP", f"{field_name} is not valid ISO-8601"
        ) from exc
    offset = parsed.utcoffset()
    if parsed.tzinfo is None or offset is None:
        raise ProjectionFailure(
            "TIMEZONE_MISSING", f"{field_name} must include a timezone"
        )
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    source_offset = f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}"
    return {
        "utc": iso_utc(parsed),
        "raw": raw,
        "source_offset": source_offset,
    }


def _validate_schema_subset(
    value: Any,
    schema: dict[str, Any],
    *,
    path: str = "$",
) -> None:
    """Validate the JSON-Schema subset used by the frozen projection schema."""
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
            raise ProjectionFailure(
                "PROJECTION_SCHEMA_FAILED",
                f"{path} does not match type {allowed_types}",
            )
    if "enum" in schema and value not in schema["enum"]:
        raise ProjectionFailure(
            "PROJECTION_SCHEMA_FAILED", f"{path} is outside the controlled enum"
        )
    if isinstance(value, dict):
        required = schema.get("required") or []
        missing = [name for name in required if name not in value]
        if missing:
            raise ProjectionFailure(
                "PROJECTION_SCHEMA_FAILED",
                f"{path} is missing required properties: {', '.join(missing)}",
            )
        properties = schema.get("properties") or {}
        additional = schema.get("additionalProperties", True)
        for name, item in value.items():
            if name in properties:
                _validate_schema_subset(
                    item, properties[name], path=f"{path}.{name}"
                )
            elif additional is False:
                raise ProjectionFailure(
                    "PROJECTION_SCHEMA_FAILED",
                    f"{path} contains an unapproved property: {name}",
                )
    if isinstance(value, list):
        if "minItems" in schema and len(value) < int(schema["minItems"]):
            raise ProjectionFailure(
                "PROJECTION_SCHEMA_FAILED", f"{path} has too few items"
            )
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate_schema_subset(
                    item, item_schema, path=f"{path}[{index}]"
                )
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ProjectionFailure(
                "PROJECTION_SCHEMA_FAILED", f"{path} is below the minimum"
            )
    if isinstance(value, str):
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            raise ProjectionFailure(
                "PROJECTION_SCHEMA_FAILED", f"{path} is too long"
            )


def load_contract(
    schema_path: Path, allowlist_path: Path
) -> tuple[dict[str, Any], dict[str, Any]]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    allowlist = json.loads(allowlist_path.read_text(encoding="utf-8"))
    if not isinstance(schema, dict) or not isinstance(allowlist, dict):
        raise ValueError("projection schema and allowlist must be JSON objects")
    if schema.get("$id") != PROJECTION_SCHEMA:
        raise ValueError("unexpected projection schema identifier")
    if allowlist.get("schema_version") != "uos.owner_projection_allowlist.v1":
        raise ValueError("unexpected allowlist schema version")
    if allowlist.get("projection_version") != PROJECTOR_VERSION:
        raise ValueError("allowlist projection version does not match projector")
    allowed_fields = allowlist.get("allowed_fields")
    if not isinstance(allowed_fields, dict) or not allowed_fields:
        raise ValueError("allowlist.allowed_fields must be a non-empty object")
    metadata_schema = (
        schema.get("properties", {}).get("metadata", {})
        if isinstance(schema.get("properties"), dict)
        else {}
    )
    schema_fields = set((metadata_schema.get("properties") or {}).keys())
    if schema_fields != set(allowed_fields):
        raise ValueError("allowlist and projection schema field sets differ")
    return schema, allowlist


def _project_value(
    raw: dict[str, Any],
    field_name: str,
    field_spec: dict[str, Any],
) -> tuple[Any, list[str], list[str]]:
    unknown_codes: list[str] = []
    quality_flags: list[str] = []
    if field_name not in raw or raw[field_name] in (None, ""):
        unknown_codes.append(f"MISSING_{field_name.upper()}")
        return None, unknown_codes, quality_flags
    value = raw[field_name]
    value_type = field_spec.get("type")
    if value_type == "time":
        normalized = normalize_time(value, field_name)
        return normalized, unknown_codes, quality_flags
    if value_type == "token":
        token = _safe_token(value, field_name)
        allowed = field_spec.get("enum")
        if allowed is not None and token not in allowed:
            raise ProjectionFailure(
                "INVALID_ENUM", f"{field_name} is outside the controlled enum"
            )
        allowed_ids = field_spec.get("items_enum")
        if allowed_ids is not None and token not in allowed_ids:
            raise ProjectionFailure(
                "UNAPPROVED_SOURCE_ID",
                f"{field_name} is outside the approved source registry scope",
            )
        return token, unknown_codes, quality_flags
    if value_type == "token_list":
        if not isinstance(value, list) or len(value) > 128:
            raise ProjectionFailure(
                "INVALID_TYPE", f"{field_name} must be a bounded token list"
            )
        tokens: list[str] = []
        for item in value:
            token = _safe_token(item, field_name)
            allowed_ids = field_spec.get("items_enum")
            if allowed_ids is not None and token not in allowed_ids:
                raise ProjectionFailure(
                    "UNAPPROVED_SOURCE_ID",
                    f"{field_name} contains a source ID outside the approved scope",
                )
            if token not in tokens:
                tokens.append(token)
        return tokens, unknown_codes, quality_flags
    if value_type == "boolean":
        if not isinstance(value, bool):
            raise ProjectionFailure(
                "INVALID_TYPE", f"{field_name} must be a boolean"
            )
        return value, unknown_codes, quality_flags
    if value_type == "integer":
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < int(field_spec.get("minimum", 0))
        ):
            raise ProjectionFailure(
                "INVALID_COUNT", f"{field_name} must be a non-negative integer"
            )
        return value, unknown_codes, quality_flags
    raise ProjectionFailure(
        "ALLOWLIST_TYPE_INVALID",
        f"{field_name} has an unsupported allowlist type",
    )


def _source_event_time(
    metadata: dict[str, Any], kind: str | None
) -> tuple[dict[str, Any] | None, list[str], list[str]]:
    unknowns: list[str] = []
    flags: list[str] = []
    candidates = (
        ("finished_at", "started_at")
        if kind == "finish"
        else ("started_at", "finished_at", "last_success_at")
    )
    for field_name in candidates:
        value = metadata.get(field_name)
        if isinstance(value, dict):
            return {
                "utc": value["utc"],
                "raw": value["raw"],
                "source_offset": value["source_offset"],
                "source_field": field_name,
            }, unknowns, flags
    unknowns.append("SOURCE_EVENT_TIME_MISSING")
    flags.append("SOURCE_EVENT_TIME_UNKNOWN")
    return None, unknowns, flags


def project_record(
    raw: dict[str, Any],
    *,
    allowlist: dict[str, Any],
    schema: dict[str, Any],
    physical_line_number: int,
    source_relative_path: str,
    projected_at: str,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ProjectionFailure("NON_OBJECT_RECORD", "record must be an object")
    allowed_fields = allowlist["allowed_fields"]
    metadata: dict[str, Any] = {}
    projected_fields: list[str] = []
    unknowns: list[str] = []
    quality_flags: list[str] = ["OWNER_PROJECTED"]
    forbidden_present = False
    unknown_field_count = 0
    provenance_controls = {"record_id", "source_revision"}
    excluded_prefixes = tuple(allowlist.get("excluded_prefixes") or [])
    excluded_fields = set(allowlist.get("excluded_fields") or [])

    for field_name, field_spec in allowed_fields.items():
        value, field_unknowns, field_flags = _project_value(
            raw, field_name, field_spec
        )
        metadata[field_name] = value
        unknowns.extend(field_unknowns)
        quality_flags.extend(field_flags)
        if value is not None:
            projected_fields.append(field_name)

    for name in raw:
        if name in allowed_fields or name in provenance_controls:
            continue
        if name in excluded_fields or any(name.startswith(prefix) for prefix in excluded_prefixes):
            forbidden_present = True
        else:
            unknown_field_count += 1
    if forbidden_present:
        quality_flags.append("EXCLUDED_PRIVATE_FIELDS_PRESENT")
    if unknown_field_count:
        quality_flags.append("UNRECOGNIZED_FIELDS_EXCLUDED")

    run_id = metadata.get("run_id")
    if not run_id:
        raise ProjectionFailure(
            "MISSING_REQUIRED_RUN_ID", "run_id is required for a stable owner record"
        )

    source_record_id = _safe_token_or_none(
        raw.get("record_id"), "record_id"
    )
    if source_record_id is None:
        seed = f"{source_relative_path}|{physical_line_number}|{run_id}|{metadata.get('kind') or 'UNKNOWN'}"
        source_record_id = f"projected-record-{sha256_bytes(seed.encode('utf-8'))[:24]}"
        quality_flags.append("SOURCE_RECORD_ID_DERIVED_FROM_STREAM_POSITION")
        unknowns.append("SOURCE_RECORD_ID_NOT_PRESENT")

    source_revision = _safe_token_or_none(
        raw.get("source_revision"), "source_revision"
    )
    if source_revision is None:
        unknowns.append("SOURCE_REVISION_NOT_PRESENT")
        quality_flags.append("SOURCE_REVISION_UNAVAILABLE")

    source_event_time, time_unknowns, time_flags = _source_event_time(
        metadata, metadata.get("kind")
    )
    unknowns.extend(time_unknowns)
    quality_flags.extend(time_flags)
    completeness = "PARTIAL" if unknowns else "COMPLETE"
    if completeness == "PARTIAL":
        quality_flags.append("PARTIAL_METADATA_COMPLETENESS")

    metadata_digest = sha256_json(metadata)
    identity = {
        "owner": allowlist["owner"],
        "source_stream": allowlist["source_stream"],
        "source_record_id": source_record_id,
        "source_revision": (
            {"kind": "SOURCE", "value": source_revision}
            if source_revision is not None
            else {"kind": "DERIVED", "value": metadata_digest}
        ),
        "metadata_digest": metadata_digest,
    }
    projection_event_id = "projev_" + sha256_json(identity)[:40]
    event = {
        "schema": PROJECTION_SCHEMA,
        "owner": allowlist["owner"],
        "source_stream": allowlist["source_stream"],
        "source_record_id": source_record_id,
        "source_revision": source_revision,
        "projection_event_id": projection_event_id,
        "projection_version": PROJECTOR_VERSION,
        "projected_at": projected_at,
        "source_event_time": source_event_time,
        "metadata": metadata,
        "projected_fields": sorted(set(projected_fields)),
        "completeness": completeness,
        "unknowns": sorted(set(unknowns)),
        "quality_flags": sorted(set(quality_flags)),
        "metadata_digest": metadata_digest,
        "source_physical_line_number": physical_line_number,
    }
    _validate_schema_subset(event, schema)
    return event


def _parse_jsonl_prefix(
    raw: bytes,
    *,
    base_offset: int,
    base_line_number: int,
) -> tuple[
    list[tuple[dict[str, Any], bytes, int, int]],
    int,
    ProjectionFailure | None,
]:
    records: list[tuple[dict[str, Any], bytes, int, int]] = []
    consumed = 0
    line_number = base_line_number
    for raw_line in raw.splitlines(keepends=True):
        line_number += 1
        line_offset = base_offset + consumed
        if not raw_line.endswith(b"\n"):
            return records, consumed, ProjectionFailure(
                "INCOMPLETE_JSONL_TAIL",
                "source ends with an incomplete JSONL record",
                byte_offset=line_offset,
                line_number=line_number,
            )
        consumed += len(raw_line)
        if len(raw_line) > MAX_LINE_BYTES:
            return records, consumed - len(raw_line), ProjectionFailure(
                "RECORD_TOO_LARGE",
                "source record exceeds the 1 MiB bounded line limit",
                byte_offset=line_offset,
                line_number=line_number,
            )
        content = raw_line.rstrip(b"\r\n")
        if not content.strip():
            continue
        try:
            value = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return records, consumed - len(raw_line), ProjectionFailure(
                "INVALID_JSONL_RECORD",
                "source record is not valid UTF-8 JSON",
                byte_offset=line_offset,
                line_number=line_number,
            )
        if not isinstance(value, dict):
            return records, consumed - len(raw_line), ProjectionFailure(
                "NON_OBJECT_JSONL_RECORD",
                "source JSONL record is not an object",
                byte_offset=line_offset,
                line_number=line_number,
            )
        records.append((value, content, line_number, line_offset))
    return records, consumed, None


def _line_after_consumed(
    base_line_number: int, raw: bytes, consumed_bytes: int
) -> int:
    return base_line_number + raw[: max(0, consumed_bytes)].count(b"\n")


def _read_projected_stream(
    path: Path,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if not path.exists():
        return [], {}
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise ProjectionFailure(
            "PROJECTED_STREAM_INCOMPLETE",
            "projected stream has an incomplete trailing line",
        )
    records: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProjectionFailure(
                "PROJECTED_STREAM_INVALID",
                f"projected stream line {line_number} is invalid",
            ) from exc
        if not isinstance(value, dict):
            raise ProjectionFailure(
                "PROJECTED_STREAM_INVALID",
                f"projected stream line {line_number} is not an object",
            )
        event_id = value.get("projection_event_id")
        if not isinstance(event_id, str) or not event_id:
            raise ProjectionFailure(
                "PROJECTED_STREAM_INVALID",
                "projected stream record has no projection_event_id",
            )
        fingerprint = projected_fingerprint(value)
        prior = index.get(event_id)
        if prior and prior["fingerprint"] != fingerprint:
            raise ProjectionFailure(
                "PROJECTED_STREAM_CONFLICT",
                "projected stream contains conflicting records for one event ID",
            )
        index[event_id] = {"fingerprint": fingerprint, "record": value}
        records.append(value)
    return records, index


def recover_incomplete_projected_tail(
    stream_path: Path, recovery_path: Path, recovered_at: str
) -> dict[str, Any] | None:
    if not stream_path.exists():
        return None
    raw = stream_path.read_bytes()
    if not raw or raw.endswith(b"\n"):
        return None
    cutoff = raw.rfind(b"\n") + 1
    discarded = len(raw) - cutoff
    with stream_path.open("r+b") as handle:
        handle.truncate(cutoff)
        handle.flush()
        os.fsync(handle.fileno())
    event = {
        "schema": "uos.owner_projection_recovery.v1",
        "recovered_at": recovered_at,
        "discarded_incomplete_bytes": discarded,
        "retained_complete_bytes": cutoff,
    }
    event["recovery_id"] = "prec_" + sha256_json(event)[:24]
    append_jsonl(recovery_path, [event])
    return event


@contextlib.contextmanager
def writer_lock(path: Path):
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
                raise ProjectionError(
                    f"another projector writer holds {path}"
                ) from exc
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ProjectionError(
                    f"another projector writer holds {path}"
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


def _load_cursor(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": PROJECTION_CURSOR_SCHEMA,
            "updated_at": None,
            "streams": {},
        }
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(value, dict)
        or value.get("schema_version") != PROJECTION_CURSOR_SCHEMA
        or not isinstance(value.get("streams"), dict)
    ):
        raise ProjectionError("source cursor has an invalid shape")
    return value


def _record_at_offset(path: Path, offset: int) -> tuple[bytes, int] | None:
    if offset < 0:
        raise ProjectionFailure("CURSOR_NEGATIVE", "cursor offset is negative")
    size = path.stat().st_size
    if offset > size:
        raise ProjectionFailure(
            "SOURCE_TRUNCATED",
            "source is shorter than the consumed cursor",
            byte_offset=offset,
        )
    if offset == 0:
        return None
    window = min(offset, MAX_LINE_BYTES)
    start = offset - window
    with path.open("rb") as handle:
        handle.seek(start)
        chunk = handle.read(window)
    line_offset = start
    for raw_line in chunk.splitlines(keepends=True):
        content = raw_line.rstrip(b"\r\n")
        if content.strip() and line_offset + len(raw_line) <= offset:
            if line_offset + len(raw_line) == offset:
                return content, line_offset
        line_offset += len(raw_line)
    raise ProjectionFailure(
        "CURSOR_ANCHOR_NOT_FOUND",
        "cannot verify the last projected source anchor",
        byte_offset=offset,
    )


def _verify_anchor(
    path: Path, consumed_offset: int, state: dict[str, Any]
) -> ProjectionFailure | None:
    if consumed_offset <= 0:
        return None
    anchor = state.get("last_record_anchor")
    if anchor is None and state.get("boundary_kind") == "EMPTY":
        return None
    if not isinstance(anchor, dict):
        return ProjectionFailure(
            "CURSOR_ANCHOR_MISSING",
            "nonzero cursor has no retained record anchor",
            byte_offset=consumed_offset,
        )
    try:
        anchor_offset = int(anchor["byte_offset"])
        expected_hash = str(anchor["sha256"])
    except (KeyError, TypeError, ValueError):
        return ProjectionFailure(
            "CURSOR_ANCHOR_INVALID",
            "retained cursor anchor is malformed",
            byte_offset=consumed_offset,
        )
    if anchor_offset < 0 or anchor_offset >= path.stat().st_size:
        return ProjectionFailure(
            "CURSOR_ANCHOR_MOVED",
            "retained cursor anchor no longer points to its source record",
            byte_offset=anchor_offset,
        )
    with path.open("rb") as handle:
        handle.seek(anchor_offset)
        raw_line = handle.readline(MAX_LINE_BYTES + 1)
    if (
        not raw_line
        or not raw_line.endswith(b"\n")
        or len(raw_line) > MAX_LINE_BYTES
    ):
        return ProjectionFailure(
            "CURSOR_ANCHOR_MOVED",
            "retained cursor anchor is not a complete bounded source record",
            byte_offset=anchor_offset,
        )
    content = raw_line.rstrip(b"\r\n")
    if not content.strip():
        return ProjectionFailure(
            "CURSOR_ANCHOR_MOVED",
            "retained cursor anchor points to a blank record",
            byte_offset=anchor_offset,
        )
    if sha256_bytes(content) != expected_hash:
        return ProjectionFailure(
            "CURSOR_ANCHOR_HASH_MISMATCH",
            "retained source record changed after projection",
            byte_offset=anchor_offset,
        )
    return None


def project_file(
    *,
    source_root: Path,
    source_relative_path: str,
    projected_dir: Path,
    cursor_path: Path,
    manifest_path: Path,
    evidence_dir: Path,
    schema_path: Path,
    allowlist_path: Path,
    clock: str | None = None,
) -> tuple[int, dict[str, Any]]:
    source_root = source_root.resolve()
    projected_dir = projected_dir.resolve()
    cursor_path = cursor_path.resolve()
    manifest_path = manifest_path.resolve()
    if manifest_path.is_relative_to(projected_dir):
        raise ProjectionError(
            "owner projection manifest must be outside the consumer-visible projected root"
        )
    if cursor_path.is_relative_to(projected_dir):
        raise ProjectionError(
            "owner projection cursor must be outside the consumer-visible projected root"
        )
    projected_stream_path = projected_dir / "observation_runs.projected.jsonl"
    descriptor_path = projected_dir / "projected_stream.descriptor.json"
    recovery_path = evidence_dir / "owner-projection-recovery.jsonl"
    projected_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    projected_marker = projected_dir / SYNTHETIC_MARKER
    if not projected_marker.exists():
        projected_marker.write_text(
            "SYNTHETIC_OWNER_PROJECTED_STREAM\n", encoding="utf-8"
        )
    lock_path = projected_dir / ".owner-projector.lock"
    projected_at = iso_utc(parse_clock(clock))
    schema, allowlist = load_contract(schema_path, allowlist_path)
    schema_hash = sha256_file(schema_path)
    allowlist_hash = sha256_file(allowlist_path)
    authorization = allowlist.get("authorization") or {}
    if authorization.get("status") != "SYNTHETIC_ONLY_ENABLED":
        manifest = {
            "schema": PROJECTION_MANIFEST_SCHEMA,
            "projector_version": PROJECTOR_VERSION,
            "projected_at": projected_at,
            "owner": allowlist.get("owner"),
            "source_stream": allowlist.get("source_stream"),
            "projection_version": PROJECTOR_VERSION,
            "authorization_state": authorization,
            "completeness": "REVOKED",
            "failure": {
                "code": "PROJECTION_REVOKED",
                "message": "synthetic projection authorization is disabled",
            },
            "source_read": False,
            "projected_stream_sha256": (
                sha256_file(projected_stream_path)
                if projected_stream_path.exists()
                else None
            ),
            "schema_sha256": schema_hash,
            "allowlist_sha256": allowlist_hash,
        }
        atomic_write_json(manifest_path, manifest)
        return 3, manifest

    if not (source_root / SYNTHETIC_MARKER).is_file():
        raise ProjectionError(
            f"synthetic-only marker missing: {source_root / SYNTHETIC_MARKER}"
        )
    relative = Path(source_relative_path)
    if relative.is_absolute():
        raise ProjectionError("source path must be relative to source_root")
    source_path = (source_root / relative).resolve()
    try:
        source_path.relative_to(source_root)
    except ValueError as exc:
        raise ProjectionError("source path escapes source_root") from exc

    with writer_lock(lock_path):
        recover_incomplete_projected_tail(
            projected_stream_path, recovery_path, projected_at
        )
        _, projected_index = _read_projected_stream(projected_stream_path)
        cursor = _load_cursor(cursor_path)
        state = cursor["streams"].get(allowlist["source_stream"], {})
        prior_offset = int(state.get("last_byte_offset") or 0)
        identity = sha256_bytes(
            (
                f"{allowlist['owner']}|{allowlist['source_stream']}|"
                f"{relative.as_posix()}"
            ).encode("utf-8")
        )
        prior_identity = state.get("source_file_identity")
        failure: ProjectionFailure | None = None
        to_append: list[dict[str, Any]] = []
        records_read = 0
        records_appended = 0
        duplicates_skipped = 0
        source_size = source_path.stat().st_size if source_path.exists() else 0

        if not source_path.exists():
            failure = ProjectionFailure(
                "SOURCE_MISSING", "synthetic owner source is missing"
            )
            raw_tail = b""
        elif prior_identity and prior_identity != identity:
            failure = ProjectionFailure(
                "SOURCE_IDENTITY_MISMATCH",
                "source identity differs from the frozen cursor",
            )
            raw_tail = b""
        elif prior_offset > source_size:
            failure = ProjectionFailure(
                "SOURCE_TRUNCATED",
                "source is shorter than the consumed cursor",
                byte_offset=prior_offset,
            )
            raw_tail = b""
        else:
            expected_prefix = state.get("consumed_prefix_sha256")
            if expected_prefix:
                actual_prefix = sha256_file_prefix(source_path, prior_offset)
                if actual_prefix != expected_prefix:
                    failure = ProjectionFailure(
                        "CURSOR_PREFIX_HASH_MISMATCH",
                        "the consumed source prefix changed after projection",
                        byte_offset=prior_offset,
                    )
            if failure is None:
                failure = _verify_anchor(source_path, prior_offset, state)
            raw_tail = b""
        if failure is None:
            with source_path.open("rb") as handle:
                handle.seek(prior_offset)
                raw_tail = handle.read()
            parsed, consumed, parse_failure = _parse_jsonl_prefix(
                raw_tail,
                base_offset=prior_offset,
                base_line_number=int(
                    state.get("last_consumed_line_number") or 0
                ),
            )
            failure = parse_failure
            usable_offset = prior_offset
            for raw_record, raw_line, line_number, byte_offset in parsed:
                records_read += 1
                try:
                    projected = project_record(
                        raw_record,
                        allowlist=allowlist,
                        schema=schema,
                        physical_line_number=line_number,
                        source_relative_path=relative.as_posix(),
                        projected_at=projected_at,
                    )
                except ProjectionFailure as exc:
                    exc.byte_offset = byte_offset
                    exc.line_number = line_number
                    failure = exc
                    break
                usable_offset = byte_offset + len(raw_line) + (
                    1 if raw_line else 0
                )
                event_id = projected["projection_event_id"]
                fingerprint = projected_fingerprint(projected)
                prior = projected_index.get(event_id)
                if prior:
                    if prior["fingerprint"] != fingerprint:
                        failure = ProjectionFailure(
                            "PROJECTION_REVISION_CONFLICT",
                            "one projected identity produced conflicting content",
                            byte_offset=byte_offset,
                            line_number=line_number,
                        )
                        break
                    duplicates_skipped += 1
                    continue
                projected_index[event_id] = {
                    "fingerprint": fingerprint,
                    "record": projected,
                }
                to_append.append(projected)
                records_appended += 1
            if failure is not None and to_append:
                new_offset = failure.byte_offset if failure.byte_offset is not None else usable_offset
            elif failure is not None:
                new_offset = (
                    failure.byte_offset
                    if failure.byte_offset is not None
                    else prior_offset
                )
            else:
                new_offset = prior_offset + consumed
            new_offset = max(prior_offset, min(new_offset, source_size))
            new_line_number = _line_after_consumed(
                int(state.get("last_consumed_line_number") or 0),
                raw_tail,
                new_offset - prior_offset,
            )
            anchor = state.get("last_record_anchor")
            if new_offset > prior_offset and parsed:
                last_valid: tuple[bytes, int, int] | None = None
                for _, raw_line, line_number, byte_offset in parsed:
                    if byte_offset + len(raw_line) <= new_offset:
                        last_valid = (raw_line, line_number, byte_offset)
                    else:
                        break
                if last_valid is not None:
                    raw_line, line_number, byte_offset = last_valid
                    anchor = {
                        "byte_offset": byte_offset,
                        "line_number": line_number,
                        "sha256": sha256_bytes(raw_line),
                    }
            append_jsonl(projected_stream_path, to_append)
            state = {
                "owner": allowlist["owner"],
                "source_stream": allowlist["source_stream"],
                "source_locator": relative.as_posix(),
                "source_file_identity": identity,
                "projection_version": PROJECTOR_VERSION,
                "last_byte_offset": new_offset,
                "last_consumed_line_number": new_line_number,
                "last_record_anchor": anchor,
                "boundary_kind": "RECORD" if anchor else "EMPTY",
                "consumed_prefix_sha256": (
                    sha256_file_prefix(source_path, new_offset)
                    if new_offset > 0
                    else sha256_bytes(b"")
                ),
                "last_projection_at": projected_at,
                "last_successful_projection": (
                    state.get("last_successful_projection")
                    if failure
                    else projected_at
                ),
                "failure_state": failure.as_dict() if failure else None,
            }
            cursor["streams"][allowlist["source_stream"]] = state
            cursor["updated_at"] = projected_at
            cursor["streams"] = dict(sorted(cursor["streams"].items()))
            atomic_write_json(cursor_path, cursor)

        projected_records, _ = _read_projected_stream(projected_stream_path)
        by_completeness: dict[str, int] = {}
        by_quality_flag: dict[str, int] = {}
        for record in projected_records:
            completeness_value = str(record.get("completeness") or "UNKNOWN")
            by_completeness[completeness_value] = (
                by_completeness.get(completeness_value, 0) + 1
            )
            for flag in record.get("quality_flags") or []:
                by_quality_flag[flag] = by_quality_flag.get(flag, 0) + 1
        manifest = {
            "schema": PROJECTION_MANIFEST_SCHEMA,
            "projector_version": PROJECTOR_VERSION,
            "projected_at": projected_at,
            "owner": allowlist["owner"],
            "source_stream": allowlist["source_stream"],
            "projection_version": PROJECTOR_VERSION,
            "projection_schema": PROJECTION_SCHEMA,
            "authorization_state": authorization,
            "source_read": source_path.exists(),
            "source_locator": relative.as_posix(),
            "source_file_sha256": (
                sha256_file(source_path) if source_path.exists() else None
            ),
            "source_file_size": source_size,
            "consumed_boundary": {
                "byte_offset": int(state.get("last_byte_offset") or 0),
                "line_number": int(
                    state.get("last_consumed_line_number") or 0
                ),
                "last_record_anchor": state.get("last_record_anchor"),
            },
            "records_read_this_run": records_read,
            "records_appended_this_run": records_appended,
            "duplicates_skipped_this_run": duplicates_skipped,
            "projected_event_count": len(projected_records),
            "projected_stream_sha256": sha256_file(projected_stream_path)
            if projected_stream_path.exists()
            else None,
            "projection_cursor_path": cursor_path.relative_to(
                manifest_path.parent
            ).as_posix(),
            "projection_cursor_base": "manifest_directory",
            "projection_cursor_sha256": sha256_file(cursor_path)
            if cursor_path.exists()
            else None,
            "schema_sha256": schema_hash,
            "allowlist_sha256": allowlist_hash,
            "projected_fields": sorted(allowlist["allowed_fields"].keys()),
            "excluded_paths": list(allowlist.get("excluded_fields") or [])
            + [f"{prefix}*" for prefix in allowlist.get("excluded_prefixes") or []],
            "completeness": "PARTIAL" if failure else "COMPLETE",
            "failure": failure.as_dict() if failure else None,
            "by_completeness": dict(sorted(by_completeness.items())),
            "by_quality_flag": dict(sorted(by_quality_flag.items())),
            "known_limitations": [
                "Synthetic fixtures only; no real University OS store was read.",
                "Process separation is not OS-level security isolation.",
                "The projector may read excluded fields for this synthetic test; it does not emit them.",
                "The projected stream is metadata-only, not semantic or Ground Truth data.",
            ],
        }
        atomic_write_json(manifest_path, manifest)
        descriptor = {
            "schema": PROJECTED_STREAM_DESCRIPTOR_SCHEMA,
            "owner": allowlist["owner"],
            "source_stream": allowlist["source_stream"],
            "projected_stream": projected_stream_path.name,
            "projected_stream_sha256": manifest["projected_stream_sha256"],
            "projected_event_count": len(projected_records),
            "projection_schema": PROJECTION_SCHEMA,
            "projection_version": PROJECTOR_VERSION,
            "schema_sha256": schema_hash,
            "allowlist_sha256": allowlist_hash,
            "completeness": manifest["completeness"],
            "generated_at": projected_at,
        }
        atomic_write_json(descriptor_path, descriptor)
        return (2 if failure else 0), manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument(
        "--source-relative-path",
        default="observation_runs.jsonl",
    )
    parser.add_argument("--projected-dir", type=Path, required=True)
    parser.add_argument("--cursor-path", type=Path, required=True)
    parser.add_argument("--manifest-path", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument(
        "--schema",
        type=Path,
        default=Path(__file__).with_name("projection_schema.json"),
    )
    parser.add_argument(
        "--allowlist",
        type=Path,
        default=Path(__file__).with_name("allowlist.json"),
    )
    parser.add_argument("--clock", default=None)
    args = parser.parse_args(argv)
    try:
        exit_code, manifest = project_file(
            source_root=args.source_root,
            source_relative_path=args.source_relative_path,
            projected_dir=args.projected_dir,
            cursor_path=args.cursor_path,
            manifest_path=args.manifest_path,
            evidence_dir=args.evidence_dir,
            schema_path=args.schema,
            allowlist_path=args.allowlist,
            clock=args.clock,
        )
        print(
            json.dumps(
                {
                    "status": manifest.get("completeness"),
                    "projected_event_count": manifest.get("projected_event_count"),
                    "records_appended_this_run": manifest.get(
                        "records_appended_this_run"
                    ),
                    "failure": manifest.get("failure"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return exit_code
    except (OSError, ValueError, json.JSONDecodeError, ProjectionError) as exc:
        print(
            f"projector error: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
