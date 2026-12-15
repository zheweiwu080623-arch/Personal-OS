"""Phase C2/C3: collab-config hot reload for the resident loop.

The Cairn config route writes ``apps/cairn/data/collab-config.json``; the loop
runner reads it here by mtime and rebuilds its ``ProviderRouter`` without a
restart.  API keys are only referenced by slot name, never stored in the file.
"""

from __future__ import annotations

import json
import os
import pathlib
import re

from .providers import ProviderRouter

CONFIG_SCHEMA = "personal-os.collab-config.v1"

DEFAULT_CONFIG = {
    "schema": CONFIG_SCHEMA,
    "backend": "local",
    "roles": {"ingest": "deepseek", "planner": "deepseek", "critic": "deepseek", "researcher": "deepseek"},
    "handlers": {"schedule": True, "research": True, "learning": True},
    "policy": {"auto_apply_risk": "LOW", "buffer_minutes": 180},
    "role_prompts": {"ingest": "", "planner": "", "critic": "", "researcher": ""},
    "key_slots": {"deepseek": "SCHEDULE_LOOP_LLM_CMD"},
    "triggers": {
        "enabled": True,
        "event": {
            "canvas_ddl": None,
            "research_topic_created": False,
            "literature_imported": False,
            "learning_canvas_change": False,
            "learning_material_changed": False,
        },
        "schedule": {
            "schedule_patrol": {
                "enabled": False,
                "times": ["08:00", "20:00"],
                "horizon_hours": 48,
            },
            "literature_triage": {
                "enabled": False,
                "interval_hours": 24,
                "batch_limit": 10,
            },
        },
        "limits": {"max_proposals_per_day": 10, "max_runs_per_tick": 5},
        "timezone": "+08:00",
    },
    "providers": {
        "deepseek": {"type": "deepseek"},
        "openai": {"type": "openai-compatible", "enabled": False},
        "gemini": {"type": "openai-compatible", "enabled": False},
        "claude": {"type": "openai-compatible", "enabled": False},
    },
}

_ALLOWED_TOP_LEVEL = set(DEFAULT_CONFIG)
_ALLOWED_ROLES = {"ingest", "planner", "critic", "researcher"}
_ALLOWED_BACKENDS = {"local", "agno", "langgraph"}
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TZ_RE = re.compile(r"^[+-](?:0\d|1\d|2[0-3]):[0-5]\d$")


def _trigger_bool(value, default):
    return value if isinstance(value, bool) else default


def _trigger_int(value, default, minimum, maximum):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _trigger_times(value, default):
    if not isinstance(value, list):
        return list(default)
    out = []
    for item in value:
        text = str(item).strip()
        if _HHMM_RE.match(text) and text not in out:
            out.append(text)
            if len(out) >= 4:
                break
    return out or list(default)


def sanitize_triggers(raw: dict | None) -> dict:
    """Deep-whitelist the autonomous trigger config; invalid values fall back."""
    base = json.loads(json.dumps(DEFAULT_CONFIG["triggers"]))
    if not isinstance(raw, dict):
        return base
    base["enabled"] = _trigger_bool(raw.get("enabled"), base["enabled"])
    event = raw.get("event") if isinstance(raw.get("event"), dict) else {}
    canvas = event.get("canvas_ddl")
    if canvas is None or isinstance(canvas, bool):
        if "canvas_ddl" in event:
            base["event"]["canvas_ddl"] = canvas
    for key in ("research_topic_created", "literature_imported", "learning_canvas_change", "learning_material_changed"):
        base["event"][key] = _trigger_bool(event.get(key), base["event"][key])
    schedule = raw.get("schedule") if isinstance(raw.get("schedule"), dict) else {}
    patrol = schedule.get("schedule_patrol") if isinstance(schedule.get("schedule_patrol"), dict) else {}
    base["schedule"]["schedule_patrol"]["enabled"] = _trigger_bool(
        patrol.get("enabled"), base["schedule"]["schedule_patrol"]["enabled"]
    )
    if "times" in patrol:
        base["schedule"]["schedule_patrol"]["times"] = _trigger_times(
            patrol.get("times"), base["schedule"]["schedule_patrol"]["times"]
        )
    if "horizon_hours" in patrol:
        base["schedule"]["schedule_patrol"]["horizon_hours"] = _trigger_int(
            patrol.get("horizon_hours"), 48, 6, 168
        )
    triage = schedule.get("literature_triage") if isinstance(schedule.get("literature_triage"), dict) else {}
    base["schedule"]["literature_triage"]["enabled"] = _trigger_bool(
        triage.get("enabled"), base["schedule"]["literature_triage"]["enabled"]
    )
    if "interval_hours" in triage:
        base["schedule"]["literature_triage"]["interval_hours"] = _trigger_int(
            triage.get("interval_hours"), 24, 1, 168
        )
    if "batch_limit" in triage:
        base["schedule"]["literature_triage"]["batch_limit"] = _trigger_int(
            triage.get("batch_limit"), 10, 1, 20
        )
    limits = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    if "max_proposals_per_day" in limits:
        base["limits"]["max_proposals_per_day"] = _trigger_int(
            limits.get("max_proposals_per_day"), 10, 0, 50
        )
    if "max_runs_per_tick" in limits:
        base["limits"]["max_runs_per_tick"] = _trigger_int(
            limits.get("max_runs_per_tick"), 5, 1, 5
        )
    timezone = raw.get("timezone")
    if isinstance(timezone, str) and _TZ_RE.match(timezone.strip()):
        base["timezone"] = timezone.strip()
    return base


def sanitize_config(raw: dict | None) -> dict:
    """Whitelist-merge raw config into the defaults; unknown keys are dropped."""
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    if not isinstance(raw, dict):
        return merged
    for key, value in raw.items():
        if key not in _ALLOWED_TOP_LEVEL:
            continue
        if key == "triggers":
            merged["triggers"] = sanitize_triggers(value)
            continue
        if key in ("roles", "handlers", "role_prompts", "key_slots", "providers", "policy"):
            if not isinstance(value, dict):
                continue
            merged[key] = {**merged[key], **value}
        elif key == "backend":
            merged[key] = str(value) if str(value) in _ALLOWED_BACKENDS else DEFAULT_CONFIG["backend"]
        else:
            merged[key] = value
    for role in _ALLOWED_ROLES:
        merged["roles"].setdefault(role, "deepseek")
    return merged


def load_config(path) -> dict:
    try:
        raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    return sanitize_config(raw)


def build_router(config: dict) -> ProviderRouter:
    providers = {}
    for name, spec in (config.get("providers") or {}).items():
        if not isinstance(spec, dict):
            continue
        if spec.get("enabled") is False:
            providers[name] = {"type": "reserved", "enabled": False}
        else:
            providers[name] = {"type": spec.get("type", "deepseek")}
    return ProviderRouter.from_config(
        {"roles": config.get("roles") or {}, "providers": providers}
    )


class ConfigWatcher:
    """Reads the config file once per mtime change (hot reload, no restart)."""

    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.path = pathlib.Path(path) if path else None
        self._mtime_ns = -1
        self._config = json.loads(json.dumps(DEFAULT_CONFIG))

    def get(self) -> dict:
        if self.path is None or not self.path.exists():
            return json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            mtime_ns = self.path.stat().st_mtime_ns
        except OSError:
            return self._config
        if mtime_ns != self._mtime_ns:
            self._config = load_config(self.path)
            self._mtime_ns = mtime_ns
        return self._config
