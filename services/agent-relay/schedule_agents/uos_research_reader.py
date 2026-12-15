"""Read-only University OS Research reader used by autonomous triggers.

It only calls the existing UOS ``research api --stdin`` bridge with the
read-only ``research_literature_inbox`` action; it never writes UOS state.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys


def _clean_env() -> dict:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_CONFIG_")}


def resolve_uos_paths(env: dict | None = None) -> tuple[str, str]:
    env = env if env is not None else os.environ
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    python = env.get("UOS_PYTHON") or sys.executable
    run_py = env.get("UOS_RUN_PY") or str(repo_root / "systems" / "university-os" / "run.py")
    return python, run_py


def resolve_uos_data_dir(explicit: str | None = None, env: dict | None = None) -> str | None:
    env = env if env is not None else os.environ
    for value in (
        explicit,
        env.get("UNIVERSITY_OS_DATA"),
        env.get("UOS_DATA_DIR"),
        env.get("SCHEDULE_LOOP_WRITEBACK_DIR"),
    ):
        if value:
            return str(value)
    return None


def read_literature_inbox(
    *,
    uos_data_dir: str | None = None,
    limit: int = 10,
    timeout: float = 10.0,
    env: dict | None = None,
) -> dict:
    env_map = env if env is not None else os.environ
    data_dir = resolve_uos_data_dir(uos_data_dir, env_map)
    if not data_dir:
        return {"ok": False, "error": "UOS data dir is not configured", "items": []}
    python, run_py = resolve_uos_paths(env_map)
    if not pathlib.Path(run_py).exists():
        return {"ok": False, "error": "UOS run.py not found", "items": []}
    payload = {
        "action": "research_literature_inbox",
        "payload": {"limit": max(1, min(20, int(limit or 10)))},
    }
    try:
        proc = subprocess.run(
            [
                python, "-X", "utf8", run_py,
                "--data-dir", data_dir, "research", "api", "--stdin",
            ],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_clean_env(),
        )
        envelope = json.loads((proc.stdout or "").strip() or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"ok": False, "error": str(exc)[:200], "items": []}
    if not isinstance(envelope, dict) or envelope.get("ok") is not True:
        return {
            "ok": False,
            "error": str((envelope or {}).get("error") or "UOS research reader rejected")[:200],
            "items": [],
        }
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    return {
        "ok": True,
        "items": data.get("items") if isinstance(data.get("items"), list) else [],
        "total": int(data.get("total") or 0),
    }
