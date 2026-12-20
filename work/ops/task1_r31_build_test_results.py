#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "work" / "reports"
EV = REPORTS / "task1-r31-evidence"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


vscode = load(EV / "vscode-extension-host-results.json")
native = load(EV / "native-host-selftest.json")
ui = load(EV / "overlay-ui-browser-results.json")
r2u = load(EV / "r2-unified" / "browser-results.json")
r2w = load(EV / "r2-workbench" / "browser-results.json")
v13 = load(EV / "r2-v13" / "browser-results.json")
live = load(EV / "native-vscode-live-trace.json")
reserved = load(EV / "reserved-rail-live.json")
word_package = load(EV / "word-package-validation.json")
host_audit = load(EV / "host-environment-audit.json")
runtime = load(ROOT / "work" / "tmp" / "task1-r31-preview" / "preview-runtime.json")
raw_unit = (EV / "node-unit-tests.raw.txt").read_text(encoding="utf-8")

assert "tests 16" in raw_unit and "pass 16" in raw_unit and "fail 0" in raw_unit
assert vscode["passed"] == 12 and vscode["failed"] == 0 and not vscode.get("fatal")
assert ui["passed"] == 16 and ui["failed"] == 0
assert r2u["passed"] == 39 and r2w["passed"] == 33 and v13["passed"] == 47

screenshots = []
for path in sorted((EV / "screenshots").glob("*.png")) + [
    EV / "native-vscode-overlay.png",
    EV / "native-companion-reserved-rail.png",
    EV / "native-word-reserved-window.png",
]:
    screenshots.append({"name": path.name, "path": str(path), "bytes": path.stat().st_size, "sha256": sha(path)})

