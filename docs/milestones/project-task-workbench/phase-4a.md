# Project Task Workbench P4a — Research adapter

## Objective

Migrate Research into the shared Task shell without copying Research state or
assuming that every record in the same Project belongs to the selected Task.

## Scope

- Add a Research domain adapter for Literature, Question, Protocol,
  Experiment and Memo Tasks.
- Resolve domain content only from an explicit `target_ref` or from a Research
  record carrying the exact `task_id`. Project equality and title similarity
  are not association evidence.
- Preserve Research `task_kind`, typed target, Evidence references and
  Artifact references when the Research handler validates a Task or proposes
  an Agent-created one.
- Render the selected record and explicit Evidence references inside the
  shared Task Canvas.
- Carry a bound Research Task through decision/memo ChangeSets and receipts.
  Receipts remain Pending until explicit user acceptance.
- Allow experiment-job retry only when the Task has an explicit
  `experiment_job_id` and the failed Run belongs to that exact Task. Retry
  calls the existing Research owner endpoint and creates a new job.

## Non-Goals

- No fallback that selects the first Research record in a Project.
- No scientific Run is launched by the adapter.
- No benchmark result, memo publication or hypothesis claim is inferred from
  task completion.

## Acceptance criteria

- All five Research task kinds render only an explicitly bound record.
- An unbound Task shows `unavailable`, not a sibling record.
- Evidence references survive Task validation/proposal into the domain view.
- Decision/memo approval records and receipts preserve exact TaskRef; wrong
  Project binding is rejected.
- Unlinked historical Runs remain outside every Task workflow.
- Retry is disabled unless the exact Task/job binding is present.

## Tests

Node tests cover five task kinds, record/Evidence rendering, unbound isolation,
typed receipt projection and owner-backed retry routing. Python tests cover
handler preservation, bound decision/memo ChangeSets, wrong-Project rejection
and receipt TaskRef propagation.

## Evidence

The P4a commit contains the Research adapter/content modules, shared boot
wiring, Research handler/effectuator binding changes and focused tests.

## Known risks

- Existing Research records created before this contract may have no
  `task_id`; they remain readable in Research views and appear unbound in the
  Task Workbench until an explicit auditable binding is written by an owner.
- Research receipts emitted before TaskRef support stay unlinked and must not
  be assigned retroactively by Project.

## Next phase

P4b migrates the Learning Loop while retaining Intent/Proposal/Task,
preparation Artifact, explicit receipt acceptance and stale rollback
semantics.
