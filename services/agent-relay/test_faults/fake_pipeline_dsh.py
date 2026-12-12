#!/usr/bin/env python3
"""Deterministic structured reviewer for the Phase A pipeline E2E.

This is a protocol shim, not a substitute for real DSH evidence.
"""

from __future__ import annotations

import json
import os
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
        "actor": "dsh-shim",
        "event": event,
        **fields,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    try:
        sys.stdin.read()
        request = json.loads(
            (Path.cwd() / "review-request.json").read_text(encoding="utf-8")
        )
    except Exception as error:  # noqa: BLE001
        print(str(error), file=sys.stderr)
        return 2
    task_id = request["task_id"]
    revision = int(request["revision"])
    trace(
        "start",
        task_id=task_id,
        revision=revision,
        bundle_hash=request["snapshot_hash"],
    )
    delay = float(os.environ.get("RELAY_FAKE_PIPELINE_DSH_SLEEP", "0"))
    if delay:
        time.sleep(delay)
    changes_required = task_id == "E2E-A" and revision == 1
    findings = []
    if changes_required:
        findings = [
            {
                "severity": "HIGH",
                "file": "snapshot/pipeline-a.txt",
                "line_or_function": "pipeline-a.txt:1",
                "evidence": "The first revision contains only the draft marker.",
                "required_change": "Add the repaired evidence marker.",
                "regression_risk": "Without the repair the acceptance contract is unproven.",
            }
        ]
    criteria = []
    changed_evidence = (
        "snapshot/pipeline-a.txt"
        if task_id == "E2E-A"
        else f"snapshot/pipeline-{task_id.removeprefix('E2E-').lower()}.txt"
    )
    for index, criterion in enumerate(request["acceptance_criteria"]):
        satisfied = not (changes_required and index == 0)
        criteria.append(
            {
                "criterion": criterion,
                "status": "SATISFIED" if satisfied else "UNSATISFIED",
                "evidence_refs": [
                    "review-request.json",
                    changed_evidence,
                    "IMPLEMENTATION_REPORT.md",
                ],
            }
        )
    result = {
        "schema": "agent_relay.review_result.v2",
        "task_id": task_id,
        "revision": revision,
        "snapshot_hash": request["snapshot_hash"],
        "verdict": "CHANGES_REQUIRED" if changes_required else "PASS",
        "summary": (
            "The first revision needs a targeted repair."
            if changes_required
            else "The frozen snapshot and supplied test evidence satisfy the task."
        ),
        "findings": findings,
        "tests_observed": [
            "Targeted test logs are present in test-logs/.",
            "The changed-file patch is present in patch.diff.",
        ],
        "criteria_evidence": criteria,
    }
    print(json.dumps({"type": "session", "sessionId": f"fake-dsh-{task_id}-{revision}"}))
    print(json.dumps({"type": "status", "phase": "turn_end", "reason": {"kind": "completed"}}))
    print(json.dumps({"type": "final", "text": json.dumps(result, ensure_ascii=False)}))
    trace("end", task_id=task_id, revision=revision, verdict=result["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
