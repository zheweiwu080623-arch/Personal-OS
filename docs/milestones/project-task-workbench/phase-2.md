# Project Task Workbench P2 — Browser platform base

## Objective

Make focus, routing, data access and module lifecycle independent concerns so
Research and Learning can later share one Task Workbench without duplicating
navigation or leaking subscriptions.

## Scope

- Add typed browser references, WorkspaceContext v2 normalization, canonical
  route encode/decode and legacy `#/workspace?...` migration.
- Add `WorkspaceContextStore` for focus/navigation only, with explicit Task
  and Run selection methods. Domain filtering never clears refs.
- Add a Router that restores typed ProjectRef/TaskRef on refresh and reacts to
  browser back/forward history.
- Add `ModuleHost` with per-mount AbortControllers, registered cleanup,
  duplicate-key replacement and late-resolution protection.
- Add `ApiClient`, repositories for Projects/Tasks/Workflows/Artifacts/Inbox,
  an event bus and a persistent Workbench navigation shell.

## Non-Goals

- Repositories do not write WorkspaceContext or cache business records in the
  context store.
- No shared TaskWorkbench canvas/list UI yet; that is P3.
- No removal of the current Cairn classic UI while the new shell is incomplete.

## Acceptance criteria

- Canonical and migrated legacy URLs restore the same typed refs.
- Changing domain or filters preserves ProjectRef and TaskRef.
- Selecting a Run preserves TaskRef; selecting another Task clears stale Run
  and Artifact focus.
- Duplicate and repeated mounts abort old requests and run every cleanup;
  late-resolving old mounts cannot become active.
- All API calls use `/api/*` through ApiClient and pass caller AbortSignals.

## Tests

Node tests cover browser/backend ref parity, context isolation, route
roundtrips, refresh restoration, legacy migration, shell navigation, leaked
ModuleHost mounts, late async mounts, API query serialization, repository
separation and error status propagation.

## Evidence

The P2 commit contains the browser ESM modules and their Node-executable
tests. Existing `workspace-sdk` and backend workspace tests remain compatible.

## Known risks

- The new shell is deliberately not wired as the default Cairn page yet.
  P3 will mount shared views into it, and P5 will retire duplicate navigation.
- Canonical URLs intentionally persist typed refs rather than optional labels;
  labels are rediscovered from repositories after refresh.

## Next phase

P3 mounts the shared TaskListPane, TaskCanvas and task-scoped
WorkflowSidePanel into this lifecycle and repository boundary.
