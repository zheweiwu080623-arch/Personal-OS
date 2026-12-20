# Task 1 R2 — Task Workspace Report

日期：2026-12-20  
状态：IMPLEMENTED within current Owner contracts

## 1. Data loading

For a live Task route, the Shell now resolves Task before its parent Project page and loads:

- `/api/workspace/tasks/:id/workspace`
- `/api/workspace/tasks/:id/commands`

This fixes the R1 ordering bug where a live Project could mask its nested live Task.

## 2. Task-first workspace

The unified Task surface shows:

- TaskRef / ProjectRef / Owner source / freshness / ledger revision；
- Task Status、Execution、Verification、Acceptance as four independent axes；
- explicit dependency list and unresolved context；
- Objective；
- Current Situation / Observed；
- What Now / Next / Owner-reported or Unknown；
- Evidence refs；
- Artifacts；
- Workflow Runs；
- execution receipts；
- queued command inbox receipts；
- schedule blocks and Owner activity through the read model。

No Agent proposal is rendered as observed fact. The current situation labels observed activity;
next action is only labeled Owner-reported when a field exists.

## 3. Commands and receipts

R2 adds a read-only `GET /api/workspace/tasks/:id/commands` through the existing command inbox
owner. It returns:

- queued command requests；
- queued receipt-acceptance requests；
- command、receipt ID、expected revision、idempotency key、time and actor。

Presence means queued request only. HTTP 202 and file presence never produce an applied state.

## 4. Receipt acceptance

When an execution receipt is `Succeeded`, `verified`, not stale and not accepted, the Task
surface exposes `Queue receipt acceptance`, which calls the existing POST endpoint. It reports
queued acceptance and refreshes command history; it does not claim accepted until Owner readback.

## 5. Owner-supported mutation boundary

Current queue commands:

`mark_ready`, `start`, `block`, `unblock`, `request_review`, `complete`, `cancel`.

Unavailable Owner mutations show a visible `OWNER APPROVAL REQUIRED` panel:

- formal Task create；
- edit/assign/priority/due date/reorder；
- add/remove dependency；
- archive/reopen；
- live AgentRun/provider linkage。

## 6. Evidence

- R2 Workbench browser 33/33 includes formal Task workspace；
- screenshot `12-r2-task-workspace-owner-readback.png`；
- `r2-project-task-closure.test.mjs`：3/3；
- R2 queued command appears in durable command inbox and remains `queued`。

## 7. Limitation

The current Task ledger does not expose per-Task writable revisions or Human Assignee. The UI
shows these as missing instead of guessing.
