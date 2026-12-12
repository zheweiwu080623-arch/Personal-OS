# DSH F1 Design Review Summary

> **STATUS**: F1 DESIGN REVIEW PASS WITH FINDINGS — USER ACCEPTANCE PENDING

## Initial verdict

`BLOCKED`

The initial review confirmed the design package and offline validator but found
six blocking machine-contract gaps:

- incomplete exact-action authorization proof fields;
- Receipt authenticity mismatch;
- missing event envelope in AsyncAPI;
- inconsistent state definitions and transitions;
- incomplete API idempotency/operation coverage;
- verification schema allowed `DONE` without fresh observation/evidence.

Major findings covered hash canonicalization, typed cross-owner references,
Assessment constraints, Pigeon field alignment, traceability omissions, and
fixture depth.

## Correction status

- added normative `authorization_proof.v1`;
- made ExecutionCommand/archive action reference full proof;
- made Receipt reference full `executor_authenticity.v1`;
- added normative `event_envelope.v1` and missing events;
- aligned proposal/receipt/execution delivery states with transition tables;
- added all catalogued API operations and common Idempotency-Key;
- made verification success require observation/evidence;
- added canonical JSON/hash rules;
- added typed references;
- added Assessment rule/model/human override fields;
- aligned Pigeon outbox schema;
- completed OD-06/OD-07 traceability;
- added distinct boundary overlays and semantic negative fixtures.

## Final recheck

First recheck result: `BLOCKED`.

Residuals addressed:

- Receipt hash now excludes UOS-only `received_at`;
- AsyncAPI now constrains each message event type and payload;
- `UNKNOWN -> VERIFICATION_PENDING` reconciliation is encoded;
- proof and archive binding negative scenarios are explicit;
- success verification now requires a non-empty observed object and evidence refs;
- Assessment model/user-decision conditions are enforced;
- typed task/opportunity refs and OD-04 traceability are present;
- distinct boundary overlays and concrete semantic scenarios were added.

Final targeted recheck:

```text
PROOF_NEGATIVE_EXECUTION: PASS WITH FINDINGS
SCENARIO_MUTATION_APPLICATION: PASS
PRIOR_RESULTS_REGRESSION: PASS
GATE_AUTHORIZATION_BOUNDARY: PASS
MANIFEST_INTEGRITY: PASS WITH FINDINGS
FINAL_F1_RECHECK_3: PASS WITH FINDINGS
```

No blocking finding remains. Retained non-blocking findings:

- authenticated inbox conflict transition needs implementation-phase execution;
- per-surface suppression state needs the future isolated service tests;
- post-restore read-back freshness should later use a mutation timestamp rather
  than proof issuance time.

Final raw report: `reviews/F1_DESIGN_DSH_FINAL2_REVIEW.md`.

Initial raw report: `reviews/F1_DESIGN_DSH_REVIEW.md`.
