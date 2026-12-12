# Observation → Unified Attention

## Contract

`GET /api/attention` remains `attention.v1`. The observation integration is additive:

- top-level `observations` section;
- optional canonical fields on attention/inbox items;
- no new ranking engine and no task-state write.

Canonical Canvas key:

```text
canvas:<course_id>-<assignment_id>
```

Only this stable key permits automatic merge. Similar titles without the same key remain separate.

## Merge Order

1. Cairn task (canonical authority for task presence);
2. Cairn notification copy;
3. University OS observation/evidence.

The task stays primary when it exists. Notification copies remain available in the inbox but do not
create a second NOW card. Submitted/graded source state can mark the attention item
`decision_kind=source_resolved`; it does not complete the task.

## Source Links

`connector_task_links(source, external_id, task_id)` is source-owned metadata that survives connector
data refreshes. It links an external assignment ID to the existing Cairn task without putting
external identifiers into the canonical task state.

## UOS Feed

Cairn reads the bounded read-only view:

```text
GET uos.read { view: "attention_inputs", limit: 80 }
```

The view returns open observations plus recent Canvas resolutions. It never returns raw private file
contents or credentials. If University OS is unavailable, `observations.available=false` and the
error is explicit.

## Verification

```powershell
node tests/attention.test.mjs
node tests/attention-backend.test.mjs
$env:UOS_PYTHON='<USER_HOME>\scoop\apps\python\3.14.7\python.exe'
node tests/world-observation-e2e.test.mjs
```

The E2E covers a controlled file change plus fake Canvas unsubmitted → submitted, then checks the
unified attention card and evidence links.
