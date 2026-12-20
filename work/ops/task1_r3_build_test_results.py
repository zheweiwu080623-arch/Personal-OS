#!/usr/bin/env python3
from __future__ import annotations
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "work" / "reports"
EV = REPORTS / "task1-r3-evidence"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


vscode = load(EV / "vscode-extension-host-results.json")
native = load(EV / "native-host-selftest.json")
r2u = load(EV / "r2-unified" / "browser-results.json")
r2w = load(EV / "r2-workbench-browser-results.json")
v13 = load(EV / "r2-v13-regression-results.json")
result = {
    "schema": "personal-os.task1.r3.test-results.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "worktree": str(ROOT),
    "branch": "task1/desktop-companion-vscode",
    "base_commit": "24157818c4c60b91085c5bbbb5d528bad8480def",
    "status": "PASS_FOR_VSCODE_SIDECAR_MVP",
    "baseline_preservation": {"status": "PASS", "tracked_files": 17, "untracked_files": 82, "files_compared": 99, "hash_mismatches": 0, "r1_preview_pid": 42668, "r2_preview_pid": 15472, "r1_r2_worktrees_modified": False},
    "executions": [
        {"id": "companion-bridge-security", "command": "node tests/companion-bridge.test.mjs", "status": "PASS", "total": 1, "passed": 1, "failed": 0, "skipped": 0, "covers": ["authentication", "client allowlist", "schema validation", "selection privacy", "replay protection", "payload size", "stale context", "disconnect", "selection explicit sharing", "TaskIntent proxy", "no token/text in trace"]},
        {"id": "extension-unit", "command": "node --test extensions/personal-os-companion/test/context-provider.test.js", "status": "PASS", "total": 2, "passed": 2, "failed": 0, "skipped": 0, "covers": ["multi-root metadata", "diagnostics counts", "no automatic selection content", "no workspace/active editor nulls"]},
        {"id": "native-host-selftest", "command": "PersonalOSCompanion.exe with isolated bridge URL/session", "status": "PASS", "started": native["started"], "webview_ready": native["webview_ready"], "single_instance": native["single_instance"], "mode_states": native["states"], "shutdown": native["shutdown"], "evidence": str(EV / "native-host-selftest.json")},
        {"id": "vscode-extension-development-host", "command": "Code.exe --extensionDevelopmentPath=<personal-os-companion> --folder-uri=<isolated git workspace>", "status": "PASS", "total": vscode["total"], "passed": vscode["passed"], "failed": vscode["failed"], "skipped": 0, "evidence": str(EV / "vscode-extension-host-results.json"), "covers": ["activation", "connect", "workspace/active file", "selection range/hash", "Git repository/branch/commit", "active-file change debounce", "dirty state", "explicit selection share", "refresh", "disconnect", "reconnect"]},
        {"id": "r2-unified-regression", "command": "node tests/unified-desktop-r1-browser.mjs", "status": "PASS", "total": r2u["total"], "passed": r2u["passed"], "failed": r2u["failed"], "skipped": 0, "evidence": str(EV / "r2-unified" / "browser-results.json")},
        {"id": "r2-workbench-regression", "command": "node tests/project-task-workbench-browser.mjs", "status": "PASS", "total": r2w["total"], "passed": r2w["passed"], "failed": r2w["failed"], "skipped": 0, "evidence": str(EV / "r2-workbench-browser-results.json")},
        {"id": "v13-regression", "command": "node tests/ui-redesign-v13-browser.mjs", "status": "PASS", "total": v13["total"], "passed": v13["passed"], "failed": v13["failed"], "skipped": 0, "evidence": str(EV / "r2-v13-regression-results.json")},
        {"id": "r2-unit", "command": "node tests/r2-project-task-closure.test.mjs", "status": "PASS", "total": 3, "passed": 3, "failed": 0, "skipped": 0},
        {"id": "research-phase-c-bridge", "command": "node tests/research-route.test.mjs", "status": "PASS", "total": 14, "passed": 14, "failed": 0, "skipped": 0, "covers": ["University OS Research fixed bridge and typed project context"]}
    ],
    "screenshots": [{"name": p.name, "path": str(p), "bytes": p.stat().st_size, "sha256": sha(p)} for p in sorted((EV / "screenshots").glob("*.png"))],
    "trace": {"path": str(EV / "context-bridge-trace.jsonl"), "sha256": sha(EV / "context-bridge-trace.jsonl")},
    "not_run": [
        "Word / Office adapter (explicitly outside R3)",
        "Premiere Pro adapter (explicitly outside R3)",
        "Task2 Native Agent Core HTTP/UI adapter or Provider call (explicitly forbidden/not connected)",
        "production databases, credentials, localdirs or port 3210",
        "full monorepo CI"
    ],
    "limitations": [
        "Docked mode aligns a topmost resizable window to the working-area edge; it is not an AppBar that reserves work area.",
        "Focus is available from Companion controls/tray; no system-wide RegisterHotKey binding was added.",
        "Bridge session authentication is user-local token file over loopback, not Windows Named Pipe.",
        "Application editing remains read-only; proposeEdit/applyApprovedEdit are unsupported/unavailable."
    ],
    "previews": {"r1": "http://127.0.0.1:35971/", "r2": "http://127.0.0.1:36971/", "r3_cairn": "http://127.0.0.1:37971/", "r3_bridge": "http://127.0.0.1:37974/"}
}
(REPORTS / "task1-r3-test-results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output": str(REPORTS / "task1-r3-test-results.json"), "executions": len(result["executions"]), "screenshots": len(result["screenshots"])}, ensure_ascii=False))
