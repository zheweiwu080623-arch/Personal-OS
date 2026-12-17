# Verification Report

> Status: baseline PASS; disposable migrated-preview verification PASS with
> declared partial states

## Baseline

All suites were re-executed from the original workspace on 2026-12-10:

| Component | Result |
| --- | ---: |
| Public Cairn | 126/126 test-file invocations |
| Internal Cairn | 150/150 test-file invocations |
| University OS | 825/825 |
| Pigeon | 23/23 |
| Agent Relay | 90/90 |
| Platform acceptance | 33 fixtures, 4/4 exit codes; F1 full semantic validator NOT RUN |
| Dataset Recorder | 44/44 |
| UOS Metadata Projection | 40/40 |
| Docs validator | PASS |
| Component registry | PASS |
| Pre-sanitization source scan | FAIL: 181 unallowlisted hits across 126 files in the 1,304-file include set |
| Derived sanitized source scan | PASS: 0 unallowlisted hits, 1,304 files |

Derived source manifest:
`CC13708FA18D0C42C5F0ABB2AF7BBA29776E4C77A5A64E04227334440A8066AD`.
Sanitized target:
`07D18AB3DEDEC4E343D85EED8FECBD8414523BD3BED91E4C3AB211FFA60E81E7`.
Expected target manifest:
`FDE04B0E702CFAB0E958758FFA897EC450A4A49C31275624327E7C987C8FC2C6`.

The pre-migration failures are expected and are not rewritten away. The
derived tree applies 168 content changes across 60 path-containing files, then
rescans the complete 1,304-file include set. The current public overlay has final
origin categories 168 sanitized, 58 overlaid/generated and 1,075 unchanged; the
full 1,304-file candidate lists 168 sanitized, 58 overlaid/generated and 1,078
unchanged.

The public snapshot branch excludes the three Pigeon `t2i_templates`; its
source-target scope is 1,301 files with 168 sanitized, 58 overlaid/generated
and 1,075 unchanged, and its aggregates are the values listed above.

## Migrated preview verification

【实测】A disposable local Git preview built from the sanitized source and root
assets completed the root verification pipeline:

```text
root verification: PARTIAL_PUBLICATION_BLOCKED
component verification: PARTIAL
public push gate: Blocked
```

| Component | Migrated result |
| --- | --- |
| Cairn | `150/150` test-file invocations |
| University OS | `825/825` unittest tests |
| Pigeon | `23/23` unittest tests |
| Agent Relay | `90/90` unittest tests |
| Platform acceptance | `33/33` fixture cases; F1 full validator `NOT RUN` |
| Dataset Recorder | `44/44` unittest tests |
| UOS Metadata Projection | `40/40` unittest tests |
| F1 derived package | separate verifier `PASS`; runtime component `NOT_RUN` |
| CWP | `NOT_RUN_EXPECTED`; source not located |
| Current-tree privacy | `PASS`, 1,387/1,387 tracked files, zero unallowlisted hits |
| Single-commit preview history privacy | `PASS`, 1,388 diff segments, zero unallowlisted hits |
| Integration and negative controls | `54/54` |
| Changed-file syntax/behavior matrix | 168 distinct changed paths; 167 PASS checks and 2 declared NOT_RUN checks (169 check events); `PASS_WITH_DECLARED_NOT_RUN` and machine-readable C# evidence |
| Source-target hashes (public branch) | `1,301/1,301` |
| Final tracked-tree manifest | `1,429/1,429` |
| Proposed-asset source and target freeze | `114/114` |
| Root verification idempotence | two structurally identical `PARTIAL_PUBLICATION_BLOCKED` runs |

The preview uses a disposable validation commit only. It is not the final
canonical staging clone and cannot substitute for the subsequent DSH review.

## Migrated-tree gate

The final version now includes:

- component source-to-target hash comparison;
- line-ending-aware canonical comparison;
- exact test-count parsing;
- root verification summary;
- CI job evidence;
- security/history scans;
- independent DSH final review.

Platform remains `PARTIAL / F1_FULL_VALIDATOR_NOT_RUN`; it is not a full
platform PASS. F1 is a validated derived package with runtime `NOT_RUN`.
University OS, Agent Relay, the Platform, F1, Dataset Recorder and UOS Metadata
Projection remain unlicensed for public redistribution. Actual staging-tree
tests on the real subtree history and DSH final review remain required before
this report can be promoted from preview evidence to final migration evidence.

## Project Task Workbench verification — 2026-12-16

【实测】The `feat/project-task-workbench` slice was verified locally in an
isolated/disposable environment. Historical counts above are retained as the
migration baseline rather than overwritten.

| Check | Result |
| --- | ---: |
| Cairn portable (`node tests/run-portable.mjs --json`, UTC) | `155/155`, zero failures |
| University OS (`python -X utf8 tests/run_tests.py`) | `837` tests, 0 failures/errors, 1 environment-optional skip |
| Agent Relay (`python -X utf8 -m unittest discover -s tests -p "test_*.py"`) | `161/161` |
| Project Task Workbench real Chrome E2E | `26/26` |
| Task-first landing and task-work-surface Chrome E2E | `20/20` |
| Documentation validator | PASS |
| Proposed asset freeze (`--freeze ... --tree .`) | PASS, 114/114 targets |
| Schemas / P0 object contracts | PASS |

The browser run used a disposable Cairn server, disposable synthetic
Research/Learning owner files and a disposable ScheduleLoop ledger. It drove
the real Relay CLI for Intent processing, approval, receipt acceptance and
rollback. Covered evidence includes exact TaskRef Run isolation, refresh and
cross-domain focus restore, explicit Research receipt acceptance, Learning
Artifact/receipt preparation, HITL approval before an Agent Task enters the
ledger, rollback to retained Stale audit records, repeated mount cleanup and
1440/900/600 responsive layouts. No uncaught browser exception or failed
module/API request occurred.

`apps/cairn/server.mjs` remains at 2,098 lines. No publication approval,
license decision, governance exception or redistribution-rights record was
created or rewritten by this slice. No push or merge was performed.
