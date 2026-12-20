#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "work" / "task-branches" / "unified-desktop-shell"
DESKTOP = ROOT / "work" / "task-branches" / "desktop-product-completion"
R0 = ROOT / "work" / "reports" / "task1-r0-provenance-manifest.json"
R0_SNAPSHOT = ROOT / "work" / "provenance-freeze" / "cairn-classic-ui" / "snapshot"
OUTPUT = TARGET / "work" / "reports" / "task1-r1-restoration-manifest.json"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(path), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


r0 = json.loads(R0.read_text(encoding="utf-8"))
r0_by_path = {entry["relative_path"]: entry for entry in r0["files"]}
aggregate = hashlib.sha256()
for entry in sorted(r0["files"], key=lambda item: item["relative_path"]):
    aggregate.update(f"{entry['sha256']}  {entry['relative_path']}\n".encode("utf-8"))

entries: list[dict[str, object]] = []


def add(
    target_rel: str,
    *,
    classification: str,
    source_kind: str,
    source_rel: str | None = None,
    status: str = "created",
    selected_hunks: list[str] | None = None,
    dependencies: list[str] | None = None,
    tests: list[str] | None = None,
    rationale: str,
    risk: str,
    rollback: str,
    intentional_modification: bool = False,
):
    target = TARGET / target_rel
    source = None
    if source_kind == "desktop":
        source = DESKTOP / (source_rel or target_rel)
    elif source_kind == "r0":
        source = R0_SNAPSHOT / (source_rel or target_rel)
    entries.append(
        {
            "target_path": target_rel,
            "target_status": status,
            "classification": classification,
            "source_kind": source_kind,
            "source_path": str(source) if source else None,
            "source_worktree": str(DESKTOP if source_kind == "desktop" else TARGET),
            "source_branch": "task1/desktop-product-completion" if source_kind == "desktop" else "task1/unified-desktop-shell",
            "source_commit": "24157818c4c60b91085c5bbbb5d528bad8480def" if source_kind in {"desktop", "r0", "base"} else None,
            "source_git_status": "untracked" if target_rel.endswith("live.js") and source_kind == "desktop" else "working-copy-delta" if source_kind == "desktop" else "frozen-snapshot" if source_kind == "r0" else "base-commit",
            "source_sha256": sha(source) if source and source.exists() else None,
            "target_sha256": sha(target),
            "selected_hunks": selected_hunks or [],
            "integration_method": {
                "desktop": "selective_copy_then_reviewed_modification" if intentional_modification else "byte_copy",
                "r0": "already_present_in_base_commit_and_hash_matched",
                "base": "reviewed_modification_against_base_commit",
                "new": "new_r1_source",
            }[source_kind],
            "intentional_modification": intentional_modification,
            "dependencies": dependencies or [],
            "owner_api_contract": "Existing Cairn / University OS / Workspace APIs only; no new Owner schema or database.",
            "related_tests": tests or [],
            "rationale": rationale,
            "risk": risk,
            "rollback_reference": rollback,
        }
    )


# v1.3 / Desktop Product candidate files.
add("apps/cairn/public/v13/app.js", classification="R1_REQUIRED", source_kind="desktop", status="copied-and-modified", intentional_modification=True,
    selected_hunks=["live/demo gating and owner-backed routes", "R1 unified route hydration, Today/Calendar/Settings/Onboarding hooks"],
    dependencies=["v13/today.js", "v13/calendar.js", "v13/wallpaper-engine.js", "v13/music-service.js"],
    tests=["tests/unified-desktop-r1.test.mjs", "tests/unified-desktop-r1-browser.mjs", "tests/ui-redesign-v13-browser.mjs"],
    rationale="Carries verified owner-backed v1.3 functionality and becomes the single Shell controller.",
    risk="Large controller file; legacy routes remain for recovery.", rollback="Restore base 2415781 file or R0 report snapshot.")
