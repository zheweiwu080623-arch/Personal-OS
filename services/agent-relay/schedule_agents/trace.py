"""Run trace recorder for the collab hub.

The runner writes ``runs_trace.json`` next to the loop projections; Cairn reads
it with an mtime cache, so the Today hub never needs to open the loop SQLite.
"""

from __future__ import annotations

import json
import pathlib
import time

TRACE_SCHEMA = "personal-os.collab.run-trace.v1"
MAX_RUNS = 50


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def run_stages(result: dict, line: dict, *, risk_level: str | None = None) -> list[dict]:
    """Derive the five lifecycle stages from a process_intake_line result."""
    stages = [
        {
            "stage": "intake_received",
            "status": "done",
            "at": line.get("ts") or now_iso(),
            "duration_ms": 0,
        }
    ]
    if result.get("task_id"):
        stages.append(
            {"stage": "decomposed", "status": "done", "at": now_iso(), "duration_ms": 0}
        )
    if result.get("changeset_id"):
        stages.append(
            {
                "stage": "handler_proposal",
                "status": "done",
                "at": now_iso(),
                "duration_ms": 0,
                "changeset_id": result["changeset_id"],
            }
        )
        stages.append(
            {
                "stage": "validator",
                "status": "done",
                "at": now_iso(),
                "duration_ms": 0,
                "risk_level": risk_level,
            }
        )
        stages.append(
            {
                "stage": "awaiting_approval" if result.get("held") else "applied",
                "status": "done" if not result.get("held") else "waiting",
                "at": now_iso(),
                "duration_ms": 0,
            }
        )
    return stages


class TraceRecorder:
    def __init__(self, max_runs: int = MAX_RUNS) -> None:
        self.max_runs = max_runs
        self.runs: list[dict] = []

    def record(self, run_id: str, result: dict, line: dict, *, risk_level=None, total_ms=0) -> None:
        self.runs.append(
            {
                "run_id": run_id,
                "task_type": line.get("task_type", "schedule"),
                "idempotency_key": line.get("id", run_id),
                "total_ms": int(total_ms),
                "stages": run_stages(result, line, risk_level=risk_level),
            }
        )
        if len(self.runs) > self.max_runs:
            self.runs = self.runs[-self.max_runs :]

    def write(self, path: pathlib.Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": TRACE_SCHEMA,
            "generated_at": now_iso(),
            "runs": self.runs[-10:][::-1],
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
