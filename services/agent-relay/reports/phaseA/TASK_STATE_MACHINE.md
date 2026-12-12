# Pipeline Task State Machine

## States

| State | Meaning | Exit conditions |
| --- | --- | --- |
| `READY` | Queued and eligible once dependencies pass | `IMPLEMENTING`, `BLOCKED` |
| `IMPLEMENTING` | Codex owns the only implementation slot | `REVIEW_PENDING`, `BLOCKED` |
| `REVIEW_PENDING` | Fixed bundle exists and waits for the review slot | `REVIEWING`, `BLOCKED` |
| `REVIEWING` | Reviewer owns the only review slot | `PASS`, `CHANGES_REQUIRED`, `RE_REVIEW`, `BLOCKED` |
| `PASS` | Structured reviewer verdict is PASS | `VERIFIED` |
| `VERIFIED` | Hard validation and immutable snapshot checks passed | `INTEGRATION_READY` |
| `CHANGES_REQUIRED` | Reviewer found actionable defects | Repair revision or `BLOCKED` |
| `RE_REVIEW` | Repair revision is frozen and awaiting re-review | `VERIFIED`, `CHANGES_REQUIRED`, `BLOCKED` |
| `INTEGRATION_READY` | Review and all dependencies are complete | Terminal |
| `BLOCKED` | Fail-closed terminal outcome | Terminal |

## Main transitions

```text
READY
  -> IMPLEMENTING
  -> REVIEW_PENDING
  -> REVIEWING
  -> PASS
  -> VERIFIED
  -> INTEGRATION_READY

REVIEWING
  -> CHANGES_REQUIRED
  -> create repair Task R(n+1)
  -> IMPLEMENTING
  -> REVIEW_PENDING
  -> REVIEWING
  -> PASS
  -> VERIFIED
  -> parent VERIFIED
  -> INTEGRATION_READY
```

A `BLOCKED` transition may be taken from any non-terminal state. Terminal states
never move automatically.

## Required per-task fields

- unique `task_id`;
- current `revision`;
- logical `repository_id` and source repository path owned by Relay;
- baseline HEAD;
- baseline dirty-state manifest and SHA-256;
- dependency IDs;
- acceptance criteria and fixed test commands;
- current fixed bundle ID, snapshot hash, and bundle hash;
- changed-file list and test evidence references;
- implementation report reference;
- review status and structured result reference;
- durable creation/update timestamps.

## Revision semantics

Revision 1 is the first implemented attempt for a task. A
`CHANGES_REQUIRED` verdict creates a linked repair task such as
`E2E-A-R2`; revision 2 reuses the original task's disposable worktree so the
repair builds on the reviewed state, but produces a new immutable bundle.

The original revision and its review result are never overwritten. Revision
history is stored in `pipeline_revisions`.

## Dependency invariants

- A dependency must reach at least `PASS`; `VERIFIED` and
  `INTEGRATION_READY` also satisfy it.
- `READY` plus unmet dependencies means "eligible but not schedulable."
- A `BLOCKED` dependency leaves downstream tasks visible and unscheduled.
- A dependency edge cannot be bypassed by priority.

## Concurrency invariants

- At most one implementation worker.
- At most one review worker.
- A worker must hold the required SQLite state before doing work.
- A mutable checkout belongs to the implementation slot only.
- A reviewer reads only its fixed bundle.
- The bundle hash is checked before and after review.
- Any change to the bundle blocks the task.

## Evidence events

All events are append-only in `pipeline_events`:

- `TASK_CREATED`
- `TASK_STATE_CHANGED`
- `IMPLEMENTATION_WORKER_STARTED`
- `TASK_REVIEW_REQUESTED`
- `REVIEW_WORKER_STARTED`
- `REVIEW_RESULT_RECEIVED`
- `REPAIR_TASK_CREATED`
- `RELAY_RECEIPT_READY`
- `QUEUE_ENABLEMENT_CHANGED`

Underlying Relay transitions remain in Relay's own `events` table.
