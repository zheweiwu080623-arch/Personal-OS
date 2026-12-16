# Project Task Workbench P3 — Shared Task Center

## Objective

Make formal Tasks the operational center while keeping Intents/Proposals in
Inbox and workflow execution in an optional, Task-scoped side panel.

## Scope

- Add a standalone shared workbench at `/workbench.html`, linked from Cairn's
  current top bar, without replacing the classic daily-use pages yet.
- Add Home, Projects, Tasks and Inbox views over P2 repositories.
- Add the three-column TaskWorkbench: `TaskListPane`, `TaskCanvas` and
  `WorkflowSidePanel`.
- Support formal Task selection/filter/sort/search and a New Task form that
  submits a user-explicit Task intent to the owner. The form never inserts
  directly into the formal Task list.
- Render objective, input, domain slot, acceptance criteria, Artifacts,
  Evidence references and Activity in the canvas.
- Render Runs, steps, approvals and explicit receipt acceptance on the right.
  Defensively filter `task_ref` in the UI in addition to the backend.
- Add responsive desktop/tablet/phone layouts and a disabled retry state when
  no domain retry adapter is bound.

## Non-Goals

- No invented Run retry API or fake optimistic Task status.
- No percentage computed from Runs, project checks, acceptance or failed
  experiments.
- Research/Learning-specific content adapters are P4a/P4b.

## Acceptance criteria

- The task list never receives an Intent or ChangeSet ID as a formal Task.
- Changing a Task updates Canvas and side panel together; a Run from another
  Task or an unlinked Project Run never appears.
- A Task with no Run shows an explicit empty state.
- Task, Run, verification and acceptance values are displayed separately.
- Queueing a command uses the current ledger revision and leaves the UI focus
  unchanged; the formal state changes only after the owner applies it.
- A verified receipt remains pending until explicit acceptance.

## Tests

Node UI tests cover independent status axes, exact Run isolation, empty Run
state, formal Task selection, repository calls, command revision binding and
cleanup. The real-browser lifecycle suite is added and run in P5.

## Evidence

The P3 commit contains the shared views, standalone boot page, responsive CSS,
classic-page entry link and UI tests. The existing daily-use Cairn modules are
not removed in this phase.

## Known risks

- The new surface is available at `/workbench.html`; P5 completes navigation
  retirement and cross-browser E2E before removing duplicate task entries.
- Retry remains unavailable until the Research or Learning adapter supplies a
  real owner-backed retry callable.

## Next phase

P4a binds Research task kinds, project context and domain content to the
shared slots, then verifies exact Run/evidence/receipt association.
