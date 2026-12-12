"""Source-aware polling policy with explicit defaults and no hidden state."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import config
from .store import now_iso

DEFAULT_CADENCE_MINUTES = {
    "canvas": 30,
    "calendar": 60,
    "git": 30,
    "local_files": 120,
    "devices": 360,
    "email": 360,
    "agent_diagnostics": None,
    "user_input": None,
    "other": 120,
}


def policy(data_dir=None) -> dict:
    out = dict(DEFAULT_CADENCE_MINUTES)
    path = pathlib.Path(data_dir or config.data_dir()) / "store" / "observation_cadence.json"
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            values = raw.get("minutes") if isinstance(raw, dict) else None
            if isinstance(values, dict):
                for key, value in values.items():
                    if key in out and (value is None or int(value) > 0):
                        out[key] = None if value is None else int(value)
        except (OSError, ValueError, TypeError):
            out["_config_error"] = str(path)
    return out


def category(rec: dict) -> str:
    source = str(rec.get("id") or "").lower()
    source_type = str(rec.get("source_type") or "").upper()
    if source_type == "AGENT":
        return "agent_diagnostics"
    if source_type == "USER":
        return "user_input"
    if "canvas" in source:
        return "canvas"
    if source_type == "CALENDAR":
        return "calendar"
    if source_type == "GIT":
        return "git"
    if source_type == "FILESYSTEM":
        return "local_files"
    if source_type == "DEVICE" or source.startswith("device"):
        return "devices"
    if source_type == "EMAIL":
        return "email"
    return "other"


def due_sources(svc, *, now: dt.datetime | None = None, overrides: dict | None = None) -> dict:
    moment = now or dt.datetime.now(dt.timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    cadence = dict(policy(getattr(svc, "data_dir", None)))
    cadence.update(overrides or {})
    registry = getattr(svc, "sources", None)
    devices = getattr(svc, "devices", None)
    due, skipped = [], []
    for rec in registry.all() if registry is not None else []:
        sid = str(rec.get("id") or "")
        cat = category(rec)
        minutes = cadence.get(cat)
        if not rec.get("enabled"):
            skipped.append({"source": sid, "reason": "disabled"})
            continue
        if minutes is None:
            skipped.append({"source": sid, "reason": "event_or_diagnostic_only"})
            continue
        device = _source_device(rec)
        if device and devices is not None and devices.is_offline(
                device, after_min=int((rec.get("scope") or {}).get("offline_after_min") or 30)):
            skipped.append({"source": sid, "reason": "device_offline"})
            continue
        last_raw = rec.get("last_attempt_at") or rec.get("last_pull") or ""
        last = _parse(last_raw)
        due_at = last + dt.timedelta(minutes=minutes) if last else None
        if due_at is None or moment >= due_at:
            due.append({"source": sid, "category": cat, "due_at": (
                due_at or moment).astimezone(dt.timezone.utc).isoformat(),
                "cadence_minutes": minutes})
        else:
            skipped.append({
                "source": sid,
                "reason": "not_due",
                "next_due_at": due_at.astimezone(dt.timezone.utc).isoformat(),
            })
    return {
        "schema": "uos.source_cadence.v1",
        "checked_at": now_iso(),
        "cadence_minutes": cadence,
        "due": due,
        "skipped": skipped,
        "due_source_ids": [row["source"] for row in due],
    }


def _parse(value: str) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def _source_device(rec: dict) -> str:
    scope = rec.get("scope") or {}
    return str(
        rec.get("device")
        or scope.get("device")
        or next(iter(scope.get("devices") or []), "")
        or ""
    )
