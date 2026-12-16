# Project Task Workbench P1 — Aggregation and controlled commands

## Objective

Expose one read-only Project, Task, Workflow, Artifact and Inbox surface over
existing owner projections, while routing every write through the existing
owner intake/inbox boundary.

## Scope

- Add typed-reference, status-axis, source-state and read-model modules under
  `apps/cairn/lib/workspace/`.
- Aggregate Research/Learning Projects, ScheduleLoop Task projections, Relay
  Runs and Learning Loop artifacts/receipts without creating a second store.
- Add `/api/workspace/projects`, Project detail/tasks, global Tasks,
  Task workspace/runs/artifacts and Inbox read routes. Preserve existing
  routes and keep `server.mjs` at its baseline line count.
- Add TaskIntent, Task command and explicit Receipt acceptance ingress. Cairn
  writes only to its intake or the Relay-owned inbox; Relay applies commands
  through ScheduleLoop CAS, Checkpoint, Validator and Rollback or through the
  owner receipt file.

## Non-Goals

- No new Task/Project database and no SQLite write from Cairn.
- No progress percentage from Project checks, Runs or failed experiments.
- No deletion of legacy workspace, Research or Learning routes.

## Acceptance criteria

- GET aggregation changes no source file content or modification time.
- Runs appear under a Task only when their typed TaskRef matches exactly.
- A Run with only a ProjectRef remains `unlinked` in Project activity.
- Missing primary sources return 503; missing optional or partial sources
  remain explicit in status and warnings.
- Task commands reject stale revisions and illegal transitions; a successful
  command bumps the ledger only once and preserves verification/acceptance.
- Receipt acceptance is explicit, requires a succeeded and verified non-stale
  receipt, and does not mark the Task accepted.

## Tests

Node tests cover cross-domain reads, strict Run isolation, read-only file
evidence, unavailable sources, intent idempotency, CAS conflicts and receipt
acceptance. Python tests cover owner-side command application, idempotency,
checkpoint/rollback and Relay inbox consumption.

## Evidence

The P1 commit contains the modules and tests. `server.mjs` remains below 2,100
lines, and compatibility route tests continue to pass.

## Known risks

- Freshness defaults to 24 hours and can be overridden per environment for
  explicit stale-source verification.
- Reads depend on projections already written by owners. A missing projection
  is surfaced as unavailable rather than repaired from Cairn.

## Next phase

P2 adds the browser Router/ContextStore, ApiClient/repositories and ModuleHost
lifecycle over these contracts.
