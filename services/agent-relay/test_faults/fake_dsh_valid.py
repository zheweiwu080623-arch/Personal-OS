#!/usr/bin/env python3
"""Deterministic DSH shim that consumes the staged relative audit bundle."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def main() -> int:
    prompt = sys.stdin.read()
    match = re.search(
        r"relative audit input at (?P<path>\.git/relay-audit/iter-\d+/audit-input\.json)",
        prompt,
    )
    if not match:
        return 2
    audit_input_path = Path(match.group("path"))
    audit_input = json.loads(audit_input_path.read_text(encoding="utf-8"))
    task = audit_input["task"]
    test_result = audit_input["test_result"]
    snapshot = audit_input["audit_snapshot"]
    criteria = task["acceptance_criteria"]
    changed = int(snapshot.get("changed_file_count") or 0)
    if changed == 0:
        changed = len(snapshot.get("changed_files") or [])
    valid = (
        test_result.get("passed") is True
        and snapshot.get("audit_complete") is True
        and changed > 0
        and not snapshot.get("blocking_ignored_files")
    )
    audit = {
        "schema": "agent_relay.audit.v1",
        "verdict": "PASS" if valid else "BLOCKED",
        "summary": "Deterministic review of the staged relative audit bundle.",
        "findings": [],
        "tests_observed": [
            "test-result and sanitized test logs supplied in the review bundle",
            "complete Git manifest and patch supplied in the review bundle",
        ],
        "criteria_evidence": [
            {
                "criterion": criterion,
                "status": "SATISFIED" if valid else "UNKNOWN",
                "evidence_refs": [
                    "audit-input.json",
                    "FILE_MANIFEST.json",
                    "patch.diff",
                ],
            }
            for criterion in criteria
        ],
    }
    print(json.dumps({"type": "session", "sessionId": "session-fake-valid"}))
    print(
        json.dumps(
            {
                "type": "status",
                "phase": "turn_end",
                "reason": {"kind": "completed"},
            }
        )
    )
    print(json.dumps({"type": "final", "text": json.dumps(audit)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
