# Complete Example Walkthrough

This example comes from
`evidence/phaseA-pipeline-20261104-005113/result.json`. Codex and DSH are
deterministic protocol shims; the Relay, queue, lease, bundle, hash, test, and
state-write code paths are real.

## 1. Task A completes in isolation

```text
task_id: E2E-A
revision: 1
state: READY -> IMPLEMENTING -> REVIEW_PENDING
changed file: pipeline-a.txt
```

Relay creates the evaluation bundle, computes both hashes, and emits:

```text
TASK_REVIEW_REQUESTED
task_id=E2E-A
revision=1
snapshot_hash=33935e...3575a
bundle_hash=7cf337...1f437
```

DSH receives only the fixed bundle, not the mutable worktree.

## 2. Codex continues with independent Task B

While A is `REVIEWING`, the implementation slot starts B:

```text
E2E-A: reviewing
E2E-B: IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
```

A's reviewer result is then received:

```text
REVIEW_RESULT_RECEIVED
task_id=E2E-A
revision=1
verdict=CHANGES_REQUIRED
severity=HIGH
file=snapshot/pipeline-a.txt
required_change=Add the repaired evidence marker.
```

Pipeline state changes:

```text
REVIEWING -> CHANGES_REQUIRED
create repair task E2E-A-R2
```

## 3. Task B passes independently

B's frozen revision 1 receives `PASS`, becomes `VERIFIED`, then
`INTEGRATION_READY`. Its own fixed bundle hash is verified before and after
review.

## 4. A repair revision is frozen

`E2E-A-R2` reuses A's disposable checkout, increments A's logical revision to
2, runs targeted tests, and creates a new bundle:

```text
task_id: E2E-A
revision: 2
new snapshot_hash: 090673...17d1
review: PASS
```

The old revision 1 bundle and result remain available. Pipeline state flushes:

```text
E2E-A-R2: PASS -> VERIFIED
E2E-A: RE_REVIEW -> VERIFIED -> INTEGRATION_READY
```

## 5. Dependent Task C starts only after A passes

C declares:

```text
dependencies = [E2E-A, E2E-B]
```

It remains `READY` but unscheduled until both dependencies are accepted. The
trace confirms its Codex start is later than A's revision 2 PASS.

## 6. Audit lookup

For every bundle:

```text
pipeline_bundles.bundle_id
pipeline_bundles.snapshot_hash
pipeline_bundles.bundle_hash
pipeline_bundles.bundle_path
pipeline_revisions.review_result_ref
```

The immutable bundle contains the source snapshot, patch, test logs,
implementation report, privacy manifest, review request, and manifest. The
review result remains outside the bundle so the reviewed hash never changes.
