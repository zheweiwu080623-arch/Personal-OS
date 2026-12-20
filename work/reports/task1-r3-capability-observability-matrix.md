# Task 1 R3 — Capability and Observability Matrix

日期：2026-12-20

| Capability | Status | Observable evidence | Real execution / boundary |
| --- | --- | --- | --- |
| R2 baseline preservation | PASS | 99 files compared, 0 mismatch | R1/R2 worktrees untouched |
| Unified Shell / R2 regression | LIVE | 39/39 + 47/47 browser | copied R2 baseline |
| Project / Task Workbench regression | LIVE | 33/33 browser | same typed refs |
| Native Companion host | LIVE | compiled exe + selftest states | WinForms + WebView2 |
| Floating mode | LIVE | native state visible,topmost=false, saved bounds | resizable independent window |
| Docked mode | LIVE | right working-area edge, width430,topmost=true | side-aligned window, not AppBar |
| Focus mode | LIVE | 470×700,topmost=true | control/tray activation |
| Hide / Show / shutdown | LIVE | native selftest states | tray controlled |
| single instance / state persistence | LIVE | selftest + window-state file | local Mutex/JSON |
| VS Code extension activation | LIVE | real Extension Development Host | installed VS Code extension host |
| Workspace/repository/branch/commit | LIVE | real extension host | `vscode.git` API + workspace folders |
| Active file/language/dirty | LIVE | real extension host | editor/document APIs |
| Selection range/hash/no content | LIVE | real extension host | normal context privacy |
| Explicit selection text share | LIVE | explicit command result + bridge state | confirmation required |
| Active file change debounce | LIVE | real host test | 550ms batching |
| Dirty state | LIVE | real host test | no content upload |
| Refresh / disconnect / reconnect | LIVE | real host tests | authenticated bridge |
| Multi-root / no workspace / unsupported editor | TESTED UNIT | context-provider tests | real host flow is single-root Git |
| Extension host crash / VS Code restart | DESIGN/TIMEOUT | stale timeout contract | actual OS kill not automated |
| Bridge authentication / replay / size | LIVE | security tests | local-only loopback |
| R2 Project context/edit/readback | LIVE | R2 browser regression | same API |
| R2 Task Workspace/eight contexts | LIVE | Workbench33/39 browser | same API |
| Evidence/Artifacts/Relay Runs/Receipts | LIVE / PARTIAL | Companion collaboration panels | only existing refs; none fabricated |
| TaskIntent | LIVE / QUEUED | Companion explicit form | queued != formal Task |
| Native Agent Core | NOT_CONNECTED | UI banner | no adapter/SQLite/Provider |
| Word / Office Adapter | NOT_CONNECTED | contract only | outside R3 |
| Premiere Pro Adapter | NOT_CONNECTED | contract only | outside R3 |
| proposeEdit / applyApprovedEdit | UNSUPPORTED | adapter capability map | editing stays in external app |
| Calendar / Wallpaper independence | PRESERVED | R2 browser regression | Companion does not call/alter |
| 3210 / production data | NOT TOUCHED | process/preview checks | all tests isolated |

## Definition-of-Done assessment

VS Code Sidecar MVP 的 14 项完成条件均满足：R2 preserved、Phase C TaskRef compatible、
独立 native window、real VS Code context、manual Project/Task pin、explicit selection share、
R2 Task Workspace、no fake AgentRun、No Task2 mutation、R2 regressions pass、isolated preview、
and safe stop。Word/Premiere 与 Task2 adapter保持未连接，符合本轮 non-goals。
