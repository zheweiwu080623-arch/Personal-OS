# Project Task Workbench P4b — Learning adapter

## Objective

Move Learning Loop content into the shared Task Canvas while preserving its
domain lifecycle: Intent, held Proposal/ChangeSet, formal Task after approval,
segmented blocks, preparation Artifact, verified ExecutionReceipt, explicit
acceptance and rollback-to-Stale.

## Scope

- Add a Learning Task adapter for all `domain=learning` Tasks.
- Read only exact Task bindings from the Learning Loop index and ScheduleLoop
  projection: `receipt.task_id`, Artifact `tasks[].task_id`, and
  `block.task_id`.
- Render prerequisites, ordered segmented study blocks, preparation Artifacts,
  receipt execution/verification/acceptance states and stale audit records.
- Identify preparation Artifacts as `LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE`;
  they never grant mastery or become Assessment Evidence.
- Put static guide references in a separate read-only area. Paths are reduced
  to a display name and are not fetched or written.
- Preserve typed Learning ProjectRefs and TaskRefs through the Learning
  effectuator. Bundled multi-Task receipts keep an explicit `task_refs` list
  and do not guess one singular Task.
- Use the shared explicit receipt acceptance route and Relay consumer. The
  Learning Task acceptance axis remains unchanged.

## Non-Goals

- No move of Learning Project, Unit, Evidence or Mastery ownership into the
  Workbench.
- No conversion of a Proposal or Intent ID into a formal Task ID.
- No reopening, editing or deleting a stale Artifact/receipt after rollback.

## Acceptance criteria

- Learning Intents remain in Inbox; held Task ChangeSets do not appear in the
  formal Task list until applied.
- Blocks are ordered and numbered as segments only from exact `task_id`.
- Only preparation Artifacts bound by exact Task rows or an exact receipt
  reference appear in that Task.
- Verified receipts remain `pending` until explicit acceptance.
- Rollback preserves old Artifact/receipt records as `stale`, blocks
  acceptance and explains why.
- Static guides never appear as Task Evidence, receipt state or editable
  domain records.

## Tests

Node tests cover exact block/Artifact/receipt mapping, preparation boundary,
stale rollback rendering, read-only guide isolation and adapter loading.
Python tests cover typed ProjectRef persistence, receipt TaskRef/task_refs,
explicit Learning receipt acceptance and unchanged Task acceptance.

## Evidence

The P4b commit contains the Learning content adapter/view, shared boot and
backend wiring, effectuator binding changes and focused tests.

## Known risks

- Historical Learning artifacts/receipts without an exact Task reference stay
  outside a Task's evidence context; owner backfill would require a separate
  auditable migration.
- Multi-Task preparation receipts cannot use the single-`task_id` acceptance
  endpoint without a future per-Task receipt split; the UI does not guess.

## Next phase

P5 retires duplicate task navigation, adds full real-browser E2E coverage for
restore, approval, rejection, rollback, receipt acceptance and module
lifecycle, then synchronizes truthful documentation and manifests without
inventing governance approval.