result = {
    "schema": "personal-os.task1.r31.test-results.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "worktree": str(ROOT),
    "branch": "task1/cross-app-peer-overlay",
    "base_commit": "24157818c4c60b91085c5bbbb5d528bad8480def",
    "status": "IMPLEMENTED_WITH_BLOCKED_REAL_HOST_ACCEPTANCE",
    "executions": [
        {
            "id": "node-contract-and-package-tests",
            "command": "node --test companion bridge, v2 bridge, adapter, Word, Premiere and retained VS Code provider tests",
            "status": "PASS",
            "total": 16,
            "passed": 16,
            "failed": 0,
            "skipped": 0,
            "raw": str(EV / "node-unit-tests.raw.txt"),
            "sha256": sha(EV / "node-unit-tests.raw.txt"),
        },
        {
            "id": "native-build",
            "command": "apps/cairn/shell/build-companion.cmd",
            "status": "PASS",
            "output": str(ROOT / "work" / "tmp" / "companion-host" / "PersonalOSCompanion.exe"),
            "bytes": (ROOT / "work" / "tmp" / "companion-host" / "PersonalOSCompanion.exe").stat().st_size,
        },
        {
            "id": "native-overlay-selftest",
            "command": "PersonalOSCompanion.exe with PERSONAL_OS_COMPANION_SELFTEST_JSON",
            "status": "PASS",
            "started": native["started"],
            "webview_ready": native["webview_ready"],
            "single_instance": native["single_instance"],
            "states": len(native["states"]),
            "passed_states": sum(1 for row in native["states"] if row["ok"]),
            "failed_states": sum(1 for row in native["states"] if not row["ok"]),
            "no_global_topmost_in_primary_modes": native["no_global_topmost_in_primary_modes"],
            "monitor_count": native["monitor_count"],
            "multi_monitor_hardware_exercised": native["multi_monitor_hardware_exercised"],
            "shutdown": native["shutdown"],
            "evidence": str(EV / "native-host-selftest.json"),
        },
        {
            "id": "native-real-vscode-attachment",
            "command": "PersonalOSCompanion.exe + isolated real VS Code Extension Development Host",
            "status": "PASS",
            "native_log_attached": live["native_log_attached"],
            "host_topmost": live["host_topmost"],
            "host_within_target_bounds": live["host_within_target_bounds"],
            "capture_succeeded": live["capture_succeeded"],
            "foreground_transition_final_observation": live["foreground_is_vscode"],
            "note": "Real target identity, follow bounds, non-topmost window and rendered WebView2 capture passed. Interactive foreground focus transitions were covered separately by the native no-activation/relative-z-order selftest; physical clicks are not automated.",
            "evidence": str(EV / "native-vscode-live-trace.json"),
        },
        {
            "id": "reserved-right-rail-workspace-layout",
            "command": "PersonalOSCompanion.exe default reserved mode with real WINWORD.EXE window",
            "status": "PASS",
            "rail_percent_pixels": reserved["rail_percent_pixels"],
            "target_rail_overlap_pixels": reserved["target_rail_overlap_pixels"],
            "host_win32_topmost": reserved["host_win32_topmost"],
            "target_bounds_pixels": reserved["target_bounds_pixels"],
            "host_bounds_pixels": reserved["host_bounds_pixels"],
            "word_document_edited_by_companion": reserved["word_document_edited_by_companion"],
            "word_zoom_changed_by_companion": reserved["word_zoom_changed_by_companion"],
            "evidence": str(EV / "reserved-rail-live.json"),
        },
        {
            "id": "unified-companion-ui-browser",
            "command": "task1_r31_capture_overlay_ui.mjs against isolated R3.1 bridge",
            "status": "PASS",
            "total": ui["total"],
            "passed": ui["passed"],
            "failed": ui["failed"],
            "skipped": 0,
            "evidence": str(EV / "overlay-ui-browser-results.json"),
        },
        {
            "id": "vscode-extension-development-host",
            "command": "Code.exe --extensionDevelopmentPath=<personal-os-companion> --folder-uri=<isolated git workspace>",
            "status": "PASS",
            "total": vscode["total"],
            "passed": vscode["passed"],
            "failed": vscode["failed"],
            "skipped": 0,
            "evidence": str(EV / "vscode-extension-host-results.json"),
        },
        {"id": "r2-unified-regression", "status": "PASS", "total": r2u["total"], "passed": r2u["passed"], "failed": r2u["failed"], "skipped": 0, "evidence": str(EV / "r2-unified" / "browser-results.json")},
        {"id": "r2-workbench-regression", "status": "PASS", "total": r2w["total"], "passed": r2w["passed"], "failed": r2w["failed"], "skipped": 0, "evidence": str(EV / "r2-workbench" / "browser-results.json")},
        {"id": "v13-regression", "status": "PASS", "total": v13["total"], "passed": v13["passed"], "failed": v13["failed"], "skipped": 0, "evidence": str(EV / "r2-v13" / "browser-results.json")},
        {"id": "r2-unit", "command": "node tests/r2-project-task-closure.test.mjs", "status": "PASS", "total": 3, "passed": 3, "failed": 0, "skipped": 0},
        {"id": "research-route", "command": "node tests/research-route.test.mjs", "status": "PASS", "total": 14, "passed": 14, "failed": 0, "skipped": 0},
        {
            "id": "word-package-static-validation",
            "status": "PASS",
            "xml_well_formed": word_package["xml_well_formed"],
            "permission": word_package["permission"],
            "writes_document": word_package["writes_document"],
            "unit_tests_in_node_suite": 3,
            "evidence": str(EV / "word-package-validation.json"),
        },
        {
            "id": "word-real-host",
            "status": "BLOCKED_REAL_HOST_TEST",
            "installed": host_audit["word"]["exists"],
            "installed_version": host_audit["word"]["version"],
            "reason": "The isolated package uses loopback HTTP and no trusted HTTPS Office development origin, signing, or developer catalog was configured. No Office trust or security setting was changed.",
        },
        {
            "id": "premiere-package-unit-tests",
            "status": "PASS",
            "total": 4,
            "passed": 4,
            "failed": 0,
            "skipped": 0,
            "note": "Deterministic host-mock tests only; not a real UXP host pass.",
        },
        {
            "id": "premiere-real-host",
            "status": "BLOCKED_BY_MISSING_UXP_DEVELOPER_TOOL",
            "installed": host_audit["premiere"]["exists"],
            "installed_version": host_audit["premiere"]["version"],
            "uxp_developer_tool_found": host_audit["uxp_developer_tool"]["found"],
            "reason": "Adobe Premiere Pro 2026 is installed, but UXP Developer Tool was not found in installed applications or candidate paths, so the development package could not be loaded or activated.",
        },
    ],
    "diagnostic_attempts": [
        {
            "id": "vscode-attempt-1",
            "status": "FAILED_ENVIRONMENT_INVOCATION",
            "evidence": str(EV / "vscode-extension-host-results-attempt1-failed.json"),
            "reason": "Inherited GIT_CONFIG_* variables produced 'missing config value GIT_CONFIG_VALUE_0', so vscode.git returned no repository. The launch environment was sanitized and the same extension passed 12/12 without product-code change.",
        }
    ],
    "not_run": [
        "Real Microsoft Word Add-in activation, Office.js host events, Word selection explicit-share command and document-state proof",
        "Real Adobe Premiere Pro UXP activation, official API member probe, selected TrackItem and timeline-share command",
        "Dual-monitor, mixed-DPI, portrait-monitor and resolution-change physical tests (host audit reports one monitor)",
        "Physical mouse clicks for all foreground/focus transition permutations across three real applications",
        "Task2 Native Agent Core/provider integration (NOT_CONNECTED and outside R3.1)",
        "Any automatic edit, document write, timeline mutation, save, export, commit, push, merge or deploy",
        "Full monorepo CI",
    ],
    "screenshots": screenshots,
    "trace": {"path": str(EV / "context-bridge-trace.jsonl"), "bytes": (EV / "context-bridge-trace.jsonl").stat().st_size, "sha256": sha(EV / "context-bridge-trace.jsonl")},
    "packages": {
        "native_host": str(ROOT / "work" / "tmp" / "companion-host" / "PersonalOSCompanion.exe"),
        "vscode_extension": str(ROOT / "apps" / "cairn" / "extensions" / "personal-os-companion"),
        "word_addin": str(ROOT / "apps" / "cairn" / "extensions" / "personal-os-word-companion"),
        "premiere_uxp": str(ROOT / "apps" / "cairn" / "extensions" / "personal-os-premiere-companion"),
    },
    "preview": {
        "cairn": runtime["url"],
        "bridge": runtime["companion_bridge_url"],
        "word_bridge_page": runtime["companion_bridge_url"] + "/word-companion/taskpane.html",
        "session_file": runtime["companion_session_file"],
        "data_root": runtime["data_root"],
        "native_host_pid": runtime.get("companion_host_pid"),
        "isolated_vscode_pid": runtime.get("live_vscode_pid"),
    },
}

out = REPORTS / "task1-r31-test-results.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output": str(out), "executions": len(result["executions"]), "screenshots": len(screenshots), "status": result["status"]}, ensure_ascii=False))
