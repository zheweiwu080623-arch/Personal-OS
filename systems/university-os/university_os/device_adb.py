"""Bounded read-only ADB observer for explicitly registered note paths.

The observer never scans the Android filesystem.  It only calls ``adb`` for the
configured serial and the exact paths in a source's ``scope.paths``.  File
contents are not pulled; only path, size and modification time become evidence.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import subprocess

from . import config
from .evidence.adapters.base import AdapterUnavailable, SourceAdapter
from .evidence.model import Evidence
from .store import now_iso


def detect_devices(adb_path: str, *, runner=None, timeout: float = 15.0) -> dict:
    if not adb_path:
        return {"ok": False, "reason": "ADB path is not configured", "devices": []}
    result = _run_command([str(adb_path), "devices", "-l"], runner=runner, timeout=timeout)
    if result["exit_code"] not in (0, None):
        return {"ok": False, "reason": result.get("stderr") or "adb devices failed",
                "devices": []}
    devices = []
    for line in str(result.get("stdout") or "").splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append({"serial": parts[0], "state": parts[1],
                            "detail": " ".join(parts[2:])})
    return {"ok": True, "devices": devices,
            "reason": "" if devices else "no ADB devices attached"}


def configured_adb_sources(svc) -> list[dict]:
    rows = []
    for source in svc.sources.all():
        if source.get("adapter") != "adb-starnote":
            continue
        scope = source.get("scope") or {}
        rows.append({
            "id": source.get("id"),
            "serial": str(scope.get("serial") or ""),
            "adb": str(scope.get("adb") or _default_adb()),
            "device": source.get("device") or "",
            "paths": list(scope.get("paths") or []),
        })
    return rows


class ADBStarNoteAdapter(SourceAdapter):
    source_type = "DEVICE"
    name = "adb-starnote"

    def discover(self) -> dict:
        adb = str(self.scope.get("adb") or _default_adb())
        serial = str(self.scope.get("serial") or "")
        paths = self.scope.get("paths") or []
        if not adb:
            return {"available": False, "detail": "scope.adb 未配置（或设置 UNIVERSITY_OS_ADB）"}
        if not serial:
            return {"available": False, "detail": "scope.serial 未配置；不会猜测设备身份"}
        if not paths:
            return {"available": False,
                    "detail": "scope.paths 未声明；不会扫描整个 Android 文件系统"}
        bad = [p for p in paths if not _safe_remote_path(p)]
        if bad:
            return {"available": False, "detail": "不安全的远程路径：" + "、".join(map(str, bad))}
        info = detect_devices(adb, runner=self._runner())
        states = {row["serial"]: row["state"] for row in info.get("devices") or []}
        if not info.get("ok"):
            return {"available": False, "detail": info.get("reason") or "ADB unavailable"}
        if states.get(serial) != "device":
            return {"available": False,
                    "detail": f"目标设备 {serial} 未连接或未授权（状态：{states.get(serial, 'absent')}）"}
        return {"available": True,
                "detail": f"已连接 {serial}，只读范围 {len(paths)} 个显式路径",
                "scope": self.scope}

    def pull(self) -> list[dict]:
        adb = str(self.scope.get("adb") or _default_adb())
        serial = str(self.scope.get("serial") or "")
        max_files = max(1, min(200, int(self.scope.get("max_files") or 80)))
        depth = max(0, min(6, int(self.scope.get("max_depth") or 3)))
        include = tuple(str(x).lower() for x in (self.scope.get("extensions") or []))
        facts = [{
            "subject": f"device:{serial}", "event": "device_seen",
            "data": {"device": serial, "transport": "adb", "app": "StarNote"},
            "timestamp": now_iso(), "token": f"{serial}:{now_iso()[:16]}",
        }]
        seen = 0
        for root in self.scope.get("paths") or []:
            command = (
                f"find '{root}' -maxdepth {depth} -type f 2>/dev/null"
            )
            listed = self._adb_shell(adb, serial, command)
            if listed["exit_code"] not in (0, None):
                raise AdapterUnavailable(
                    f"读取 {root} 失败：{listed.get('stderr') or listed.get('stdout')}")
            for remote in str(listed.get("stdout") or "").splitlines():
                remote = remote.strip()
                if not remote:
                    continue
                if include and pathlib.PurePosixPath(remote).suffix.lower() not in include:
                    continue
                if seen >= max_files:
                    break
                if not remote.startswith(str(root).rstrip("/") + "/"):
                    continue
                stat = self._adb_shell(
                    adb, serial, f"stat -c '%Y|%s|%n' '{remote}' 2>/dev/null")
                if stat["exit_code"] not in (0, None):
                    continue
                line = str(stat.get("stdout") or "").strip().splitlines()
                if not line:
                    continue
                parts = line[-1].split("|", 2)
                if len(parts) != 3:
                    continue
                mtime, size, path = parts
                token = hashlib.sha256(
                    f"{serial}|{path}|{mtime}|{size}".encode("utf-8")
                ).hexdigest()[:20]
                facts.append({
                    "subject": f"note:{pathlib.PurePosixPath(path).name}",
                    "event": "document_modified",
                    "data": {
                        "path": path, "size": int(size or 0),
                        "mtime": int(mtime or 0), "device": serial,
                        "app": "StarNote", "channel": "notes",
                        "change_meaning": "file metadata changed; content not interpreted",
                    },
                    "timestamp": _iso_from_epoch(mtime),
                    "token": token,
                })
                seen += 1
        return facts

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={
                "adapter": self.name,
                "serial": self.scope.get("serial") or "",
                "token": raw.get("token"),
                "transport": "adb",
                "paths": list(self.scope.get("paths") or []),
            },
            **self.default_links(raw),
        )

    def _adb_shell(self, adb: str, serial: str, command: str) -> dict:
        return _run_command([adb, "-s", serial, "shell", command],
                            runner=self._runner(), timeout=20.0)

    def _runner(self):
        return (self.context or {}).get("adb_runner")


def _default_adb() -> str:
    return os.environ.get("UNIVERSITY_OS_ADB") or config.path_setting("adb_path")


def _safe_remote_path(value) -> bool:
    path = str(value or "")
    if not path.startswith("/") or path in ("/", "/sdcard", "/storage", "/sdcard/"):
        return False
    if any(token in path for token in ("..", "*", "?", "[", "]",
                                       "'", '"', ";", "|", "&", "`")):
        return False
    return True


def _run_command(argv: list[str], *, runner=None, timeout: float = 15.0) -> dict:
    if runner is not None:
        result = runner(argv)
        if isinstance(result, dict):
            return {"stdout": result.get("stdout") or "",
                    "stderr": result.get("stderr") or "",
                    "exit_code": result.get("exit_code", 0)}
        return {"stdout": getattr(result, "stdout", "") or "",
                "stderr": getattr(result, "stderr", "") or "",
                "exit_code": getattr(result, "returncode", 0)}
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
        return {"stdout": proc.stdout or "", "stderr": proc.stderr or "",
                "exit_code": proc.returncode}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"stdout": "", "stderr": f"{type(exc).__name__}: {exc}",
                "exit_code": None}


def _iso_from_epoch(value) -> str:
    import datetime as dt
    try:
        stamp = int(value)
    except (TypeError, ValueError):
        return now_iso()
    return dt.datetime.fromtimestamp(stamp, dt.timezone.utc).replace(
        microsecond=0).isoformat()
