"""Read-only University OS learning planning-context adapter.

Uses the existing ``learning api --stdin`` bridge with the single read-only
``learning_planning_context`` action.  It never mutates Learning state.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys


def _clean_env() -> dict:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_CONFIG_")
    }


def resolve_uos_paths(env: dict | None = None) -> tuple[str, str]:
    env = env if env is not None else os.environ
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    python = env.get("UOS_PYTHON") or sys.executable
    run_py = env.get("UOS_RUN_PY") or str(
        repo_root / "systems" / "university-os" / "run.py"
    )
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


def read_learning_planning_context(
    *,
    uos_data_dir: str | None = None,
    query: str = "",
    project_id: str = "",
    course_ref: str = "",
    deadline: str = "",
    timeout: float = 20.0,
    env: dict | None = None,
) -> dict:
    env_map = env if env is not None else os.environ
    data_dir = resolve_uos_data_dir(uos_data_dir, env_map)
    if not data_dir:
        return {"ok": False, "error": "UOS data dir is not configured", "data": {}}
    python, run_py = resolve_uos_paths(env_map)
    if not pathlib.Path(run_py).exists():
        return {"ok": False, "error": "UOS run.py not found", "data": {}}
    request = {
        "action": "learning_planning_context",
        "payload": {
            "query": str(query or "")[:2000],
            "project_id": str(project_id or "")[:100],
            "course_ref": str(course_ref or "")[:100],
            "deadline": str(deadline or "")[:80],
        },
    }
    try:
        proc = subprocess.run(
            [
                python, "-X", "utf8", run_py,
                "--data-dir", data_dir, "learning", "api", "--stdin",
            ],
            input=json.dumps(request, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_clean_env(),
        )
        envelope = json.loads((proc.stdout or "").strip() or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"ok": False, "error": str(exc)[:200], "data": {}}
    if not isinstance(envelope, dict) or envelope.get("ok") is not True:
        return {
            "ok": False,
            "error": str(
                (envelope or {}).get("error") or "UOS learning reader rejected"
            )[:200],
            "data": {},
        }
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    return {"ok": True, "data": data}

