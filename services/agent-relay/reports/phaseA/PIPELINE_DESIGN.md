# Agent Relay Phase A Pipeline Design

- Date: 2026-11-04 Asia/Shanghai
- Scope: `RELAY_MVP` only
- Baseline: `f2e9646697c9b6fef2f79f6f62088016226b41c3`
- Product-code changes for P0-001 through P0-005: none

## Objective

Build a controlled Codex-to-DSH engineering pipeline that can:

1. Implement one independent queued task in an isolated checkout.
2. Freeze task-specific source, tests, reports, and patch into an immutable
   review bundle.
3. Start a second independent implementation while the first frozen bundle is
   under review.
4. Enforce dependency, revision, file-writer, and reviewer security gates.
5. Record every state change as a durable event.

The design reuses Relay's existing task state, isolated clone, repository lease,
process runner, test evidence, quality gate, final report, and Receipt paths.

## Reuse versus new code

| Existing Relay capability | Phase A use |
| --- | --- |
| `relay.create_task()` | Internal execution record for each pipeline task |
| `relay.prepare_worktree()` | No-remote local clone and repository lease |
| `relay.transition()` and `events` | Underlying implementation attempt history |
| `process_runner.run_bounded_process()` | Codex, test, and reviewer subprocess bounds |
| `relay.invoke_codex()` | Structured non-interactive Codex execution |
| `relay.export_receipt()` | Terminal Relay receipt for the latest accepted task |
| `relay.write_final_report()` | Underlying Relay report |

New code in `pipeline.py` adds:

- pipeline queue, dependency, revision, and repair records;
- one Codex slot plus one independent reviewer slot;
- dirty-baseline overlay into disposable clones;
- task-specific diff against the captured dirty baseline;
- fixed review bundles outside the mutable worktree;
- `TASK_REVIEW_REQUESTED` / `REVIEW_RESULT_RECEIVED` events;
- reviewer isolation and contract gates.

## Runtime topology

```text
User approval
  -> enabled pipeline queue
  -> dispatcher
       -> one Codex implementation slot
       -> one fixed-bundle review slot

Codex slot:
  READY
  -> isolated clone + dirty-baseline overlay
  -> Codex implementation
  -> targeted tests
  -> task-specific diff/manifest/hash
  -> freeze review bundle
  -> REVIEW_PENDING

Review slot:
  immutable bundle only
  -> independent structured review
  -> validate contract, snapshot hash, criterion evidence
  -> PASS / CHANGES_REQUIRED / BLOCKED
  -> write result outside the bundle
  -> pipeline and Relay state update
```

## Concurrency and writer isolation

The initial limits are deliberately conservative:

- zero or one Codex implementation worker;
- zero or one review worker;
- zero or one `REVIEW_PENDING` bundle in addition to the bundle currently
  `REVIEWING`;
- no shared mutable source directory between Codex and review;
- no two Codex workers, therefore no concurrent same-file writer.

Independent Task B may begin only after Task A has frozen its review bundle.
Codex never reviews its own mutable checkout. The reviewer receives a separate
fixed bundle and cannot be scheduled against an `IMPLEMENTING` workspace.

The existing repository lease still prevents overlapping mutable clones for the
same source repository. If future concurrency increases beyond one Codex worker,
file-level claims must be added before raising that limit.

## Dependency semantics

A dependency is satisfied only when it reaches `PASS`, `VERIFIED`, or
`INTEGRATION_READY`. A task remains durable as `READY` while a dependency is
unfinished, but the dispatcher will not start it. A blocked dependency therefore
pauses downstream work without destroying its queue entry.

## Failure behavior

- Test failure blocks the task before review.
- Missing or malformed Codex completion events block implementation.
- Reviewer timeout, parse error, contract error, hash mismatch, or bundle
  mutation blocks the task.
- `CHANGES_REQUIRED` creates a linked repair task and preserves the failed
  revision.
- `BLOCKED` makes no downstream dependency schedulable.
- No state is inferred from natural-language logs.

## Commands

```powershell
python -X utf8 pipeline.py seed-phase-a
python -X utf8 pipeline.py status
python -X utf8 pipeline.py status --task-id P0-001
python -X utf8 pipeline.py security
python -X utf8 pipeline.py events --after 0
python -X utf8 pipeline.py approve-queue --queue-id phase-a-truth-safety-gate
python -X utf8 pipeline.py run --queue phase-a-truth-safety-gate --manual-supervised-review
```

`seed-phase-a` materializes the required P0 queue with `enabled=false`.
`approve-queue` is the explicit enablement step after user approval. Enabling a
queue does not start it; `run` must then be invoked.

## Non-goals

- No implementation of P0-001 through P0-005 in this mission.
- No Cairn, University OS, Pigeon, Relay auto-merge, push, or release change.
- No claim that DSH read-only mode is an OS filesystem sandbox.
- No unattended DSH execution while `SECURITY_ISOLATION_REPORT.md` remains
  `SECURITY_BLOCKED`.