add("apps/cairn/public/v13/pages.js", classification="R1_REQUIRED", source_kind="desktop", status="copied", tests=["tests/ui-redesign-v13.test.mjs", "tests/ui-redesign-v13-browser.mjs"], rationale="Verified live Catalog/Home/Tasks/Inbox and capability boundaries.", risk="Contains explicit demo pages behind demo gating.", rollback="Restore base file.")
add("apps/cairn/public/v13/shell.js", classification="R1_REQUIRED", source_kind="desktop", status="copied-and-modified", intentional_modification=True, selected_hunks=["single primary nav Today/Calendar/Projects/Activity", "corner Settings entry", "remove page-owned background layer"], dependencies=["v13/wallpaper-engine.js"], tests=["tests/unified-desktop-r1-browser.mjs"], rationale="Implements approved D0 navigation and global service boundary.", risk="Existing visual tests updated to new navigation.", rollback="Restore base shell.")
add("apps/cairn/public/v13/learning-canvas.js", classification="EXISTING_CAPABILITY", source_kind="desktop", status="copied", tests=["tests/ui-redesign-v13-browser.mjs"], rationale="Preserve verified PDF durable boundary and interactive Learning Canvas without expanding contracts.", risk="Non-PDF cells remain explicitly local/demo.", rollback="Restore base file.")
add("apps/cairn/public/v13/live.js", classification="R1_REQUIRED", source_kind="desktop", status="copied-from-untracked", tests=["tests/ui-redesign-v13.test.mjs", "tests/ui-redesign-v13-browser.mjs"], rationale="Owner-backed Project/Task/Inbox adapter verified by Preview.", risk="Source was untracked in desktop worktree; content now has target hash.", rollback="Remove new file.")
add("apps/cairn/public/v13.css", classification="R1_REQUIRED", source_kind="desktop", status="copied-and-modified", intentional_modification=True, selected_hunks=["v1.3 readability baseline", "R1 Today/Calendar/global Wallpaper/Settings/Onboarding components", "responsive rules"], tests=["tests/unified-desktop-r1-browser.mjs"], rationale="Builds unified visual system on v1.3 tokens plus classic identity.", risk="CSS remains a large single file; scoped classic settings bridge prevents full classic overwrite.", rollback="Restore base v13.css.")
add("apps/cairn/public/redesign.html", classification="R1_REQUIRED", source_kind="desktop", status="copied-and-modified", intentional_modification=True, rationale="Unified Shell entry metadata and cache version.", risk="Classic recovery links remain intentionally reachable.", rollback="Restore base page.")
add("apps/cairn/public/v13/model.js", classification="R1_REQUIRED", source_kind="base", status="modified", intentional_modification=True, selected_hunks=["Today default route", "Today and Calendar route discovery"], tests=["tests/unified-desktop-r1.test.mjs"], rationale="Canonical default is Today after D0 approval.", risk="Legacy callers relying on empty hash Projects must use explicit #/projects.", rollback="Restore base line.")
add("apps/cairn/public/v13/today.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="Restores real Briefing, Priority, Needs You, Observed/System Handled/Next using existing APIs.", risk="Presentation adapter must remain tolerant of missing fields and never infer.", rollback="Remove new file and route.")
add("apps/cairn/public/v13/calendar.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="Restores Month/Week/Day from Calendar Owner with explicit truth/freshness/timezone.", risk="Own new renderer uses existing Calendar APIs and does not include every classic connector control.", rollback="Remove new file and route.")
add("apps/cairn/public/v13/wallpaper-engine.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="Desktop-level browser wallpaper service independent from routes and Calendar.", risk="Browser wallpaper layer only; not Windows Wallpaper Engine process integration.", rollback="Remove service and restore theme-only background.")
add("apps/cairn/public/v13/music-service.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="Local-only audio runtime persists across route changes.", risk="Isolated preview starts with no private music ownership.", rollback="Remove service.")
add("apps/cairn/public/v13/onboarding.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="True first-run gate backed by preferences with skip/resume/reopen.", risk="Completion depends on existing pref semantics.", rollback="Remove route and gate.")
add("apps/cairn/public/v13/settings.js", classification="R1_REQUIRED", source_kind="new", status="created", rationale="Adapter mounts existing classic Settings module and Wallpaper picker inside unified Shell.", risk="Classic panel callback coverage is adapter-limited.", rollback="Remove adapter route.")
add("apps/cairn/public/index.html", classification="R1_REQUIRED", source_kind="base", status="modified", intentional_modification=True, selected_hunks=["default redirect #/projects -> #/today"], tests=["tests/unified-desktop-r1-browser.mjs"], rationale="Makes Today the default root while retaining classic recovery query behavior.", risk="Classic ?tab=today|calendar remains recovery only.", rollback="Restore #/projects.")

# Hunk replays from mixed dirty files.
add("apps/cairn/server.mjs", classification="MIXED_REVIEW_REQUIRED", source_kind="desktop", status="selected-hunk-replay", intentional_modification=True,
    selected_hunks=["pushItemToPlanner event: use store.upsertConnectorEvent when source/external_id are present"],
    tests=["tests/unified-desktop-r1-browser.mjs"], rationale="Preserve authoritative connector event upsert semantics needed by Calendar.", risk="Other staged Winter/intake server changes were rejected.", rollback="Remove four-line upsert branch.")
add("apps/cairn/lib/routes/learning.mjs", classification="MIXED_REVIEW_REQUIRED", source_kind="desktop", status="selected-hunk-replay", intentional_modification=True,
    selected_hunks=["import basename", "GET /api/learning/materials/:id/file bounded durable-file route only"],
    tests=["tests/ui-redesign-v13-browser.mjs"], rationale="Preserve already implemented PDF durable intake/reopen boundary.", risk="Winter staged actions were not copied.", rollback="Remove selected hunk.")

# Classic/R0 capability sources present in base and byte-matched to R0.
for rel in [
    "apps/cairn/public/attention-band.js",
    "apps/cairn/public/briefing-panel.js",
    "apps/cairn/public/activity-panel.js",
    "apps/cairn/public/attention-contract.js",
    "apps/cairn/public/display-layer-3.css",
    "apps/cairn/public/display-layer-4.css",
    "apps/cairn/public/display-layer-4-briefing.css",
    "apps/cairn/public/display-layer-4-activity.css",
    "apps/cairn/modules/today-priority/view.js",
    "apps/cairn/modules/today-priority/module.json",
    "apps/cairn/modules/daily-brief/view.js",
    "apps/cairn/modules/settings/panel.js",
    "apps/cairn/modules/onboarding/view.js",
    "apps/cairn/modules/onboarding/wizard.js",
]:
    r0_rel = rel.removeprefix("apps/cairn/")
    add(rel, classification="R1_REQUIRED", source_kind="r0", source_rel=r0_rel, status="existing-base-byte-match",
        tests=["tests/unified-desktop-r1.test.mjs", "tests/unified-desktop-r1-browser.mjs"],
        rationale="Classic capability source was already present in base commit and matches R0 provenance.", risk="Classic modules retain lifecycle constraints; adapters isolate mount behavior.", rollback="Base content unchanged.")

# Tests, preview commands, docs/evidence.
for rel, kind, rationale in [
    ("apps/cairn/tests/ui-redesign-v13.test.mjs", "EXISTING_CAPABILITY", "Verified v1.3 unit regression retained."),
    ("apps/cairn/tests/ui-redesign-v13-browser.mjs", "R1_REQUIRED", "Updated default root expectation to Today and first-run gate; retains all 47 legacy checks."),
    ("apps/cairn/tests/research-route.test.mjs", "EXISTING_CAPABILITY", "Desktop verified UOS run.py path fix copied byte-for-byte."),
    ("apps/cairn/tests/unified-desktop-r1.test.mjs", "R1_REQUIRED", "R1 pure contracts for routes, Today, Calendar truth, onboarding, wallpaper independence, music."),
    ("apps/cairn/tests/unified-desktop-r1-browser.mjs", "R1_REQUIRED", "Isolated real Chrome acceptance for R1."),
    ("work/ops/task1-r1-preview-start.ps1", "R1_REQUIRED", "Isolated loopback-only preview starter with empty music and local wallpaper roots."),
    ("work/ops/task1-r1-preview-stop.ps1", "R1_REQUIRED", "Stops only the R1 preview pid recorded in its isolated runtime file."),
]:
    is_desktop = rel in {
        "apps/cairn/tests/ui-redesign-v13.test.mjs",
        "apps/cairn/tests/ui-redesign-v13-browser.mjs",
        "apps/cairn/tests/research-route.test.mjs",
    }
    if rel.startswith("work/ops/"):
        source_kind = "new"
    elif is_desktop:
        source_kind = "desktop"
    else:
        source_kind = "new"
    add(rel, classification=kind, source_kind=source_kind, status="copied-and-preserved" if is_desktop and rel != "apps/cairn/tests/ui-redesign-v13-browser.mjs" else "copied-and-updated" if rel.endswith("ui-redesign-v13-browser.mjs") else "created", intentional_modification=rel.endswith("ui-redesign-v13-browser.mjs") or rel.startswith("work/ops/"), rationale=rationale, risk="Test and preview artifacts stay inside the new worktree.", rollback="Remove or restore base test.")

# Source alignment records that were reviewed but not copied.
reviewed_not_copied = [
    {"path": "apps/cairn/public/platform/project-catalog.js", "classification": "EXISTING_CAPABILITY", "decision": "Not copied: unified v13 Catalog uses live hierarchy adapter; Workbench regression passed with base platform contracts."},
    {"path": "apps/cairn/public/platform/refs.js", "classification": "EXISTING_CAPABILITY", "decision": "Not copied: no consumer in unified v13 path; base Workbench typed refs remain intact and 26/26 browser checks pass."},
    {"path": "apps/cairn/public/platform/context.js", "classification": "EXISTING_CAPABILITY", "decision": "Not copied for same reason."},
    {"path": "apps/cairn/public/platform/route-codec.js", "classification": "EXISTING_CAPABILITY", "decision": "Not copied; v13 has its own verified route parser and Workbench regression remains green."},
    {"path": "apps/cairn/public/platform/router.js", "classification": "EXISTING_CAPABILITY", "decision": "Not copied; no second runtime router added."},
    {"path": "apps/cairn/public/shell/primary-navigation.js", "classification": "EXISTING_CAPABILITY", "decision": "Workbench compatibility navigation unchanged; it is not a second visible default Shell."},
    {"path": "apps/cairn/public/shell/workbench-shell.js", "classification": "EXISTING_CAPABILITY", "decision": "Workbench compatibility shell unchanged; 26/26 recovery checks pass."},
    {"path": "apps/cairn/modules/learning-hub/learning-winter.js", "classification": "NON_R1", "decision": "Rejected: Winter work belongs to existing capability overlay, not Unified Shell scope."},
    {"path": "systems/university-os/university_os/winter_preparation.py", "classification": "NON_R1", "decision": "Rejected: no new Learning Owner/schema work in R1."},
    {"path": "work/reports/intake-closure-*", "classification": "NON_R1", "decision": "Rejected: intake closure evidence is not R1 implementation."},
]

manifest = {
    "schema": "personal-os.task1.r1.restoration-manifest.v1",
    "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "target": {
        "worktree": str(TARGET),
        "branch": git(TARGET, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": git(TARGET, "rev-parse", "HEAD"),
        "base_commit": "24157818c4c60b91085c5bbbb5d528bad8480def",
        "commit_policy": "No commit; all work remains uncommitted for owner review.",
    },
    "r0_verification": {
        "manifest": str(R0),
        "status": r0["status"],
        "expected_files": r0["verification"]["expected_files"],
        "hash_matches": r0["verification"]["hash_matches"],
        "aggregate_expected": r0["verification"]["manifest_digest_sha256"],
        "aggregate_recomputed": aggregate.hexdigest(),
        "aggregate_match": aggregate.hexdigest() == r0["verification"]["manifest_digest_sha256"],
        "archive_read_only": True,
    },
    "source_precedence": [
        "classic life/control sources: R0 snapshot / base byte matches",
        "v1.3 Shell/Catalog/visual: reviewed desktop-product-completion current worktree bytes",
        "mixed dirty files: selected hunks only; Winter/intake/Research unrelated changes rejected",
        "Owner state: existing APIs/contracts only",
        "Task2 native worktree: untouched and not copied",
    ],
    "entries": entries,
    "reviewed_not_copied": reviewed_not_copied,
    "calendar_wallpaper_policy": {
        "independent": True,
        "calendar_driven_wallpaper": "explicitly forbidden by approved R1 execution baseline",
        "introduced_cross_dependency": False,
    },
}
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output": str(OUTPUT), "entries": len(entries), "r0_aggregate_match": manifest["r0_verification"]["aggregate_match"], "sha256": sha(OUTPUT)}, ensure_ascii=False))
