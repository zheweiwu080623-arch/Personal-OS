"""Bounded, one-way tablet synchronization into University OS.

The tablet is only a source.  This module discovers an explicitly registered
device reference, snapshots a configured shared-storage root, transfers changed
regular files through a staging directory, verifies source and staged hashes,
and commits immutable content blobs before recording artifact versions.

It deliberately does not create a task database or change task completion.
Evidence and observations use the existing University OS stores; task mappings
can only create review candidates.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from . import config
from .device_adb import _run_command, detect_devices
from .evidence.model import Evidence
from .observations import ObservationStore
from .store import Collection, JsonlLog, now_iso, uid

SCHEMA = "tablet_sync.v1"
RUN_SCHEMA = "tablet_sync_run.v1"
ARTIFACT_SCHEMA = "tablet_sync_artifact.v1"
VERSION_SCHEMA = "tablet_sync_artifact_version.v1"
SNAPSHOT_SCHEMA = "tablet_sync_snapshot.v1"
SOURCE_SCHEMA = "tablet_sync_source.v1"

ADAPTER = "tablet-sync"
DEFAULT_INTERVAL_SEC = 900
DEFAULT_MAX_FILE_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_FILES = 200
DEFAULT_MAX_DEPTH = 4
DEFAULT_EXTENSIONS = (".pdf", ".docx", ".pptx", ".txt", ".md", ".png", ".jpg", ".jpeg")

RUNNING = "RUNNING"
SUCCESS = "SUCCESS"
PARTIAL = "PARTIAL"
FAILED = "FAILED"
UNAVAILABLE = "UNAVAILABLE"
UNAUTHORIZED = "UNAUTHORIZED"

_SOURCE_ID = re.compile(r"^[a-z0-9][a-z0-9._:-]{2,80}$")
_ALIAS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$")
_DEVICE_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def device_ref(serial: str) -> str:
    """Return the only device identifier persisted by this module."""
    raw = str(serial or "").strip()
    if not raw:
        raise ValueError("serial is required to derive device_id_ref")
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def source_template() -> dict:
    """A copyable source configuration with no guessed device or path."""
    return {
        "schema": SOURCE_SCHEMA,
        "source_id": "tablet:matepad:starnote",
        "device_alias": "matepad",
        "device_id_ref": "sha256:REPLACE_WITH_AUTHORIZED_DEVICE_REF",
        "remote_root": "/sdcard/Documents/StarNote",
        "local_target": str(pathlib.Path.home() / "PersonalOS" / "tablet_artifacts" / "matepad"),
        "enabled": False,
        "allowed_extensions": list(DEFAULT_EXTENSIONS),
        "adb_path": "",
        "max_file_bytes": DEFAULT_MAX_FILE_BYTES,
        "max_files": DEFAULT_MAX_FILES,
        "max_depth": DEFAULT_MAX_DEPTH,
        "poll_interval_sec": DEFAULT_INTERVAL_SEC,
        "last_successful_cursor": "",
        "task_mappings": [],
    }


def normalize_source_config(raw: dict, *, serial_override: str = "") -> dict:
    """Validate and normalize a source config before it enters the registry."""
    if not isinstance(raw, dict):
        raise ValueError("source config must be a JSON object")
    cfg = dict(source_template())
    cfg.update(raw)
    source_id = str(cfg.get("source_id") or "").strip()
    if not _SOURCE_ID.fullmatch(source_id):
        raise ValueError("source_id must match [a-z0-9][a-z0-9._:-]{2,80}")
    alias = str(cfg.get("device_alias") or "").strip()
    if not _ALIAS.fullmatch(alias):
        raise ValueError("device_alias must be 2-40 safe ASCII characters")

    ref = str(cfg.get("device_id_ref") or "").strip()
    if serial_override:
        ref = device_ref(serial_override)
    if not _DEVICE_REF.fullmatch(ref):
        raise ValueError("device_id_ref must be sha256:<64 lowercase hex>; pass --serial to derive it")
    cfg["device_id_ref"] = ref

    root = str(cfg.get("remote_root") or "").strip()
    if not _safe_remote_path(root):
        raise ValueError("remote_root must be an explicitly confirmed non-root Android shared-storage path")
    cfg["remote_root"] = root.rstrip("/")

    target = pathlib.Path(str(cfg.get("local_target") or "")).expanduser()
    if not str(target) or not target.is_absolute():
        raise ValueError("local_target must be an absolute local directory")
    resolved = target.resolve(strict=False)
    if resolved == pathlib.Path(resolved.anchor):
        raise ValueError("local_target cannot be a filesystem root")
    cfg["local_target"] = str(resolved)

    extensions = cfg.get("allowed_extensions")
    if not isinstance(extensions, list) or not extensions:
        raise ValueError("allowed_extensions must be a non-empty list")
    clean_ext = []
    for ext in extensions:
        value = str(ext or "").strip().lower()
        if not value.startswith(".") or "/" in value or "\\" in value or len(value) > 16:
            raise ValueError(f"unsafe extension: {ext!r}")
        if value not in clean_ext:
            clean_ext.append(value)
    cfg["allowed_extensions"] = clean_ext

    cfg["max_file_bytes"] = max(1, min(int(cfg.get("max_file_bytes") or DEFAULT_MAX_FILE_BYTES),
                                       1024 * 1024 * 1024))
    cfg["max_files"] = max(1, min(int(cfg.get("max_files") or DEFAULT_MAX_FILES), 1000))
    cfg["max_depth"] = max(0, min(int(cfg.get("max_depth") or DEFAULT_MAX_DEPTH), 8))
    cfg["poll_interval_sec"] = max(60, min(int(cfg.get("poll_interval_sec") or DEFAULT_INTERVAL_SEC),
                                          7 * 24 * 3600))
    cfg["enabled"] = bool(cfg.get("enabled"))
    cfg["adb_path"] = str(cfg.get("adb_path") or "").strip()
    mappings = cfg.get("task_mappings") or []
    if not isinstance(mappings, list):
        raise ValueError("task_mappings must be a list")
    clean_maps = []
    for row in mappings:
        if not isinstance(row, dict):
            raise ValueError("each task mapping must be an object")
        pattern = str(row.get("pattern") or "").strip()
        task_ref = str(row.get("task_ref") or "").strip()
        if not pattern or not task_ref:
            raise ValueError("task mappings require pattern and task_ref")
        confidence = float(row.get("confidence") or 0.0)
        if not 0.0 < confidence <= 1.0:
            raise ValueError("task mapping confidence must be in (0, 1]")
        clean_maps.append({
            "pattern": pattern,
            "task_ref": task_ref,
            "confidence": round(confidence, 3),
            "reason": str(row.get("reason") or "explicit source path mapping").strip(),
            "requires_confirmation": True,
        })
    cfg["task_mappings"] = clean_maps
    cfg["last_successful_cursor"] = str(cfg.get("last_successful_cursor") or "")
    cfg.pop("serial", None)
    return cfg


class TabletSync:
    def __init__(self, svc, *, runner=None):
        self.svc = svc
        self.base = pathlib.Path(getattr(svc, "data_dir", None) or config.data_dir())
        self.runner = runner.run if runner is not None and not callable(runner) else runner
        self.artifacts = Collection(self.base / "store" / "tablet_artifacts.json",
                                    id_field="artifact_id")
        self.versions = Collection(self.base / "store" / "tablet_artifact_versions.json",
                                   id_field="version_id")
        self.source_state = Collection(self.base / "store" / "tablet_source_state.json",
                                       id_field="source_id")
        self.runs = JsonlLog(self.base / "store" / "tablet_sync_runs.jsonl")
        self.observations = ObservationStore(self.base)
        self.snapshots_dir = self.base / "tablet_sync" / "snapshots"
        self.lock_path = self.base / "run" / "tablet-sync.lock"

    # ------------------------------------------------------------------ config
    def source_records(self, *, include_disabled: bool = True) -> list[dict]:
        rows = [r for r in self.svc.sources.all() if r.get("adapter") == ADAPTER]
        return rows if include_disabled else [r for r in rows if r.get("enabled")]

    def source_config(self, record: dict | None) -> dict:
        if not record:
            raise KeyError("tablet source not found")
        raw = dict(record.get("scope") or {})
        raw["source_id"] = record.get("id")
        raw["enabled"] = bool(record.get("enabled"))
        raw["last_successful_cursor"] = str(
            raw.get("last_successful_cursor") or record.get("cursor") or ""
        )
        return normalize_source_config(raw)

    def register_source(self, raw: dict, *, serial_override: str = "") -> dict:
        cfg = normalize_source_config(raw, serial_override=serial_override)
        scope = {
            "device_alias": cfg["device_alias"],
            "device_id_ref": cfg["device_id_ref"],
            "remote_root": cfg["remote_root"],
            "local_target": cfg["local_target"],
            "allowed_extensions": cfg["allowed_extensions"],
            "adb_path": cfg["adb_path"],
            "max_file_bytes": cfg["max_file_bytes"],
            "max_files": cfg["max_files"],
            "max_depth": cfg["max_depth"],
            "poll_interval_sec": cfg["poll_interval_sec"],
            "last_successful_cursor": cfg["last_successful_cursor"],
            "task_mappings": cfg["task_mappings"],
        }
        existing = self.svc.sources.get(cfg["source_id"])
        if existing:
            if not scope["last_successful_cursor"]:
                scope["last_successful_cursor"] = str(
                    (existing.get("scope") or {}).get("last_successful_cursor")
                    or existing.get("cursor")
                    or ""
                )
            rec = dict(existing)
            rec.update({
                "source_type": "DEVICE",
                "adapter": ADAPTER,
                "permissions": ["read"],
                "scope": scope,
                "location": f"ADB {cfg['remote_root']} -> {cfg['local_target']}",
                "enabled": cfg["enabled"],
                "status": "enabled" if cfg["enabled"] else "disabled",
                "device": f"device:{cfg['device_alias']}",
                "updated_at": now_iso(),
            })
            return self.svc.sources.col.put(rec)
        return self.svc.sources.register(
            cfg["source_id"],
            source_type="DEVICE",
            adapter=ADAPTER,
            scope=scope,
            permissions=["read"],
            enabled=cfg["enabled"],
            device=f"device:{cfg['device_alias']}",
            note="One-way tablet import; source files are never modified.",
            location=f"ADB {cfg['remote_root']} -> {cfg['local_target']}",
        )

    # --------------------------------------------------------------- discovery
    def _adb_path(self, cfg: dict | None = None) -> str:
        return str(
            (cfg or {}).get("adb_path")
            or os.environ.get("UNIVERSITY_OS_ADB")
            or config.path_setting("adb_path")
        ).strip()

    def _run(self, argv: list[str], *, timeout: float = 20.0) -> dict:
        return _run_command(argv, runner=self.runner, timeout=timeout)

    def _adb_shell(self, adb: str, serial: str, command: str, *, timeout: float = 20.0) -> dict:
        return self._run([adb, "-s", serial, "shell", command], timeout=timeout)

    def discover(self, *, adb_path: str = "") -> dict:
        adb = str(adb_path or self._adb_path()).strip()
        if not adb:
            return {
                "schema": "tablet_device_discovery.v1",
                "status": UNAVAILABLE,
                "code": "ADB_NOT_CONFIGURED",
                "reason": "ADB path is not configured",
                "devices": [],
                "checked_at": now_iso(),
            }
        probe = detect_devices(adb, runner=self.runner)
        if not probe.get("ok"):
            return {
                "schema": "tablet_device_discovery.v1",
                "status": UNAVAILABLE,
                "code": "ADB_UNAVAILABLE",
                "reason": str(probe.get("reason") or "adb devices failed"),
                "devices": [],
                "checked_at": now_iso(),
            }
        sources = self.source_records(include_disabled=False)
        aliases = {}
        records_by_ref = {}
        for rec in sources:
            try:
                cfg = self.source_config(rec)
            except ValueError:
                continue
            aliases.setdefault(cfg["device_id_ref"], []).append(cfg["device_alias"])
            records_by_ref.setdefault(cfg["device_id_ref"], rec)
        public = []
        authorized = []
        for row in probe.get("devices") or []:
            serial = str(row.get("serial") or "")
            ref = device_ref(serial) if serial else ""
            names = aliases.get(ref) or []
            item = {
                "device_alias": names[0] if names else "unrecognized-device",
                "authorized": bool(names),
                "state": str(row.get("state") or "unknown"),
            }
            if len(names) == 1 and item["state"] == "device":
                health = self._device_health(adb, serial, records_by_ref.get(ref))
                item.update(health)
                authorized.append(item)
            public.append(item)
        states = {row["state"] for row in public}
        if not public:
            status, code = UNAVAILABLE, "NO_DEVICE"
            reason = "no ADB device is attached"
        elif not authorized and "unauthorized" in states:
            status, code = UNAUTHORIZED, "DEVICE_UNAUTHORIZED"
            reason = "the attached device is unauthorized"
        elif not authorized and states.intersection({"offline", "disconnected"}):
            status, code = UNAVAILABLE, "DEVICE_OFFLINE"
            reason = "the attached device is offline"
        elif not authorized:
            status, code = UNAUTHORIZED, "NO_AUTHORIZED_DEVICE"
            reason = "no discovered device matches an enabled tablet source"
        elif len(authorized) > 1:
            status, code = FAILED, "DEVICE_AMBIGUOUS"
            reason = "more than one authorized device is attached"
        else:
            status, code, reason = SUCCESS, "", ""
        return {
            "schema": "tablet_device_discovery.v1",
            "status": status,
            "code": code,
            "reason": reason,
            "adb_version": self._adb_version(adb),
            "devices": public,
            "checked_at": now_iso(),
        }

    def _adb_version(self, adb: str) -> str:
        result = self._run([adb, "version"], timeout=10.0)
        if result.get("exit_code") != 0:
            return ""
        return str(result.get("stdout") or "").splitlines()[0].strip() if result.get("stdout") else ""

    def _device_health(self, adb: str, serial: str, record: dict | None) -> dict:
        root = ""
        if record:
            try:
                root = self.source_config(record)["remote_root"]
            except ValueError:
                pass
        release = self._adb_shell(adb, serial, "getprop ro.build.version.release")
        sdk = self._adb_shell(adb, serial, "getprop ro.build.version.sdk")
        readable = None
        if root:
            probe = self._adb_shell(adb, serial, f"test -d {_shquote(root)} && test -r {_shquote(root)}")
            readable = probe.get("exit_code") == 0
        android_version = str(release.get("stdout") or "").strip() if release.get("exit_code") == 0 else ""
        sdk_value = str(sdk.get("stdout") or "").strip() if sdk.get("exit_code") == 0 else ""
        compatible = bool(android_version and sdk_value and readable is not False)
        return {
            "android_version": android_version,
            "android_sdk": sdk_value,
            "shared_storage_readable": readable,
            "compatibility": "COMPATIBLE" if compatible else "UNKNOWN_OR_BLOCKED",
        }

    def _resolve_source_device(self, cfg: dict) -> dict:
        adb = self._adb_path(cfg)
        if not adb:
            return {"status": UNAVAILABLE, "code": "ADB_NOT_CONFIGURED",
                    "reason": "ADB path is not configured", "adb": ""}
        probe = detect_devices(adb, runner=self.runner)
        if not probe.get("ok"):
            return {"status": UNAVAILABLE, "code": "ADB_UNAVAILABLE",
                    "reason": str(probe.get("reason") or "adb devices failed"), "adb": adb}
        rows = probe.get("devices") or []
        matches = [row for row in rows
                   if str(row.get("serial") or "")
                   and device_ref(str(row["serial"])) == cfg["device_id_ref"]]
        if not rows:
            return {"status": UNAVAILABLE, "code": "NO_DEVICE",
                    "reason": "no ADB device is attached", "adb": adb}
        if not matches:
            if any(str(row.get("state")) == "unauthorized" for row in rows):
                return {"status": UNAUTHORIZED, "code": "DEVICE_UNAUTHORIZED",
                        "reason": "device is unauthorized", "adb": adb}
            return {"status": UNAUTHORIZED, "code": "NO_AUTHORIZED_DEVICE",
                    "reason": f"configured device {cfg['device_alias']} is not attached", "adb": adb}
        if len(matches) > 1:
            return {"status": FAILED, "code": "DEVICE_AMBIGUOUS",
                    "reason": "configured device reference matches multiple ADB rows", "adb": adb}
        row = matches[0]
        state = str(row.get("state") or "unknown")
        if state == "unauthorized":
            return {"status": UNAUTHORIZED, "code": "DEVICE_UNAUTHORIZED",
                    "reason": "device is unauthorized", "adb": adb, "serial": row["serial"]}
        if state != "device":
            return {"status": UNAVAILABLE, "code": "DEVICE_OFFLINE",
                    "reason": f"device state is {state}", "adb": adb, "serial": row["serial"]}
        health = self._device_health(adb, str(row["serial"]),
                                     {"id": cfg["source_id"], "scope": cfg})
        if health.get("shared_storage_readable") is False:
            return {"status": UNAVAILABLE, "code": "REMOTE_ROOT_UNREADABLE",
                    "reason": "configured shared-storage root is not readable",
                    "adb": adb, "serial": row["serial"], "health": health}
        return {"status": SUCCESS, "code": "", "reason": "",
                "adb": adb, "serial": row["serial"], "health": health}

    # ------------------------------------------------------------------ status
    def status(self, source_ids: list[str] | None = None) -> dict:
        selected = set(source_ids or [])
        records = [r for r in self.source_records() if not selected or r.get("id") in selected]
        runs = self._run_history(1000)
        sources = []
        all_artifacts = self.artifacts.all()
        for rec in records:
            sid = str(rec.get("id") or "")
            try:
                cfg = self.source_config(rec)
            except ValueError as exc:
                sources.append({
                    "source_id": sid,
                    "status": FAILED,
                    "error": str(exc),
                    "schema": SOURCE_SCHEMA,
                })
                continue
            source_runs = [row for row in runs if row.get("source_id") == sid]
            latest = source_runs[0] if source_runs else None
            arts = [row for row in all_artifacts if row.get("source_id") == sid]
            state = self.source_state.get(sid) or {}
            sources.append({
                "source_id": sid,
                "schema": SOURCE_SCHEMA,
                "device_alias": cfg["device_alias"],
                "device_id_ref": cfg["device_id_ref"],
                "remote_root": cfg["remote_root"],
                "local_target": cfg["local_target"],
                "enabled": bool(rec.get("enabled")),
                "allowed_extensions": cfg["allowed_extensions"],
                "last_successful_cursor": cfg["last_successful_cursor"],
                "active_snapshot_id": state.get("active_snapshot_id") or "",
                "poll_interval_sec": cfg["poll_interval_sec"],
                "poll_label": _poll_label(cfg["poll_interval_sec"]),
                "artifact_count": len(arts),
                "missing_artifact_count": sum(1 for row in arts if row.get("missing_at_source")),
                "version_count": sum(
                    1 for row in self.versions.all() if row.get("source_id") == sid
                ),
                "latest_run": latest,
                "last_success_at": latest.get("last_success_at") if latest else "",
                "next_run_at": state.get("next_run_at") or "",
                "status": latest.get("status") if latest else "NOT_RUN",
            })
        intervals = [row.get("poll_interval_sec") or DEFAULT_INTERVAL_SEC for row in sources]
        interval = min(intervals) if intervals else DEFAULT_INTERVAL_SEC
        enabled = [rec for rec in records if rec.get("enabled")]
        discovery = None
        if enabled:
            try:
                discovery = self.discover(adb_path=self._adb_path(self.source_config(enabled[0])))
            except (KeyError, ValueError) as exc:
                discovery = {
                    "schema": "tablet_device_discovery.v1",
                    "status": FAILED,
                    "code": "INVALID_SOURCE_CONFIG",
                    "reason": str(exc),
                    "devices": [],
                    "checked_at": now_iso(),
                }
        return {
            "schema": SCHEMA,
            "generated_at": now_iso(),
            "polling": {
                "mode": "polling",
                "interval_sec": interval,
                "label": _poll_label(interval),
                "real_time": False,
            },
            "device_discovery": discovery,
            "sources": sources,
            "contract": {
                "run_states": [RUNNING, SUCCESS, PARTIAL, FAILED, UNAVAILABLE, UNAUTHORIZED],
                "source_owned_by": "University OS SourceRegistry",
                "artifact_manifest": "tablet_artifacts.json + tablet_artifact_versions.json",
                "observation_authority": "source change only; never task completion",
            },
        }

    def artifact_detail(self, artifact_id: str) -> dict | None:
        artifact = self.artifacts.get(artifact_id)
        if not artifact:
            return None
        versions = [row for row in self.versions.all()
                    if row.get("artifact_id") == artifact_id]
        versions.sort(key=lambda row: str(row.get("imported_at") or ""), reverse=True)
        return {
            "schema": "tablet_sync_artifact_detail.v1",
            "artifact": artifact,
            "versions": versions,
            "trace": {
                "source_id": artifact.get("source_id"),
                "current_version_id": artifact.get("version_id"),
                "evidence_refs": artifact.get("evidence_refs") or [],
                "observation_refs": artifact.get("observation_refs") or [],
                "task_candidate_refs": artifact.get("task_candidate_refs") or [],
            },
        }

    # -------------------------------------------------------------------- sync
    def sync(self, source_ids: list[str] | None = None, *,
             trigger_type: str = "manual", next_run_at: str = "") -> dict:
        selected = set(source_ids or [])
        records = [r for r in self.source_records() if not selected or r.get("id") in selected]
        if selected:
            missing = selected - {str(row.get("id")) for row in records}
            if missing:
                return {
                    "schema": RUN_SCHEMA,
                    "run_id": "",
                    "status": UNAUTHORIZED,
                    "reason": "unknown tablet source: " + ", ".join(sorted(missing)),
                    "runs": [],
                    "started_at": now_iso(),
                    "finished_at": now_iso(),
                }
        if not records:
            return {
                "schema": RUN_SCHEMA,
                "run_id": "",
                "status": UNAVAILABLE,
                "reason": "no tablet sync source is registered",
                "runs": [],
                "started_at": now_iso(),
                "finished_at": now_iso(),
            }
        lock = self._acquire_lock()
        if lock is None:
            latest = self._run_history(1)
            return {
                "schema": RUN_SCHEMA,
                "run_id": str((latest[0] if latest else {}).get("run_id") or ""),
                "status": RUNNING,
                "reason": "another tablet sync run holds the single-instance lock",
                "runs": latest,
                "started_at": str((latest[0] if latest else {}).get("started_at") or now_iso()),
                "finished_at": now_iso(),
            }
        started = now_iso()
        try:
            results = [self._sync_source(rec, trigger_type=trigger_type,
                                         next_run_at=next_run_at) for rec in records]
        finally:
            self._release_lock(lock)
        statuses = [str(row.get("status") or "") for row in results]
        if all(s == SUCCESS for s in statuses):
            overall = SUCCESS
        elif any(s in (SUCCESS, PARTIAL) for s in statuses):
            overall = PARTIAL
        else:
            overall = statuses[0] if statuses and len(set(statuses)) == 1 else FAILED
        return {
            "schema": RUN_SCHEMA,
            "run_id": results[0].get("run_id") if len(results) == 1 else "",
            "status": overall,
            "started_at": started,
            "finished_at": now_iso(),
            "runs": results,
        }

    def _sync_source(self, record: dict, *, trigger_type: str, next_run_at: str) -> dict:
        run_id = uid("tsrun")
        sid = str(record.get("id") or "")
        started = now_iso()
        started_monotonic = time.monotonic()
        try:
            cfg = self.source_config(record)
        except (KeyError, ValueError) as exc:
            return self._finish_invalid_source(record, run_id, trigger_type, started, str(exc))
        alias = cfg["device_alias"]
        counters = _empty_counts()
        errors: list[str] = []
        self._append_run({
            "kind": "start",
            "schema": RUN_SCHEMA,
            "run_id": run_id,
            "source_id": sid,
            "device_alias": alias,
            "trigger_type": trigger_type,
            "started_at": started,
            "status": RUNNING,
            **counters,
        })
        if not record.get("enabled"):
            return self._finish_run(
                record, cfg, run_id, trigger_type, started, started_monotonic,
                UNAUTHORIZED, "source is disabled", counters, ["source is disabled"],
                next_run_at=next_run_at,
            )
        resolved = self._resolve_source_device(cfg)
        if resolved["status"] != SUCCESS:
            return self._finish_run(
                record, cfg, run_id, trigger_type, started, started_monotonic,
                resolved["status"], resolved["reason"], counters,
                [f"{resolved.get('code')}: {resolved['reason']}"],
                next_run_at=next_run_at,
            )

        previous_id = str(
            (self.source_state.get(sid) or {}).get("active_snapshot_id")
            or cfg.get("last_successful_cursor")
            or ""
        )
        previous = self._load_snapshot(previous_id)
        adb, serial = resolved["adb"], resolved["serial"]
        snapshot, snapshot_errors = self._take_snapshot(cfg, adb, serial, run_id)
        errors.extend(snapshot_errors)
        if snapshot is None:
            counters["failed"] = max(1, len(snapshot_errors))
            return self._finish_run(
                record, cfg, run_id, trigger_type, started, started_monotonic,
                FAILED, "source snapshot failed", counters, errors,
                next_run_at=next_run_at,
            )

        current = {row["path"]: row for row in snapshot["entries"]}
        prior = {row["path"]: row for row in (previous or {}).get("entries", [])}
        counters["files_seen"] = len(snapshot["entries"]) + int(snapshot.get("rejected_count") or 0)
        operations = self._classify(prior, current, cfg)
        counters["created"] = sum(1 for row in operations if row["change"] == "CREATED")
        counters["modified"] = sum(1 for row in operations if row["change"] == "MODIFIED")
        counters["moved"] = sum(1 for row in operations if row["change"] == "MOVED")
        counters["missing"] = sum(1 for row in operations if row["change"] == "MISSING_AT_SOURCE")
        counters["unchanged"] = sum(1 for row in operations if row["change"] == "UNCHANGED")
        changes = []
        for operation in operations:
            entry = operation.get("entry") or operation.get("previous_entry") or {}
            artifact_id = (
                _artifact_id(cfg["source_id"], operation["path"])
                if operation["change"] != "MISSING_AT_SOURCE"
                else str((operation.get("old_artifact") or {}).get("artifact_id") or "")
            )
            version_id = (
                _version_id(artifact_id, entry["content_hash"])
                if artifact_id and entry.get("content_hash")
                else str((operation.get("old_artifact") or {}).get("version_id") or "")
            )
            changes.append({
                "change": operation["change"],
                "path": operation["path"],
                "artifact_id": artifact_id,
                "version_id": version_id,
                "old_path": operation.get("old_path") or "",
                "old_artifact_id": str(
                    (operation.get("old_artifact") or {}).get("artifact_id") or ""
                ),
            })

        run_successes = 0
        for operation in operations:
            change = operation["change"]
            try:
                if change == "MISSING_AT_SOURCE":
                    self._record_missing(
                        cfg, operation, run_id,
                        previous_id=previous_id,
                        current_snapshot_id=snapshot["snapshot_id"],
                    )
                    run_successes += 1
                    continue

                entry = operation["entry"]
                artifact, version, outcome = self._import_version(
                    cfg,
                    entry,
                    change=change,
                    run_id=run_id,
                    snapshot_id=snapshot["snapshot_id"],
                    previous_version_id=operation.get("previous_version_id") or "",
                    adb=adb,
                    serial=serial,
                    target_root=pathlib.Path(cfg["local_target"]),
                )
                run_successes += 1
                if outcome["transferred"]:
                    counters["transferred"] += 1
                if outcome["verified"]:
                    counters["verified"] += 1
                if outcome["deduplicated"]:
                    counters["deduplicated"] += 1
                if change == "MOVED":
                    old_artifact = operation.get("old_artifact") or {}
                    if old_artifact:
                        old_artifact = dict(old_artifact)
                        old_artifact["missing_at_source"] = snapshot["captured_at"]
                        old_artifact["moved_to_artifact_id"] = artifact["artifact_id"]
                        old_artifact["last_seen_at"] = snapshot["captured_at"]
                        self.artifacts.put(old_artifact)
                    self._record_move(
                        cfg,
                        operation,
                        artifact,
                        version,
                        run_id,
                        previous_id=previous_id,
                        current_snapshot_id=snapshot["snapshot_id"],
                    )
            except Exception as exc:  # noqa: BLE001
                counters["failed"] += 1
                errors.append(f"{change} {operation.get('path') or operation.get('entry', {}).get('path')}: "
                              f"{type(exc).__name__}: {exc}")

        if snapshot_errors:
            counters["failed"] += len(snapshot_errors)
        if counters["failed"] and run_successes:
            status = PARTIAL
            detail = f"{run_successes} file operations completed; {counters['failed']} failed"
        elif counters["failed"]:
            status = FAILED
            detail = f"{counters['failed']} file operations failed"
        else:
            status = SUCCESS
            detail = "snapshot complete"
        if status == SUCCESS:
            self._save_active_snapshot(cfg["source_id"], snapshot)
        else:
            self._save_snapshot(snapshot)
        return self._finish_run(
            record, cfg, run_id, trigger_type, started, started_monotonic,
            status, detail, counters, errors, next_run_at=next_run_at,
            snapshot_id=snapshot["snapshot_id"], changes=changes,
        )

    def _finish_invalid_source(self, record: dict, run_id: str, trigger: str,
                               started: str, detail: str) -> dict:
        sid = str(record.get("id") or "")
        counters = _empty_counts()
        row = {
            "kind": "finish",
            "schema": RUN_SCHEMA,
            "run_id": run_id,
            "source_id": sid,
            "device_alias": str(record.get("device") or ""),
            "trigger_type": trigger,
            "started_at": started,
            "finished_at": now_iso(),
            "status": FAILED,
            "detail": detail,
            **counters,
            "last_success_at": str(record.get("last_success_at") or ""),
            "next_run_at": "",
            "errors": [detail],
            "failed_files": [],
            "duration_ms": 0,
        }
        self._append_run(row)
        return row

    def _finish_run(self, record: dict, cfg: dict, run_id: str, trigger: str,
                    started: str, started_monotonic: float, status: str, detail: str,
                    counters: dict, errors: list[str], *, next_run_at: str,
                    snapshot_id: str = "", changes: list[dict] | None = None) -> dict:
        sid = cfg["source_id"]
        success = status == SUCCESS
        finished = now_iso()
        rec = dict(record)
        scope = dict(rec.get("scope") or {})
        if success:
            scope["last_successful_cursor"] = snapshot_id
        rec["scope"] = scope
        rec["updated_at"] = finished
        self.svc.sources.col.put(rec)
        touched = self.svc.sources.touch(
            sid,
            detail,
            status=_registry_status(status),
            error="" if success else detail + (": " + "; ".join(errors) if errors else ""),
            success=success,
            cursor=snapshot_id if success else "",
        ) or rec
        last_success = str(touched.get("last_success_at") or rec.get("last_success_at") or "")
        row = {
            "kind": "finish",
            "schema": RUN_SCHEMA,
            "run_id": run_id,
            "source_id": sid,
            "device_alias": cfg["device_alias"],
            "trigger_type": trigger,
            "started_at": started,
            "finished_at": finished,
            "status": status,
            "detail": detail,
            **counters,
            "last_success_at": last_success,
            "next_run_at": next_run_at,
            "snapshot_id": snapshot_id,
            "changes": list(changes or []),
            "errors": list(errors),
            "failed_files": list(errors),
            "duration_ms": int((time.monotonic() - started_monotonic) * 1000),
        }
        self._append_run(row)
        if success:
            state = self.source_state.get(sid) or {}
            state.update({
                "source_id": sid,
                "schema": "tablet_sync_source_state.v1",
                "device_alias": cfg["device_alias"],
                "active_snapshot_id": snapshot_id,
                "last_success_at": last_success,
                "last_status": status,
                "next_run_at": next_run_at,
                "updated_at": finished,
            })
            self.source_state.put(state)
        return row

    # --------------------------------------------------------------- snapshot
    def _take_snapshot(self, cfg: dict, adb: str, serial: str,
                       run_id: str) -> tuple[dict | None, list[str]]:
        root = cfg["remote_root"]
        depth = cfg["max_depth"]
        files_cmd = f"find {_shquote(root)} -maxdepth {depth} -type f -print0"
        links_cmd = f"find {_shquote(root)} -maxdepth {depth} -type l -print0"
        files_result = self._adb_shell(adb, serial, files_cmd, timeout=30.0)
        if files_result.get("exit_code") != 0:
            return None, [f"find failed: {files_result.get('stderr') or files_result.get('stdout')}"]
        links_result = self._adb_shell(adb, serial, links_cmd, timeout=30.0)
        if links_result.get("exit_code") != 0:
            return None, [f"symlink safety probe failed: "
                          f"{links_result.get('stderr') or links_result.get('stdout')}"]
        links = [part for part in str(links_result.get("stdout") or "").split("\x00") if part]
        if links:
            return None, ["symbolic links are outside the authorized sync contract"]

        raw_paths = [part for part in str(files_result.get("stdout") or "").split("\x00") if part]
        errors: list[str] = []
        candidates: list[tuple[str, str]] = []
        for remote in raw_paths:
            rel, problem = _relative_remote_path(root, remote)
            if problem:
                errors.append(f"rejected remote path {remote!r}: {problem}")
                continue
            if pathlib.PurePosixPath(remote).suffix.lower() not in cfg["allowed_extensions"]:
                continue
            candidates.append((remote, rel))
            if len(candidates) > cfg["max_files"]:
                errors.append(f"file limit exceeded: max_files={cfg['max_files']}")
                return None, errors

        entries = []
        rejected_count = 0
        for remote, rel in sorted(candidates, key=lambda row: row[1]):
            quoted = _shquote(remote)
            stat = self._adb_shell(adb, serial, f"stat -c '%Y|%s' {quoted}")
            if stat.get("exit_code") != 0:
                errors.append(f"stat failed for {rel}: {stat.get('stderr') or stat.get('stdout')}")
                rejected_count += 1
                continue
            line = str(stat.get("stdout") or "").strip().splitlines()
            parts = line[-1].split("|") if line else []
            if len(parts) != 2:
                errors.append(f"stat output invalid for {rel}")
                rejected_count += 1
                continue
            try:
                mtime_epoch, size = int(parts[0]), int(parts[1])
            except ValueError:
                errors.append(f"stat values invalid for {rel}")
                rejected_count += 1
                continue
            if size < 0 or size > cfg["max_file_bytes"]:
                errors.append(f"oversized file rejected: {rel} ({size} bytes)")
                rejected_count += 1
                continue
            digest_result = self._adb_shell(adb, serial, f"sha256sum {quoted}", timeout=60.0)
            if digest_result.get("exit_code") != 0:
                errors.append(f"source sha256 unavailable for {rel}")
                rejected_count += 1
                continue
            digest_text = str(digest_result.get("stdout") or "").strip()
            digest = digest_text.split()[0].lower() if digest_text else ""
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                errors.append(f"source sha256 invalid for {rel}")
                rejected_count += 1
                continue
            entries.append({
                "path": rel,
                "remote_path": remote,
                "filename": pathlib.PurePosixPath(rel).name,
                "size": size,
                "mtime": _iso_from_epoch(mtime_epoch),
                "mtime_epoch": mtime_epoch,
                "content_hash": digest,
            })
        if not entries and rejected_count and errors:
            return None, errors
        fingerprint_basis = [
            [row["path"], row["size"], row["mtime_epoch"], row["content_hash"]]
            for row in entries
        ]
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_basis, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        snapshot = {
            "schema": SNAPSHOT_SCHEMA,
            "snapshot_id": "snap_" + fingerprint[:20],
            "fingerprint": "sha256:" + fingerprint,
            "source_id": cfg["source_id"],
            "device_alias": cfg["device_alias"],
            "remote_root": root,
            "run_id": run_id,
            "captured_at": now_iso(),
            "entries": entries,
            "rejected_count": rejected_count,
        }
        self._save_snapshot(snapshot)
        return snapshot, errors

    def _save_snapshot(self, snapshot: dict) -> pathlib.Path:
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        safe_sid = re.sub(r"[^a-zA-Z0-9._-]+", "_", snapshot["source_id"])
        path = self.snapshots_dir / safe_sid / f"{snapshot['snapshot_id']}.json"
        if path.exists():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(path, snapshot)
        return path

    def _save_active_snapshot(self, source_id: str, snapshot: dict) -> None:
        self._save_snapshot(snapshot)

    def _load_snapshot(self, snapshot_id: str) -> dict | None:
        if (not snapshot_id
                or not re.fullmatch(r"snap_[0-9a-f]{20}", str(snapshot_id))
                or not self.snapshots_dir.exists()):
            return None
        for path in self.snapshots_dir.glob(f"*/{snapshot_id}.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return data if isinstance(data, dict) else None
        return None

    def _classify(self, prior: dict[str, dict], current: dict[str, dict],
                  cfg: dict) -> list[dict]:
        missing = sorted(set(prior) - set(current))
        new = sorted(set(current) - set(prior))
        moved: dict[str, str] = {}
        prior_by_hash: dict[str, list[str]] = {}
        new_by_hash: dict[str, list[str]] = {}
        for path in missing:
            prior_by_hash.setdefault(prior[path]["content_hash"], []).append(path)
        for path in new:
            new_by_hash.setdefault(current[path]["content_hash"], []).append(path)
        for digest, old_paths in prior_by_hash.items():
            new_paths = new_by_hash.get(digest) or []
            if len(old_paths) == 1 and len(new_paths) == 1:
                moved[new_paths[0]] = old_paths[0]

        operations = []
        for path, entry in current.items():
            artifact = self._artifact_for(cfg["source_id"], path)
            if path in moved:
                old_path = moved[path]
                old_artifact = self._artifact_for(cfg["source_id"], old_path)
                operations.append({
                    "change": "MOVED",
                    "path": path,
                    "entry": entry,
                    "previous_entry": prior[old_path],
                    "old_path": old_path,
                    "old_artifact": old_artifact,
                    "previous_version_id": str((old_artifact or {}).get("version_id") or ""),
                })
            elif path not in prior:
                operations.append({"change": "CREATED", "path": path, "entry": entry})
            elif entry["content_hash"] != prior[path]["content_hash"]:
                operations.append({
                    "change": "MODIFIED",
                    "path": path,
                    "entry": entry,
                    "previous_entry": prior[path],
                    "previous_version_id": str((artifact or {}).get("version_id") or ""),
                })
            else:
                operations.append({
                    "change": "UNCHANGED",
                    "path": path,
                    "entry": entry,
                    "previous_entry": prior[path],
                    "previous_version_id": str((artifact or {}).get("version_id") or ""),
                })
        moved_old = set(moved.values())
        for path in missing:
            if path in moved_old:
                continue
            if pathlib.PurePosixPath(path).suffix.lower() not in cfg["allowed_extensions"]:
                continue
            artifact = self._artifact_for(cfg["source_id"], path)
            if not artifact:
                continue
            operations.append({
                "change": "MISSING_AT_SOURCE",
                "path": path,
                "previous_entry": prior[path],
                "old_artifact": artifact,
            })
        return operations

    def _artifact_for(self, source_id: str, path: str) -> dict | None:
        artifact_id = _artifact_id(source_id, path)
        return self.artifacts.get(artifact_id)

    # --------------------------------------------------------------- transfer
    def _import_version(self, cfg: dict, entry: dict, *, change: str, run_id: str,
                        snapshot_id: str, previous_version_id: str, adb: str,
                        serial: str, target_root: pathlib.Path) -> tuple[dict, dict, dict]:
        artifact_id = _artifact_id(cfg["source_id"], entry["path"])
        version_id = _version_id(artifact_id, entry["content_hash"])
        artifact = self.artifacts.get(artifact_id) or {}
        existing = self.versions.get(version_id)
        blob = _blob_path(target_root, entry["content_hash"])
        transferred_now = False
        verified_now = False
        deduplicated_now = False
        verification_method = ""

        if existing and blob.is_file() and _hash_file(blob) == entry["content_hash"]:
            deduplicated_now = True
            verification_method = str(existing.get("verification_method") or
                                       "content-addressed blob already verified")
        elif change == "MOVED" and blob.is_file() and _hash_file(blob) == entry["content_hash"]:
            deduplicated_now = True
            verification_method = (
                "moved source content matched an already verified content-addressed blob; "
                "no second transfer"
            )
        else:
            target_root.mkdir(parents=True, exist_ok=True)
            staging_root = target_root / ".staging" / run_id
            staging_root.mkdir(parents=True, exist_ok=True)
            staged = staging_root / f"{uuid.uuid4().hex}.part"
            try:
                pulled = self._run([adb, "-s", serial, "pull", entry["remote_path"], str(staged)],
                                   timeout=120.0)
                if pulled.get("exit_code") != 0:
                    raise OSError(f"adb pull failed: {pulled.get('stderr') or pulled.get('stdout')}")
                transferred_now = True
                if not staged.is_file():
                    raise OSError("adb pull did not create the staged file")
                size = staged.stat().st_size
                if size != int(entry["size"]):
                    raise ValueError(f"staged size mismatch: expected {entry['size']}, got {size}")
                staged_hash = _hash_file(staged)
                if staged_hash != entry["content_hash"]:
                    raise ValueError("staged SHA-256 does not match source SHA-256")
                if blob.exists() and _hash_file(blob) != entry["content_hash"]:
                    _quarantine_blob(blob, target_root)
                blob = _atomic_commit_blob(staged, blob)
                if _hash_file(blob) != entry["content_hash"]:
                    raise ValueError("committed blob SHA-256 changed during atomic commit")
                verified_now = True
                verification_method = (
                    "source sha256 == staged sha256; byte count == source stat size; "
                    "atomic content-addressed commit"
                )
            finally:
                _safe_remove_tree(staging_root, target_root / ".staging")

        imported_at = now_iso()
        mapping = _task_mapping(cfg, entry["path"])
        version = dict(existing or {
            "schema": VERSION_SCHEMA,
            "version_id": version_id,
            "artifact_id": artifact_id,
            "source_id": cfg["source_id"],
            "device_alias": cfg["device_alias"],
            "normalized_remote_path": entry["path"],
            "filename": entry["filename"],
            "size": int(entry["size"]),
            "mtime": entry["mtime"],
            "content_hash": entry["content_hash"],
            "imported_at": imported_at,
            "local_blob_path": _relative_to(blob, target_root),
            "content_extraction_status": _content_status(entry["filename"]),
            "evidence_refs": [],
            "observation_refs": [],
            "source_run_ids": [],
            "source_snapshot_ids": [],
        })
        if not existing:
            version["transfer_status"] = (
                "VERIFIED" if verified_now else "DEDUPLICATED_EXISTING_BLOB"
            )
            version["verification_method"] = verification_method
        version["source_hash_verified"] = True
        version["source_run_ids"] = _append_unique(version.get("source_run_ids"), run_id)
        version["source_snapshot_ids"] = _append_unique(
            version.get("source_snapshot_ids"), snapshot_id
        )

        now = imported_at
        artifact = dict(artifact or {
            "schema": ARTIFACT_SCHEMA,
            "artifact_id": artifact_id,
            "source_id": cfg["source_id"],
            "device_alias": cfg["device_alias"],
            "first_seen_at": now,
            "version_ids": [],
            "evidence_refs": [],
            "observation_refs": [],
            "task_candidate_refs": [],
        })
        artifact.update({
            "normalized_remote_path": entry["path"],
            "filename": entry["filename"],
            "size": int(entry["size"]),
            "mtime": entry["mtime"],
            "content_hash": entry["content_hash"],
            "version_id": version_id,
            "last_seen_at": now,
            "last_changed_at": (artifact.get("last_changed_at")
                                if artifact.get("version_id") == version_id else now),
            "missing_at_source": "",
            "moved_from_artifact_id": artifact.get("moved_from_artifact_id") or "",
            "moved_to_artifact_id": "",
            "transfer_status": version["transfer_status"],
            "verification_method": version["verification_method"],
            "content_extraction_status": version["content_extraction_status"],
            "source_snapshot_id": snapshot_id,
        })
        artifact["version_ids"] = _append_unique(artifact.get("version_ids"), version_id)
        artifact["source_run_ids"] = _append_unique(artifact.get("source_run_ids"), run_id)
        evidence = Evidence(
            source=cfg["source_id"],
            source_type="DEVICE",
            subject=f"artifact:{artifact_id}",
            event="artifact_imported",
            data={
                "canonical_item_id": f"artifact:{artifact_id}:version:{version_id}",
                "artifact_id": artifact_id,
                "version_id": version_id,
                "source_id": cfg["source_id"],
                "source_run_id": run_id,
                "source_snapshot_id": snapshot_id,
                "device_alias": cfg["device_alias"],
                "path": entry["path"],
                "filename": entry["filename"],
                "size": int(entry["size"]),
                "mtime": entry["mtime"],
                "content_hash": entry["content_hash"],
                "transfer_status": version["transfer_status"],
                "verification_method": version["verification_method"],
                "content_extraction_status": version["content_extraction_status"],
                "change_kind": change.lower(),
                "previous_version_id": previous_version_id,
                "task_candidate": mapping,
            },
            timestamp=now,
            provenance={
                "adapter": ADAPTER,
                "device_alias": cfg["device_alias"],
                "device_id_ref": cfg["device_id_ref"],
                "token": f"tablet-import:{artifact_id}:{version_id}",
                "remote_root": cfg["remote_root"],
            },
            related_task=str((mapping or {}).get("task_ref") or ""),
        )
        stored_ev = self.svc.evidence.add(evidence)
        version["evidence_refs"] = _append_unique(version.get("evidence_refs"), stored_ev["id"])
        artifact["evidence_refs"] = _append_unique(artifact.get("evidence_refs"), stored_ev["id"])
        observation = self.observations.ingest_evidence(stored_ev)
        version["observation_refs"] = _append_unique(
            version.get("observation_refs"), observation["id"]
        )
        artifact["observation_refs"] = _append_unique(
            artifact.get("observation_refs"), observation["id"]
        )
        if mapping:
            artifact["task_candidate_refs"] = _append_unique(
                artifact.get("task_candidate_refs"), mapping["task_ref"]
            )
        self.versions.put(version)
        self.artifacts.put(artifact)
        return artifact, version, {
            "transferred": transferred_now,
            "verified": verified_now,
            "deduplicated": deduplicated_now,
        }

    def _record_missing(self, cfg: dict, operation: dict, run_id: str, *,
                        previous_id: str, current_snapshot_id: str) -> dict:
        old = dict(operation["old_artifact"])
        entry = operation["previous_entry"]
        change_token = _change_token(
            cfg["source_id"], previous_id, current_snapshot_id,
            operation["path"], "missing", old.get("version_id"), "",
        )
        evidence = Evidence(
            source=cfg["source_id"],
            source_type="DEVICE",
            subject=f"artifact:{old['artifact_id']}",
            event="file_missing",
            data={
                "canonical_item_id": (
                    f"artifact:{old['artifact_id']}:missing:"
                    f"{previous_id}:{current_snapshot_id}"
                ),
                "artifact_id": old["artifact_id"],
                "version_id": old.get("version_id") or "",
                "source_id": cfg["source_id"],
                "source_run_id": run_id,
                "source_snapshot_id": current_snapshot_id,
                "previous_snapshot_id": previous_id,
                "device_alias": cfg["device_alias"],
                "path": operation["path"],
                "filename": entry["filename"],
                "change_kind": "missing_at_source",
                "content_hash": entry["content_hash"],
                "task_candidate": _task_mapping(cfg, operation["path"]),
            },
            timestamp=now_iso(),
            provenance={
                "adapter": ADAPTER,
                "device_alias": cfg["device_alias"],
                "device_id_ref": cfg["device_id_ref"],
                "token": change_token,
                "remote_root": cfg["remote_root"],
            },
            related_task=str((_task_mapping(cfg, operation["path"]) or {}).get("task_ref") or ""),
        )
        stored = self.svc.evidence.add(evidence)
        observation = self.observations.ingest_evidence(stored)
        old["missing_at_source"] = now_iso()
        old["last_seen_at"] = now_iso()
        old["source_snapshot_id"] = current_snapshot_id
        old["evidence_refs"] = _append_unique(old.get("evidence_refs"), stored["id"])
        old["observation_refs"] = _append_unique(old.get("observation_refs"), observation["id"])
        self.artifacts.put(old)
        return observation

    def _record_move(self, cfg: dict, operation: dict, artifact: dict, version: dict,
                     run_id: str, *, previous_id: str, current_snapshot_id: str) -> dict:
        old = operation.get("old_artifact") or {}
        token = _change_token(
            cfg["source_id"], previous_id, current_snapshot_id,
            operation["path"], "moved", old.get("artifact_id"),
            artifact["artifact_id"],
        )
        evidence = Evidence(
            source=cfg["source_id"],
            source_type="DEVICE",
            subject=f"artifact:{old.get('artifact_id') or operation.get('old_path')}",
            event="file_moved",
            data={
                "canonical_item_id": (
                    f"move:{cfg['source_id']}:{old.get('artifact_id')}:"
                    f"{artifact['artifact_id']}:{previous_id}:{current_snapshot_id}"
                ),
                "artifact_id": artifact["artifact_id"],
                "version_id": version["version_id"],
                "old_artifact_id": old.get("artifact_id") or "",
                "old_version_id": old.get("version_id") or "",
                "source_id": cfg["source_id"],
                "source_run_id": run_id,
                "source_snapshot_id": current_snapshot_id,
                "previous_snapshot_id": previous_id,
                "device_alias": cfg["device_alias"],
                "path": operation["path"],
                "from_path": operation["old_path"],
                "filename": operation["entry"]["filename"],
                "content_hash": operation["entry"]["content_hash"],
                "change_kind": "moved",
            },
            timestamp=now_iso(),
            provenance={
                "adapter": ADAPTER,
                "device_alias": cfg["device_alias"],
                "device_id_ref": cfg["device_id_ref"],
                "token": token,
                "remote_root": cfg["remote_root"],
            },
        )
        stored = self.svc.evidence.add(evidence)
        observation = self.observations.ingest_evidence(stored)
        artifact["moved_from_artifact_id"] = old.get("artifact_id") or ""
        artifact["evidence_refs"] = _append_unique(artifact.get("evidence_refs"), stored["id"])
        artifact["observation_refs"] = _append_unique(
            artifact.get("observation_refs"), observation["id"]
        )
        self.artifacts.put(artifact)
        return observation

    # ------------------------------------------------------------- single-run
    def _append_run(self, row: dict) -> dict:
        return self.runs.append(row)

    def _run_history(self, limit: int = 1000) -> list[dict]:
        merged: dict[str, dict] = {}
        for sequence, record in enumerate(self.runs.tail(max(2, int(limit) * 2))):
            run_id = str(record.get("run_id") or "")
            if not run_id:
                continue
            row = merged.setdefault(run_id, {"run_id": run_id})
            row["_sequence"] = sequence
            if record.get("kind") == "start":
                row.update({key: value for key, value in record.items() if key != "kind"})
                row.setdefault("status", RUNNING)
            elif record.get("kind") == "finish":
                row.update({key: value for key, value in record.items() if key != "kind"})
            else:
                row.update(record)
        rows = list(merged.values())
        rows.sort(
            key=lambda row: (
                str(row.get("finished_at") or row.get("started_at") or ""),
                int(row.get("_sequence") or 0),
            ),
            reverse=True,
        )
        rows = rows[:max(1, int(limit))]
        for row in rows:
            row.pop("_sequence", None)
        return rows

    def _acquire_lock(self) -> pathlib.Path | None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        token = f"{os.getpid()}:{uuid.uuid4().hex}"
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                data = json.loads(self.lock_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            if _pid_alive(int(data.get("pid") or 0)):
                return None
            try:
                self.lock_path.unlink()
            except OSError:
                return None
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                return None
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "token": token, "started_at": now_iso()}, fh)
        return self.lock_path

    def _release_lock(self, path: pathlib.Path) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if int(data.get("pid") or 0) == os.getpid():
            try:
                path.unlink()
            except OSError:
                pass


def daemon_status(data_dir=None) -> dict:
    base = pathlib.Path(data_dir or config.data_dir())
    state_path = base / "run" / "tablet-sync-daemon.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    pid = int(state.get("pid") or 0)
    running = bool(pid and _pid_alive(pid))
    interval = int(state.get("interval_sec") or DEFAULT_INTERVAL_SEC)
    return {
        "schema": "tablet_sync_daemon.v1",
        "status": "RUNNING" if running else "STOPPED",
        "pid": pid if running else 0,
        "interval_sec": interval,
        "poll_label": _poll_label(interval),
        "next_run_at": state.get("next_run_at") or "",
        "last_run": state.get("last_run") or {},
        "stopping": bool(state.get("stopping")),
    }


def start_daemon(data_dir=None, *, interval_sec: int = DEFAULT_INTERVAL_SEC) -> dict:
    current = daemon_status(data_dir)
    if current["status"] == "RUNNING":
        return current
    interval = max(60, min(int(interval_sec), 7 * 24 * 3600))
    base = pathlib.Path(data_dir or config.data_dir())
    stop_path = base / "run" / "tablet-sync-daemon.stop"
    try:
        stop_path.unlink()
    except FileNotFoundError:
        pass
    argv = [
        sys.executable, "-X", "utf8", str(config.ROOT / "run.py"),
        "--data-dir", str(base), "tablet", "daemon", "_worker",
        "--interval", str(interval),
    ]
    kwargs = {
        "cwd": str(config.ROOT),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(argv, **kwargs)
    state_path = base / "run" / "tablet-sync-daemon.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(state_path, {
        "schema": "tablet_sync_daemon.v1",
        "pid": proc.pid,
        "interval_sec": interval,
        "started_at": now_iso(),
        "next_run_at": "",
        "last_run": {},
        "stopping": False,
    })
    return daemon_status(base)


def stop_daemon(data_dir=None) -> dict:
    base = pathlib.Path(data_dir or config.data_dir())
    stop_path = base / "run" / "tablet-sync-daemon.stop"
    stop_path.parent.mkdir(parents=True, exist_ok=True)
    stop_path.write_text(now_iso(), encoding="utf-8")
    state_path = base / "run" / "tablet-sync-daemon.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state["stopping"] = True
    state["stop_requested_at"] = now_iso()
    _atomic_write_json(state_path, state)
    return daemon_status(base)


def run_daemon(svc, *, interval_sec: int = DEFAULT_INTERVAL_SEC) -> int:
    """Run the explicit polling worker; the first pass is a startup reconcile."""
    base = pathlib.Path(getattr(svc, "data_dir", None) or config.data_dir())
    interval = max(60, min(int(interval_sec), 7 * 24 * 3600))
    state_path = base / "run" / "tablet-sync-daemon.json"
    stop_path = base / "run" / "tablet-sync-daemon.stop"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "schema": "tablet_sync_daemon.v1",
        "pid": os.getpid(),
        "interval_sec": interval,
        "started_at": now_iso(),
        "next_run_at": "",
        "last_run": {},
        "stopping": False,
        "last_device_available": False,
    }
    first = True
    while not stop_path.exists():
        manager = TabletSync(svc)
        trigger = "startup_reconcile" if first else "poll"
        if not first and not state.get("last_device_available"):
            probe = manager.discover()
            if probe.get("status") == SUCCESS:
                trigger = "device_connected"
        next_run = _iso_after(interval)
        result = manager.sync(trigger_type=trigger, next_run_at=next_run)
        state.update({
            "last_run": result,
            "next_run_at": next_run,
            "last_device_available": result.get("status") in (SUCCESS, PARTIAL),
            "stopping": False,
        })
        _atomic_write_json(state_path, state)
        first = False
        deadline = time.monotonic() + interval
        while time.monotonic() < deadline and not stop_path.exists():
            time.sleep(min(2.0, max(0.0, deadline - time.monotonic())))
    state["status"] = "STOPPED"
    state["stopped_at"] = now_iso()
    state["stopping"] = False
    _atomic_write_json(state_path, state)
    try:
        stop_path.unlink()
    except OSError:
        pass
    return 0


def render_status(status: dict) -> str:
    lines = [
        f"# Tablet Sync · {status.get('status') or status.get('schema')}",
        f"轮询：{status.get('polling', {}).get('label') or _poll_label(DEFAULT_INTERVAL_SEC)}（非实时监听）",
    ]
    for row in status.get("sources") or status.get("runs") or []:
        counts = {
            key: row.get(key, 0)
            for key in ("files_seen", "created", "modified", "moved", "missing",
                        "unchanged", "transferred", "verified", "deduplicated", "failed")
        }
        lines.append(
            f"- {row.get('source_id') or '-'} [{row.get('status') or '-'}] "
            f"{row.get('device_alias') or '-'} · "
            + " · ".join(f"{key} {value}" for key, value in counts.items())
        )
        if row.get("errors"):
            lines.append("  错误：" + "；".join(map(str, row["errors"][:5])))
    return "\n".join(lines)


def _empty_counts() -> dict:
    return {
        "files_seen": 0,
        "created": 0,
        "modified": 0,
        "moved": 0,
        "missing": 0,
        "unchanged": 0,
        "transferred": 0,
        "verified": 0,
        "deduplicated": 0,
        "failed": 0,
    }


def _safe_remote_path(value: str) -> bool:
    path = str(value or "")
    if not path.startswith("/") or path in ("/", "/sdcard", "/storage", "/sdcard/", "/storage/"):
        return False
    if _CONTROL.search(path):
        return False
    parts = pathlib.PurePosixPath(path).parts
    if ".." in parts or "." in parts:
        return False
    if any(token in path for token in ("'", '"', ";", "|", "&", "`", "$", "*", "?", "[", "]")):
        return False
    return True


def _relative_remote_path(root: str, remote: str) -> tuple[str, str]:
    if _CONTROL.search(str(remote or "")):
        return "", "control character in path"
    try:
        rel_path = pathlib.PurePosixPath(remote).relative_to(pathlib.PurePosixPath(root))
    except ValueError:
        return "", "outside authorized remote_root"
    parts = rel_path.parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        return "", "path traversal or empty path"
    if any(token in remote for token in ("'", '"', ";", "|", "&", "`", "$", "*", "?", "[", "]")):
        return "", "shell-sensitive filename"
    return rel_path.as_posix(), ""


def _shquote(value: str) -> str:
    value = str(value)
    if _CONTROL.search(value):
        raise ValueError("control character in remote path")
    return "'" + value.replace("'", "'\"'\"'") + "'"


def _artifact_id(source_id: str, path: str) -> str:
    return "art_" + hashlib.sha256(
        f"{source_id}\0{path}".encode("utf-8")
    ).hexdigest()[:20]


def _version_id(artifact_id: str, content_hash: str) -> str:
    return "ver_" + hashlib.sha256(
        f"{artifact_id}\0{content_hash}".encode("utf-8")
    ).hexdigest()[:20]


def _change_token(source_id: str, previous_id: str, current_id: str, path: str,
                  change: str, old_version: str | None, new_version: str | None) -> str:
    return "tablet-change:" + hashlib.sha256(
        f"{source_id}\0{previous_id}\0{current_id}\0{path}\0{change}\0"
        f"{old_version or ''}\0{new_version or ''}".encode("utf-8")
    ).hexdigest()[:32]


def _blob_path(target_root: pathlib.Path, content_hash: str) -> pathlib.Path:
    root = target_root.resolve(strict=False)
    path = (root / "blobs" / content_hash[:2] / content_hash).resolve(strict=False)
    if not path.is_relative_to(root):
        raise ValueError("blob path escaped local_target")
    return path


def _atomic_commit_blob(staged: pathlib.Path, blob: pathlib.Path) -> pathlib.Path:
    blob.parent.mkdir(parents=True, exist_ok=True)
    if blob.exists():
        return blob
    tmp = blob.parent / f".{blob.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    shutil.copyfile(staged, tmp)
    try:
        os.replace(tmp, blob)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return blob


def _quarantine_blob(blob: pathlib.Path, target_root: pathlib.Path) -> pathlib.Path:
    root = target_root.resolve(strict=False)
    quarantine = root / ".quarantine"
    quarantine.mkdir(parents=True, exist_ok=True)
    destination = quarantine / f"{blob.name}.{now_iso().replace(':', '-')}.{uuid.uuid4().hex[:8]}"
    if not destination.resolve(strict=False).is_relative_to(root):
        raise ValueError("quarantine path escaped local_target")
    os.replace(blob, destination)
    return destination


def _hash_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_to(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve(strict=False).relative_to(root.resolve(strict=False)).as_posix()
    except ValueError:
        return path.name


def _safe_remove_tree(path: pathlib.Path, allowed_root: pathlib.Path) -> None:
    root = allowed_root.resolve(strict=False)
    candidate = path.resolve(strict=False)
    if candidate == root or not candidate.is_relative_to(root):
        return
    shutil.rmtree(candidate, ignore_errors=True)


def _append_unique(values, item) -> list:
    rows = list(values or [])
    if item and item not in rows:
        rows.append(item)
    return rows


def _task_mapping(cfg: dict, path: str) -> dict | None:
    for mapping in cfg.get("task_mappings") or []:
        pattern = str(mapping.get("pattern") or "")
        matched = fnmatch.fnmatch(path, pattern) if any(ch in pattern for ch in "*?[]") else pattern in path
        if not matched:
            continue
        return {
            "task_ref": mapping["task_ref"],
            "confidence": float(mapping["confidence"]),
            "authority": "MAPPED",
            "reason": mapping["reason"],
            "requires_confirmation": True,
        }
    return None


def _content_status(filename: str) -> str:
    suffix = pathlib.PurePosixPath(str(filename or "")).suffix.lower()
    if suffix in (".pdf", ".docx", ".pptx"):
        return "CONTENT_EXTRACTION_REQUIRED"
    return "NOT_REQUIRED"


def _registry_status(status: str) -> str:
    return {
        SUCCESS: "ok",
        PARTIAL: "error",
        FAILED: "error",
        UNAVAILABLE: "unavailable",
        UNAUTHORIZED: "permission_denied",
        RUNNING: "error",
    }.get(status, "error")


def _poll_label(seconds: int) -> str:
    seconds = max(60, int(seconds or DEFAULT_INTERVAL_SEC))
    if seconds % 3600 == 0:
        return f"每 {seconds // 3600} 小时检查一次"
    return f"每 {max(1, round(seconds / 60))} 分钟检查一次"


def _iso_from_epoch(value: int) -> str:
    return dt.datetime.fromtimestamp(int(value), dt.timezone.utc).replace(
        microsecond=0
    ).isoformat()


def _iso_after(seconds: int) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=seconds)).replace(
        microsecond=0
    ).isoformat()


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _atomic_write_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
