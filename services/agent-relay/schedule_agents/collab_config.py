"""Phase C2/C3: collab-config hot reload for the resident loop.

The Cairn config route writes ``apps/cairn/data/collab-config.json``; the loop
runner reads it here by mtime and rebuilds its ``ProviderRouter`` without a
restart.  API keys are only referenced by slot name, never stored in the file.
"""

from __future__ import annotations

import json
import os
import pathlib

from .providers import ProviderRouter

CONFIG_SCHEMA = "personal-os.collab-config.v1"

DEFAULT_CONFIG = {
    "schema": CONFIG_SCHEMA,
    "backend": "local",
    "roles": {"ingest": "deepseek", "planner": "deepseek", "critic": "deepseek", "researcher": "deepseek"},
    "handlers": {"schedule": True, "research": True},
    "policy": {"auto_apply_risk": "LOW", "buffer_minutes": 180},
    "role_prompts": {"ingest": "", "planner": "", "critic": "", "researcher": ""},
    "key_slots": {"deepseek": "SCHEDULE_LOOP_LLM_CMD"},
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


def sanitize_config(raw: dict | None) -> dict:
    """Whitelist-merge raw config into the defaults; unknown keys are dropped."""
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    if not isinstance(raw, dict):
        return merged
    for key, value in raw.items():
        if key not in _ALLOWED_TOP_LEVEL:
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
        self._config = dict(DEFAULT_CONFIG)

    def get(self) -> dict:
        if self.path is None or not self.path.exists():
            return dict(DEFAULT_CONFIG)
        try:
            mtime_ns = self.path.stat().st_mtime_ns
        except OSError:
            return self._config
        if mtime_ns != self._mtime_ns:
            self._config = load_config(self.path)
            self._mtime_ns = mtime_ns
        return self._config
