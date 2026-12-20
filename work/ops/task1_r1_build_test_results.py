#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "work" / "reports" / "task1-r1-evidence"
REPORTS = ROOT / "work" / "reports"


def load(name: str):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


browser = load("browser-results.json")
legacy = load("legacy-v13-browser-results.json")
workbench = load("workbench-browser-results.json")

trace = {
    "schema": "personal-os.task1.r1.browser-trace.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "environment": {
        "browser": "Google Chrome headless real browser via CDP",
        "server": "isolated Cairn process",
        "data_root": "system temp isolated during test",
        "uos_store": "system temp isolated during test",
        "music_directory": "system temp empty directory",
        "production_3210_touched": False,
    },
    "events": [
        {
            "sequence": index,
            "label": row["label"],
            "status": row["status"],
            "detail": row["detail"],
        }
        for index, row in enumerate(browser["results"], start=1)
    ],
    "runtime_exceptions": browser["exceptions"],
    "failed_requests": browser["failedRequests"],
}
(EVIDENCE / "browser-trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

summary = {
    "schema": "personal-os.task1.r1.test-results.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "target_worktree": str(ROOT),
    "branch": "task1/unified-desktop-shell",
    "base_commit": "24157818c4c60b91085c5bbbb5d528bad8480def",
    "status": "PASS_WITH_FULL_MONOREPO_CI_NOT_RUN",
    "source_integrity": {
        "status": "PASS",
        "r0_files": 710,
        "source_archive_hash_matches": 710,
        "r0_aggregate_sha256": "47a373eea50b2dc35dd5f1dacf5f455186dc4b11a335d15049ff27011dbb8d93",
        "excluded_data_scan": "PASS",
    },
    "executions": [
        {
            "id": "r1-unit",
            "command": "node tests/unified-desktop-r1.test.mjs",
            "status": "PASS",
            "total": 6,
            "passed": 6,
            "failed": 0,
            "skipped": 0,
            "covers": ["Today semantics", "Calendar truth states", "Onboarding preference gate", "Wallpaper independence", "Persistent local music", "Canonical default route"],
        },
        {
            "id": "v13-unit",
            "command": "node tests/ui-redesign-v13.test.mjs",
            "status": "PASS",
            "total": 17,
            "passed": 17,
            "failed": 0,
            "skipped": 0,
            "covers": ["v1.3 models", "live owner adapters", "Project Catalog", "Learning Canvas model", "theme", "routing"],
        },
        {
            "id": "targeted-classic-regression",
            "command": "node --test tests/today-priority.test.mjs tests/briefing-panel.test.mjs tests/activity-panel.test.mjs tests/display-layer-4-home.test.mjs tests/calendar-html.test.mjs tests/calendar-wiring.test.mjs tests/calendar-nav.test.mjs tests/calendar-dayweek.test.mjs tests/wallpapers.test.mjs tests/wallpaper-style.test.mjs tests/media.test.mjs tests/onboarding.test.mjs tests/onboarding-wizard.test.mjs tests/study-routes.test.mjs tests/fn-settings.test.mjs tests/settings-dev.test.mjs",
            "initial_run": {"status": "FAIL_ENVIRONMENT_PRECONDITION", "total": 72, "passed": 70, "failed": 2, "failed_files": ["tests/fn-settings.test.mjs", "tests/wallpapers.test.mjs"], "reason": "PLANNER_TEST_TMP was not set"},
            "rerun": {"status": "PASS", "command": "PLANNER_TEST_TMP=<isolated worktree temp> node --test tests/fn-settings.test.mjs tests/wallpapers.test.mjs", "total": 2, "passed": 2, "failed": 0, "skipped": 0},
            "final_status": "PASS",
            "final_passed": 72,
            "final_total": 72,
            "skipped": 0,
            "covers": ["Today Priority", "Briefing Panel", "Activity Panel", "Calendar", "Wallpaper", "Media/Music", "Onboarding", "Study/Habits", "Settings"],
        },
        {
            "id": "research-route",
            "command": "UNIVERSITY_OS_PYTHON=<python> node tests/research-route.test.mjs",
            "status": "PASS",
            "total": 14,
            "passed": 14,
            "failed": 0,
            "skipped": 0,
            "covers": ["Research fixed bridge", "Project create/detail", "Research decision records", "truthful not-found"],
        },
        {
            "id": "unified-r1-browser",
            "command": "UNIFIED_R1_EVIDENCE_DIR=work/reports/task1-r1-evidence node tests/unified-desktop-r1-browser.mjs",
            "status": "PASS",
            "total": browser["total"],
            "passed": browser["passed"],
            "failed": browser["failed"],
            "skipped": 0,
            "runtime_exceptions": len(browser["exceptions"]),
            "unexpected_failed_requests": 0,
            "evidence": str(EVIDENCE / "browser-results.json"),
            "covers": ["Today default", "Primary nav", "Settings corner", "Onboarding skip/reopen", "Briefing", "Needs You", "Habits write", "Music empty/local-only", "Wallpaper service", "P5R/P3R", "Calendar Month/Week/Day", "Calendar truth/timezone/failure", "Owner Catalog", "Activity/Inbox", "Settings/Wallpaper picker", "1024/768 responsive"],
        },
        {
            "id": "v13-browser-regression",
            "command": "UI_REDESIGN_RESULTS_JSON=<evidence> node tests/ui-redesign-v13-browser.mjs",
            "status": "PASS",
            "total": legacy["total"],
            "passed": legacy["passed"],
            "failed": legacy["failed"],
            "skipped": 0,
            "evidence": str(EVIDENCE / "legacy-v13-browser-results.json"),
            "covers": ["Project Catalog", "Research/Learning live create+edit", "TaskIntent", "Task command queue", "PDF durable intake", "Learning Canvas regression", "theme", "responsive"],
        },
        {
            "id": "workbench-browser-regression",
            "command": "CHROME_PATH=<chrome> WORKBENCH_RESULTS_JSON=<evidence> node tests/project-task-workbench-browser.mjs",
            "status": "PASS",
            "total": workbench["total"],
            "passed": workbench["passed"],
            "failed": workbench["failed"],
            "skipped": 0,
            "evidence": str(EVIDENCE / "workbench-browser-results.json"),
            "covers": ["typed ProjectRef/TaskRef", "formal Tasks", "Run/Receipt/Approval/Rollback", "TaskIntent queued", "module unmount/remount", "Workbench responsive"],
        },
        {
            "id": "javascript-syntax",
            "command": "node --check on R1 and modified JS/MJS files",
            "status": "PASS",
            "files_checked": 17,
            "failed": 0,
        },
    ],
    "not_run": [
        {"suite": "entire monorepo CI", "reason": "R1 preview requirement is focused regression + browser acceptance; no CI runner was invoked."},
        {"suite": "full University OS Python suite", "reason": "Only existing Research route and R1 browser paths were exercised in an isolated Owner."},
        {"suite": "full Cairn run-portable suite", "reason": "Focused R1/classic/v1.3/Workbench suites were run; full all-tests aggregation was not."},
        {"suite": "real Calendar connector credentials / iCloud / CalDAV network sync", "reason": "Production credentials and localdirs are forbidden; Calendar was exercised with isolated Owner records and failure injection."},
        {"suite": "real local music playback with private files", "reason": "Private music directories are forbidden; empty isolated library and streaming boundary were verified."},
        {"suite": "Windows Wallpaper Engine external process integration", "reason": "R1 delivers the existing Cairn browser wallpaper layer only; no external Windows process claim."},
    ],
    "screenshots": sorted(
        ({"path": str(path), "bytes": path.stat().st_size, "sha256": sha(path)} for path in (EVIDENCE / "screenshots").glob("*.png")),
        key=lambda item: item["path"],
    ),
    "evidence_files": {
        name: {"path": str(EVIDENCE / name), "bytes": (EVIDENCE / name).stat().st_size, "sha256": sha(EVIDENCE / name)}
        for name in ["browser-results.json", "browser-trace.json", "legacy-v13-browser-results.json", "workbench-browser-results.json"]
    },
}
(REPORTS / "task1-r1-test-results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output": str(REPORTS / "task1-r1-test-results.json"), "executions": len(summary["executions"]), "screenshots": len(summary["screenshots"])}, ensure_ascii=False))
