# Project Task Workbench P0 — Objects and compatibility

## Objective

Separate Project, Task, TaskIntent, WorkflowRun, Artifact and Receipt identity
before adding a cross-domain read surface. Preserve legacy stores and traces
while making typed ProjectRef, exact TaskRef and independent status axes
explicit.

## Scope

- Add versioned Project, Task, TaskIntent, WorkspaceContext v2,
  WorkflowRun v2 and WorkspaceCommand contracts.
- Keep legacy execution and acceptance fields readable; project them onto
  canonical TaskStatus, VerificationStatus and AcceptanceStatus axes.
- Add a domain-neutral `task_changes` proposal section. User-explicit Research
  Tasks pass deterministic validation before insertion. Agent-generated
  Research Tasks wait under HITL; Learning continues through its existing
  ChangeSet path with typed Learning ProjectRefs.
- Project only persisted Task IDs into Relay trace `task_ref`. Legacy runs
  without an explicit TaskRef stay `Unlinked`.

## Non-Goals

- No task database, no Cairn write path and no direct Cairn mutation of the
  ScheduleLoop ledger.
- No migration or deletion of historical records.
- No change to existing governance approvals or publication records.

## Acceptance criteria

- Intent, proposal, task and run identifiers cannot fill one another's typed
  fields.
- ProjectRef requires one of the supported kinds plus a non-empty ID. Legacy
  strings remain readable through adapters.
- Run success, verification and user acceptance can change independently.
- An agent-generated Research task is absent from the Task ledger until its
  ChangeSet is applied.

## Tests

Tests cover JSON Schema validation, legacy v1 Run compatibility, typed refs,
independent state axes, user-explicit validation, HITL task creation and
TaskRef linking on persisted Tasks only.

## Evidence

The P0 commit records the schema files, deterministic validator/store changes,
Research and Learning handler changes, trace changes and focused Python test
files. Verification output is reported in the automation handoff and remains
reproducible from those files.

## Known risks

- Historical Task `project_ref` strings are intentionally not guessed. Read
  adapters must preserve an unknown/unassigned state until provenance resolves
  the kind.
- Legacy consumers may ignore the new axes; compatibility fields remain until
  adapter migration is complete.

## Next phase

P1 adds read-only Cairn repositories and controlled command ingress over the
existing owners. It does not create another Task or Project authority.
