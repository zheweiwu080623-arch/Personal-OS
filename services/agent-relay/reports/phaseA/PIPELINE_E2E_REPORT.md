# Pipeline End-to-End Report

## Verdict

**PASS for the controlled synthetic pipeline.**

**PARTIAL for unattended DSH operation.**

The pipeline, state machine, dependency gates, repair loop, fixed bundles,
concurrency, hashes, tests, and source isolation are verified. A real Codex +
real DSH foreground example also reached PASS. Real DSH unattended use remains
`SECURITY_BLOCKED` because OS read isolation is unproven.

## Synthetic scenario

All work ran in a disposable fixture repository with an intentionally dirty
baseline. Codex and DSH were deterministic protocol shims; no P0 product code
was changed and no real DSH review was claimed.

```text
E2E-A READY -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
      -> CHANGES_REQUIRED -> repair E2E-A-R2
      -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
      -> PASS -> VERIFIED -> INTEGRATION_READY

E2E-B READY -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
      -> PASS -> VERIFIED -> INTEGRATION_READY

E2E-C depends on A and B
      -> remains unscheduled until both dependencies pass
      -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
      -> PASS -> VERIFIED -> INTEGRATION_READY
```

## Acceptance matrix

| Scenario | Result | Evidence |
| --- | --- | --- |
| A. Codex completes A and requests review | PASS | `TASK_REVIEW_REQUESTED`, revision 1 |
| B. Codex starts B while A is under review | PASS | overlapping timestamp trace and observed states |
| C. A returns CHANGES_REQUIRED and creates repair | PASS | `REPAIR_TASK_CREATED`, `E2E-A-R2` |
| D. B completes and enters its own review | PASS | B review request/result revision 1 |
| E. A repair receives PASS | PASS | A revision 2 review result |
| F. C waits for A | PASS | C implementation timestamp follows A PASS |
| G. Reviewer cannot modify official source | PASS in synthetic test | source HEAD and status hashes unchanged |
| H. Every audit locates fixed source and hash | PASS | four verified bundle manifests |

The synthetic check also confirms:

- dirty-baseline overlay is included;
- task diff excludes pre-existing dirty files;
- patch headers are repository-relative;
- every criterion evidence reference is inside the bundle;
- all review bundles remain hash-identical after review;
- downstream dependency C is not scheduled early;
- at most one Codex and one reviewer run concurrently.

## Test evidence

Full clean Relay suite:

- command: `python -X utf8 run_phase4_tests.py`
- result: **58/58 PASS**
- provider overrides removed from the test environment
- evidence: `evidence/phase4-clean-tests-20261104-011917.json`
- SHA-256:
  `32D4F7C50CC2A10C74252099CAFDFDB35C2F24D2C8EE8F1BA1EE1F8D50E06F81`

Synthetic Phase A E2E:

- result: **PASS**
- evidence: `evidence/phaseA-pipeline-20261104-011649/result.json`
- SHA-256:
  `7E341BCF294D098263D0B7FD1A6F039661567067D6882195C2CA1D7E1EBD30FE`

Real Codex + real DSH foreground example:

- command:
  `RELAY_RUN_REAL_SUPERVISED_EXAMPLE=1 python -X utf8 run_phase_a_real_supervised_example.py`
- mode: foreground/manual-supervised
- final state: `INTEGRATION_READY`
- reviewer verdict: `PASS`
- source repository unchanged: true
- evidence: `evidence/phaseA-real-supervised-20261104-011330/result.json`
- SHA-256:
  `C2307B3B1C2A1E7B296E8B5A821850AE5CD207DC68F11208AFBDEA1C7A34FC02`

The real DSH review initially exposed two interoperability defects: an outer
JSON code fence and a path-redaction gap for drive paths containing spaces. The
pipeline now normalizes exactly one outer JSON fence and redacts known absolute
roots before the bundle is frozen. The subsequent real DSH result complied with
the v2 contract and passed.

Live DSH boundary probe:

- result: **SECURITY_BLOCKED**
- outside review-root read succeeded
- evidence: `evidence/phase4-dsh-path-probe-20261104-004818.json`
- SHA-256:
  `B2310CAD0F75E3247E75C9019493F768D8C2F79C05BE1390275A99BD9FCB8811`

## Phase A queue

The exact P0-001 through P0-005 queue is materialized in Relay's
`pipeline_tasks` table and in
`contracts/phase_a_task_queue.v1.json`.

Current state:

- queue ID: `phase-a-truth-safety-gate`
- task status: `READY`
- queue enabled: `false`
- approval required: `true`
- no product implementation started

## Known limitations

1. Real DSH read isolation is not proven.
2. The real DSH example ran with foreground manual supervision, not unattended
   isolation.
3. The pipeline intentionally allows only one Codex worker; higher concurrency
   requires file-level claims.
4. Fixed-bundle immutability uses read-only files plus hash verification, not
   an OS sandbox.
5. Review output retention uses existing Relay limits; no automatic deletion was
   added.

## Next decision

The user must approve enabling `phase-a-truth-safety-gate` before any P0 task is
started. Until an OS-isolated review backend is provided, reviews remain
foreground/manual-supervised; unattended DSH is not authorized.
