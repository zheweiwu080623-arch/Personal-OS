#!/usr/bin/env python3
"""DSH shim that emits valid event framing with invalid final JSON."""

from __future__ import annotations

import json
import sys


sys.stdin.read()
print(json.dumps({"type": "session", "sessionId": "session-fake-invalid"}))
print(
    json.dumps(
        {
            "type": "status",
            "phase": "turn_end",
            "reason": {"kind": "completed"},
        }
    )
)
print(json.dumps({"type": "final", "text": "not-json"}))
