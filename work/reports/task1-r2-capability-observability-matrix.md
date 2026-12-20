# Task 1 R2 — Capability and Observability Matrix

日期：2026-12-20

| Capability | Status | Observable UI | Persistence / readback | Boundary |
| --- | --- | --- | --- | --- |
| R1 Unified Shell | LIVE | Today/Calendar/Projects/Activity/Settings/Onboarding | R1 regression 39/39 browser | preserved |
| Project Catalog | LIVE | Owner cards / domain lenses | hierarchy APIs | no mock default |
| Project detail | LIVE / PARTIAL | goal、stage、counts、tasks、context、activity | workspace detail + Owner raw | missing fields explicit |
| Research Project edit | LIVE | title、area、motivation、stage、maturity、next action | PATCH → Owner readback | modern Owner browser verified |
| Learning Project edit | LIVE | title、objective、motivation、status | PATCH → Owner readback | Owner status guards apply |
| Task Workspace | LIVE / PARTIAL | Objective、Current Situation、What Now/Next、four axes | task workspace read model | no inference |
| Evidence / Artifacts / Runs / Receipts | LIVE / PARTIAL | separate panels/counts | existing owner refs | no generic Evidence write |
| Task dependency read | LIVE / PARTIAL | explicit refs + unresolved warnings | read model | no dependency mutation API |
| Task command queue | LIVE / QUEUED | supported lifecycle buttons、revision guard | command inbox files | queued != applied |
| Command receipt history | LIVE / QUEUED | ID、command、revision、key、time | GET commands reads inbox | presence != application |
| Receipt acceptance request | LIVE / QUEUED | button when eligible | receipt inbox file | accepted requires readback |
| TaskIntent | LIVE / QUEUED | project form、queued toast | append-only intake + idempotency | formal create blocked |
| Formal Task create | BLOCKED_BY_OWNER_APPROVAL | explicit gap | none | no second task DB |
| Task edit/assign/priority/due/reorder | BLOCKED_BY_OWNER_APPROVAL | explicit gap; read-only display | none | no browser fake state |
| Add/remove dependency | BLOCKED_BY_OWNER_APPROVAL | read-only dependency context | none | exact-ID semantics preserved |
| Archive/reopen/delete | BLOCKED_BY_OWNER_APPROVAL | unavailable | none | no inferred state machine |
| Human Assignee | NOT_EXPOSED | unknown/not reported | none | no fabricated assignment |
| Agent Assignment / live AgentRun | NOT_CONNECTED | explicit boundary | none | Task2 untouched |
| Project archive/delete | NOT_EXPOSED | no destructive control | none | no local delete |
| Action Inbox / Needs You | LIVE / PARTIAL | explicit actions only | action-inbox API | warnings separate |
| R1 Calendar/Wallpaper independence | LIVE | still independent | R1 browser | no coupling added |
| R1 Today/Habits/Music/Settings | LIVE | preserved | R1 regression | not regressed |

## Completion judgment

R2 is **complete for every capability supported by current Owner contracts**. Capabilities that
require new Owner APIs are not represented as complete; they are explicitly blocked with a
decision pack ready for approval.
