```text
PROOF_NEGATIVE_EXECUTION: BLOCKED
SCENARIO_MUTATION_APPLICATION: BLOCKED
PRIOR_RESULTS_REGRESSION: PASS
GATE_AUTHORIZATION_BOUNDARY: PASS
MANIFEST_INTEGRITY: PASS WITH FINDINGS
FINAL_F1_RECHECK_3: BLOCKED
```

The validator now genuinely applies six mutation-defined scenarios and checks the illegal transition. Targeted proof scope, expiry interval, revocation epoch, archive action/state mismatch, command/proof target mismatch, and Receipt identity conflict checks execute successfully. The authorized validator returned zero errors: 24 schemas, 24 valid/boundary/invalid/version cases each, 12 semantic checks, 8 declared scenarios, and 2 YAML documents.

The final residual remains blocking. `SEM-ARCHIVE-SURFACE-RESTORE` is not executed: [the validator](<<F1_PACKAGE_ROOT>/tools/validate_design_package.py:342>) ignores its `base`, `archive_action_request`, and `expected` fields. It merely verifies that the scenario’s own `surfaces` array contains a hard-coded list. No restore request, exact approval/proof binding, or post-restore read-back is exercised.

Consequently, the scenario’s declared expectation—`RESTORE_REQUIRES_EXACT_APPROVAL_AND_READ_BACK`—is never consumed. Changing that expectation would not fail validation, contrary to the [fixture failure policy](<<F1_PACKAGE_ROOT>/fixtures/fixture_policy.v1.json:11>). The reported `semantic_scenarios_executed: 8` therefore overstates execution; it should not count [the declaration-only restore case](<<F1_PACKAGE_ROOT>/fixtures/semantic_scenarios.v1.json:48>) as executed.

There are two narrower coverage issues:

- `SEM-COMMAND-TAMPER` mutates the proof target, not a command field. It proves target mismatch, but not literal post-approval command-field tampering.
- Expiry checks `expires_at <= issued_at`, not expiry against a deterministic validation time. Receipt replay checks equal `receipt_id` plus differing `raw_hash`, without exercising authenticated conflict handling. These are meaningful checks, but narrower than their labels.

Also, [the 12-entry semantic-negative file](<<F1_PACKAGE_ROOT>/tools/validate_design_package.py:307>) is still only counted; its entries and expectations do not drive execution.

All prior passing findings remain intact: Receipt hash exclusions, typed event envelopes, `UNKNOWN -> VERIFICATION_PENDING`, verification completeness, assessment/reference traceability, and gate statuses remain correctly represented.

Integrity checks passed: all 75 Manifest file entries and all 76 checksum-ledger entries recompute exactly. The three upstream pins also match their live artifacts: freeze Manifest `A8B69D…C12C2`, freeze DSH `194109…2AC06`, and decision-pack Manifest `E6B894…28236`. `implementation_authorized` remains `false`; user acceptance remains pending; T00, C0b, C0c, G0, T01, T01a, and F1 implementation authorization remain unchanged. The active Recheck 3 raw/stderr files are the only unsealed reviewer outputs, consistent with the prior Manifest finding.

Required correction: replace the restore-surface declaration check with an actual restore scenario that applies a restore request, enforces exact Approval/Proof binding, rejects missing or mismatched authorization, and verifies fresh post-restore read-back. Also bind execution to each scenario’s declared `expected` value rather than a hard-coded surface-list predicate.