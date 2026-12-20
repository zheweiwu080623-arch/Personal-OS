# Task 1 R2 — Owner and API Contract Audit

日期：2026-12-20  
状态：源代码级只读审计完成

## 1. Contract matrix

| Domain | Owner | Object | Read API | Write API | Revision | Persistence |
| --- | --- | --- | --- | --- | --- | --- |
| Research Project | University OS Research | Project / Goal / stage / maturity | `/api/research/projects/:id`、fixed research bridge、workspace hierarchy | POST `/api/research/projects`; PATCH `/api/research/projects/:id` | Owner `updated_at/source_revision` | `research_workspace.json` + append-only events |
| Learning Project | University OS Learning | Project / objective / motivation / status | `/api/learning/projects/:id`、workspace hierarchy | POST/PATCH `/api/learning/projects*` | Owner `updated_at/source_revision` | `learning_workspace.json` + events |
| Formal Task | schedule-loop task ledger projection | `personal-os.task.v1` | `/api/workspace/tasks`; `/tasks/:id`; `/tasks/:id/workspace` | **none** | `task_ledger_revision` | Owner/Relay projection file; Cairn does not own a second DB |
| Task lifecycle command | schedule-loop command inbox | `workspace-command.v1` | GET `/api/workspace/tasks/:id/commands` (R2 read-only listing) | POST `/tasks/:id/commands` | `expected_revision === task_ledger_revision` | `command-cmd_*.json` in owner inbox |
| Receipt acceptance | schedule-loop command inbox | execution receipt acceptance request | task workspace `receipts` | POST `/tasks/:id/receipts/:receiptId/accept` | receipt freshness + execution/verification status | `receipt-accept_*.json`; queued only |
| TaskIntent | Cairn intake owner | `personal-os.task-intent.v1` | `/api/workspace/inbox/intents` / snapshot intents | POST `/api/workspace/task-intents` | idempotency key; deterministic intent ID | append-only `intake.jsonl` |
| Inbox / decisions | Workspace projection | action inbox / proposals / decisions | `/api/workspace/action-inbox`, `/inbox/*` | existing proposal decision APIs | source revisions | existing schedule-loop projection/inbox |
| Runs | Agent Relay / workflow trace owner | workflow run trace | `/tasks/:id/runs`, project unlinked runs | no Cairn write | run trace revision | existing trace owner |
| Artifacts / Evidence | existing task/domain owners | artifact/evidence refs | `/tasks/:id/artifacts`, task workspace `evidence_refs` | no generic Cairn evidence write | source revision | original owner stores |
| Native AgentRun / Provider | Task2 Native Agent Core | Task2 objects | **no approved HTTP/UI adapter** | none | N/A | `NOT_CONNECTED` to Cairn UI |

## 2. Owner behavior read from source

### Workspace platform

`lib/routes/workspace-platform.mjs` exposes read routes for projects, hierarchies, action inbox,
tasks, task workspace/runs/artifacts, plus three write paths:

1. TaskIntent submit；
2. revision-checked Task command queue；
3. receipt acceptance request queue。

It contains no Project/Task generic create/update/delete route.

### Task ledger

`source-adapters/schedule-loop-tasks.mjs` normalizes read-only Task data:

- TaskRef、ProjectRef、context refs；
- title、objective、kind、status；
- execution / verification / acceptance status；
- priority、due date、estimated minutes；
- exact-ID dependencies and unresolved dependency warnings；
- acceptance criteria、artifact/evidence refs、source refs。

No assignee field and no writable Task revision per object are exposed by the current formal
Task projection. The snapshot exposes a ledger revision for commands.

### Command service

Supported commands are exactly:

`mark_ready`, `start`, `block`, `unblock`, `request_review`, `complete`, `cancel`.

`submitTaskCommand` validates Task existence, command enum, expected ledger revision and
idempotency key, then writes a queued command file. HTTP 202 is not state application.

## 3. Project write support

Research owner update accepts:

`title`, `research_area`, `motivation`, `question_origin`, `long_term_goal_refs`,
`learning_refs`, `engineering_refs`, `stage`, `open_questions`, `next_action`, `maturity`,
`tags`.

Learning owner update accepts:

`title`, `objective`, `motivation`, `resource_refs`, `status`.

Learning completion is Owner-guarded and requires Evidence for every project Unit.

## 4. Hard boundaries

- no second formal Task DB；
- no localStorage business state；
- no direct Owner DB edit from UI；
- no Task2 internal SQLite access；
- no invented assignee、dependency write、archive or reopen API。

## 5. Conclusion

R2 can close UI/readback for existing Project fields, Task workspace observation, lifecycle
command queue, command receipt listing and queued receipt acceptance. Formal Task creation and
the missing Task mutation surface remain subject to Owner approval.
