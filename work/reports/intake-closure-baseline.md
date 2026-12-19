# Intake Closure — Protected Baseline

Date: 2026-12-19 (Asia/Shanghai)

## Protected worktrees observed before repair edits

| Worktree | Branch / HEAD | State at observation |
| --- | --- | --- |
| `D:\Personal OS establishment\work\monorepo-staging\Personal-OS` | `frontend/task-first` / `2c7a22152057a9e650c73af56da20c810dfc5fb1` | 47 dirty product paths: 37 tracked modifications + 10 untracked files |
| `C:\Users\75424\.codex\worktrees\intake-to-projection-audit\Personal-OS` | `audit/intake-to-projection` / `2c7a221...` | same 47 product paths plus two browser-test output files under `apps/outputs/` |
| `C:\Users\75424\.codex\worktrees\agent-core-native-mvp\Personal-OS` | `agent-core/native-mvp` / `2c7a221...` | 22 untracked files, no tracked changes |
| `C:\Users\75424\.codex\worktrees\ci-remediation-2026-12-14\Personal-OS` | `feat/phase-b-schedule-loop` / `5f928865...` | 41 tracked dirty paths |
| `C:\Users\75424\.codex\worktrees\ci-root-verify-2026-12-14\Personal-OS` | detached / `cf4b5cfc...` | clean |
| `D:\Personal OS establishment\work\tmp\task2-phase2a-clean-2c7a221` | detached / `2c7a221...` | clean |

No reset, clean, stash, forced checkout or branch switch was used.

## Repair worktree created from the verified snapshot

```text
path:
  D:\Personal OS establishment\work\fix-worktrees\intake-integrity-ui-reachability
branch:
  fix/intake-integrity-ui-reachability
HEAD:
  2c7a22152057a9e650c73af56da20c810dfc5fb1
source:
  audit/intake-to-projection worktree, exact 47-file product overlay
relation:
  clean Git base + byte-for-byte source snapshot overlay; no cherry-pick and no commit
initial dirty state:
  37 modified + 10 untracked product files = 47 paths
```

The audit worktree's two generated paths
`apps/outputs/POS-CAIRN-LEARNING-FUSION-2026-11-19/browser-results.json` and
`apps/outputs/POS-G2-R3-G1-H-2026-11-23/G2R3_G1H_BROWSER_RESULTS.json`
were deliberately not copied into the product repair snapshot. They remain untouched in the audit worktree.

The full per-file SHA-256 manifest is in the previous audit deliverable
`work/reports/information-intake-audit-snapshot.md` at the workspace root.
The repair worktree copies the same 47 paths from the verified audit snapshot.

## Runtime observed before repair

```text
listener: 127.0.0.1:3210 and 0.0.0.0/:: :3211
PID: 50768
image: node.exe
command: "C:\Program Files\nodejs\node.exe" server.mjs
started: 2026-12-19 13:33:25
parent PID: 19992
parent: powershell.exe -File "D:\Personal OS establishment\cairn\tray.ps1"
```

`tray.ps1` computes `$scriptDir` from its own location and starts
`node server.mjs` with `-WorkingDirectory $scriptDir`. Therefore the resident
service is the non-Git `D:\Personal OS establishment\cairn` copy. It was not
modified or restarted. The more detailed provenance and diff are recorded in
`runtime-3210-provenance-and-diff.md`.

## Baseline tests carried forward

The prior audit recorded 46 custom checks (40 pass / 6 fail), Workbench
33/33 pass, UOS focused 30 tests pass, and failures of the legacy
`learning-fusion-browser` and `g2r3-g1h-operational-readiness-browser` paths.
These are the regression targets for this closure round and are rerun in the
repair worktree.
