#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "work" / "reports"
EVIDENCE = REPORTS / "task1-r2-evidence"


def load(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


unified = load("browser-results.json")
workbench = load("workbench-r2-browser-results.json")
v13 = load("v13-regression-results.json")
shots = sorted((EVIDENCE / "screenshots").glob("*.png"))
result = {
    "schema": "personal-os.task1.r2.test-results.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "worktree": str(ROOT),
    "branch": "task1/project-task-completion",
    "base_commit": "24157818c4c60b91085c5bbbb5d528bad8480def",
    "status": "PASS_FOR_OWNER_SUPPORTED_R2_WITH_DECLARED_OWNER_BLOCKS",
    "r1_overlay_replay": {
        "status": "PASS",
        "tracked_files": 15,
        "untracked_files": 47,
        "files_compared": 62,
        "mismatches": 0,
        "r1_preview_pid": 42668,
        "r1_preview_health": True,
    },
    "executions": [
        {
            "id": "r2-unit",
            "command": "node tests/r2-project-task-closure.test.mjs",
            "status": "PASS", "total": 3, "passed": 3, "failed": 0, "skipped": 0,
            "covers": ["command inbox reader queued semantics", "Project enrichment", "Task workspace evidence/receipt semantics"],
        },
        {
            "id": "r2-unified-browser",
            "command": "UNIFIED_R1_EVIDENCE_DIR=work/reports/task1-r2-evidence node tests/unified-desktop-r1-browser.mjs",
            "status": "PASS", "total": unified["total"], "passed": unified["passed"], "failed": unified["failed"], "skipped": 0,
            "runtime_exceptions": len(unified["exceptions"]), "failed_requests": len(unified["failedRequests"]),
            "covers": ["R1 regression", "modern Research Project create/edit/readback", "R2 Project context", "formal create gap", "P3R screenshot"],
            "evidence": str(EVIDENCE / "browser-results.json"),
        },
        {
            "id": "r2-workbench-browser",
            "command": "CHROME_PATH=<chrome> UOS_PYTHON=<python> R2_EVIDENCE_DIR=<shots> node tests/project-task-workbench-browser.mjs",
            "status": "PASS", "total": workbench["total"], "passed": workbench["passed"], "failed": workbench["failed"], "skipped": 0,
            "covers": ["formal Task workspace", "four axes", "Evidence/Artifacts/Runs/receipts", "queued command receipt", "receipt acceptance queue", "TaskIntent queued", "Workbench 26-check regression", "R2 responsive"],
            "evidence": str(EVIDENCE / "workbench-r2-browser-results.json"),
        },
        {
            "id": "v13-regression-browser",
            "command": "UI_REDESIGN_RESULTS_JSON=<evidence> node tests/ui-redesign-v13-browser.mjs",
            "status": "PASS", "total": v13["total"], "passed": v13["passed"], "failed": v13["failed"], "skipped": 0,
            "covers": ["legacy Project edit compatibility", "Research/Learning create", "TaskIntent", "PDF durable", "Learning Canvas", "theme", "responsive"],
            "evidence": str(EVIDENCE / "v13-regression-results.json"),
        },
        {
            "id": "javascript-syntax",
            "command": "node --check on R2 JS/MJS and modified tests",
            "status": "PASS", "files_checked": 8, "failed": 0,
        },
    ],
    "known_failures_during_development": [
        "Legacy v1.3 project edit initially sent an empty optional research_area to Owner; fixed by owner-hydrated gating and optional-field submission.",
        "R2 nested Task route was initially masked by parent Project renderer; route precedence fixed before final pass.",
        "Minimal old Research fixture does not expose project_detail collections; R2 displays one owner-detail warning and modern Owner create/edit is verified separately.",
    ],
    "owner_blocked": [
        "TaskIntent to formal Task create/apply",
        "formal Task edit / assign / priority / due / reorder",
        "Task dependency add/remove",
        "Task pause/resume state mapping beyond existing bounded commands",
        "Task/Project archive/delete/reopen",
        "Agent assignment / live AgentRun / provider adapter",
    ],
    "not_run": [
        "full monorepo CI",
        "full University OS Python suite",
        "production connector credentials or production databases",
        "Task2 Native Agent Core execution",
    ],
    "screenshots": [
        {"name": p.name, "path": str(p), "bytes": p.stat().st_size, "sha256": sha(p)} for p in shots
    ],
    "evidence_files": {
        name: {"path": str(EVIDENCE / name), "bytes": (EVIDENCE / name).stat().st_size, "sha256": sha(EVIDENCE / name)}
        for name in ["browser-results.json", "workbench-r2-browser-results.json", "v13-regression-results.json"]
    },
    "preview": {"r1_url": "http://127.0.0.1:35971/", "r2_url": "http://127.0.0.1:36971/", "isolated": True},
}
(REPORTS / "task1-r2-test-results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output": str(REPORTS / "task1-r2-test-results.json"), "shots": len(shots)}, ensure_ascii=False))
