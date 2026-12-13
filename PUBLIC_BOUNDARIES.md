# Public Boundaries

This file controls what may be pushed to the **Public** GitHub remote. The local
candidate monorepo may contain reviewed source that is not yet approved for
public redistribution; directory co-location never grants publication authority.

The current `public_push_gate` is `Allowed` for the public snapshot branch
`feat/monorepo-public-snapshot-2026-12-12`, recorded by the owner's publication
decision of 2026-12-12.

The `feat/phase-b-schedule-loop` branch is additionally approved for push as an
EXPERIMENTAL `MINI_COLLABORATION_LOOP` feature branch. It is NOT the CWP /
Collaboration Kernel, and the sealed F1 design implementation remains NOT
AUTHORIZED.

Owner decision 2026-12-14: the merge of `feat/phase-b-schedule-loop`
(Phase B / B.5 `MINI_COLLABORATION_LOOP`, head `5f92886`) into `main` is
explicitly authorized. The merged capability remains an EXPERIMENTAL mini
collaboration loop: it is NOT the CWP / Collaboration Kernel, NOT the sealed
F1 design implementation, and it never writes Cairn's `codex-planner.db`
(Cairn only reads the masked projection; loop state lives in the loop ledger
and University OS projections).

Phase B.5 wiring (intake → Ingest/Planner → risk-based HITL → write-back to
University OS projections → Cairn Today gadget → completion feedback) is
implemented with deterministic offline tests in CI. Real DeepSeek calls are
only made when the operator configures `SCHEDULE_LOOP_LLM_CMD` /
`UNIVERSITY_OS_LLM_CMD`; no credential or endpoint value is ever written into
code, logs, fixtures or documentation.

## Included after component and license approval

- architecture and design rationale;
- ownership rules;
- repository map and implementation matrix;
- component registry and contract schema;
- component source, tests, contracts and synthetic fixtures listed in
  `SOURCE_DISPOSITION.json` and approved by the publication decision;
- release notes and verification evidence;
- synthetic demo instructions;
- screenshots captured from a running build with isolated synthetic data;
- security and contribution guidance.

## Always excluded

- personal data and personal reports;
- user goals, schedules, tasks, memories, observations, and evidence records;
- email, calendar, browser, and attachment content;
- credentials, tokens, cookies, private keys, and account IDs;
- runtime databases, logs, caches, backups, and temporary files;
- unredacted private execution adapters and machine-specific configuration;
- reviewed portable Cairn/Pigeon Windows launch scripts are allowed only after
  machine paths and credentials are removed and static review passes; parser
  and syntax checks for `.vbs`/`.cmd` launchers are explicitly declared
  `NOT_RUN` because no side-effect-free parser is defined.

## Published without a redistribution license (owner decision)

- University OS, Agent Relay, Platform, F1 Contract Baseline, Dataset Recorder
  and UOS Metadata Projection are published with
  `LicenseRef-Owner-AllRightsReserved` notices: all rights reserved, no
  redistribution license granted.
- The Pigeon `t2i_templates` are excluded from the public candidate; their
  provenance and terms remain unconfirmed.
- Raw DSH traces, original private audit bundles, secrets and personal runtime
  state remain excluded.

## Publication rules

Before publishing a change:

1. run current-tree and full-candidate-history secret/personal-information
   scans;
2. verify that no generated state or runtime directory is tracked;
3. check component licenses, root-license scope and every source disposition;
4. check all links and version references;
5. separate verified facts from plans and limitations;
6. do not claim autonomous external execution without a real receipt and
   independently checked evidence;
7. use the status labels in `project-status.md` and the stage distinctions in
   `docs/IMPLEMENTATION_MATRIX.md`;
8. do not publish screenshots that expose personal data, credentials, local
   paths, live runtime databases, or a private wallpaper.

The public documentation may describe a capability without distributing the
private adapter that implements it on a particular machine.
