#!/usr/bin/env python3
"""Deterministic Codex shim for the Phase A pipeline E2E."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def trace(event: str, **fields: object) -> None:
    path_value = os.environ.get("RELAY_PIPELINE_E2E_TRACE")
    if not path_value:
        return
    path = Path(path_value)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "actor": "codex-shim",
        "event": event,
        **fields,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    argv = sys.argv[1:]
    if "--version" in argv:
        print("fake-pipeline-codex 1.0")
        return 0
    prompt = "\n".join(argv)
    match = re.search(r"\[pipeline:(?P<task>[A-Za-z0-9_-]+):r(?P<revision>\d+)\]", prompt)
    if not match:
        return 2
    task_id = match.group("task")
    revision = int(match.group("revision"))
    trace("start", task_id=task_id, revision=revision)
    delay = float(os.environ.get("RELAY_FAKE_PIPELINE_CODEX_SLEEP", "0"))
    if delay:
        time.sleep(delay)
    file_map = {
        "E2E-A": "pipeline-a.txt",
        "E2E-B": "pipeline-b.txt",
        "E2E-C": "pipeline-c.txt",
    }
    relative = file_map.get(task_id, f"{task_id.lower()}.txt")
    path = Path.cwd() / relative
    if task_id == "E2E-A" and revision >= 2:
        path.write_text("A repaired with cited evidence\n", encoding="utf-8")
    else:
        path.write_text(f"{task_id} revision {revision}\n", encoding="utf-8")
    output = None
    if "--output-last-message" in argv:
        index = argv.index("--output-last-message")
        if index + 1 < len(argv):
            output = Path(argv[index + 1])
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            f"Changed {relative} for {task_id} revision {revision}.\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "type": "thread.started",
                "thread_id": f"fake-{task_id}-{revision}",
            }
        )
    )
    print(json.dumps({"type": "turn.started"}))
    print(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        )
    )
    trace("end", task_id=task_id, revision=revision)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
