# Task 1 R2 — Schema Change Decision Pack

日期：2026-12-20  
状态：PROPOSAL ONLY；未实施

## 1. Decision requested

Approve or reject a future Owner contract expansion for formal Task management. Current R2
works without this approval by remaining honest about gaps.

## 2. Minimal proposed command surface

These are proposals, not claims of existing APIs:

```text
POST /api/workspace/tasks
  create from intent/ref, return formal TaskRef

PATCH /api/workspace/tasks/:id
  title, objective, expected_outcome, description, priority, due_at, assignee
  expected_revision

POST /api/workspace/tasks/:id/dependencies
DELETE /api/workspace/tasks/:id/dependencies/:dependencyId
  exact TaskRef + cycle/existence validation + expected_revision

POST /api/workspace/tasks/:id/order
  explicit stable order scope + expected_revision

POST /api/workspace/tasks/:id/lifecycle
  approved transitions only; existing queued commands remain compatible
```

Every response must return `operation_id`, `status`, `revision` and a readback contract.

## 3. Ownership choice

Recommended: the existing schedule-loop/formal Task owner remains writer; Cairn Workspace
continues as read model/command adapter. Do not create a second Cairn Task database.

Requires explicit owner answer:

1. Is schedule-loop ledger the formal Task owner for schedule Tasks？
2. Who owns Research/Learning formal Task projection and applied commands？
3. Which service applies TaskIntent into formal Task？
4. Which service owns Evidence acceptance versus Task acceptance？

## 4. Compatibility

- keep existing read APIs and fields；
- add optional writable fields without changing current TaskRef；
- command receipts stay immutable；
- existing queued commands remain valid；
- old projections still render as Unknown where new fields absent。

## 5. Migration / rollback

- no migration performed；
- future migration must be additive and isolated；
- back up owner files before any approved schema step；
- rollback by disabling new command feature and retaining old read model。

## 6. Recommendation

Approve a small contract design task before R2 mutation implementation. Until then, ship the
current Owner-supported Project edits and Task observation/command receipt closure, with
formal create/edit/assign/dependency/archive explicitly blocked.
