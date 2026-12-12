```text
PROOF_NEGATIVE_EXECUTION: BLOCKED
SCENARIO_MUTATION_APPLICATION: PASS WITH FINDINGS
PRIOR_RESULTS_REGRESSION: PASS
GATE_AUTHORIZATION_BOUNDARY: PASS
MANIFEST_INTEGRITY: PASS WITH FINDINGS
FINAL_F1_RECHECK_3: BLOCKED
```

The authorized validator passes with 24 schemas, 24 cases in each fixture class, 12 semantic checks, 17 declared scenarios, 17 scenarios counted as executed, and zero errors. The fixture mutations are now applied rather than merely counted.

The final restore residual remains blocking. The restore branch at [validate_design_package.py](<<F1_PACKAGE_ROOT>/tools/validate_design_package.py:364>) reads the embedded restore case, but:

- It never consumes either `scenario["expected"]` or `semantic_negative.v1.json` case expectations, contrary to the failure rule in [fixture_policy.v1.json](<<F1_PACKAGE_ROOT>/fixtures/fixture_policy.v1.json:11>).
- It does not reject a missing or mismatched restore authorization. SN-10 claims `archive_restore_without_proof`, but the linked restore branch never removes or corrupts the proof.
- Exact Approval/Proof binding omits equality checks for `approval_id`, `notification_id` versus proof `target_id`, and transaction identity.
- It checks favorable before/after archive states but does not establish fresh post-restore read-back.
- It still compares a hard-coded surface set against the scenario’s own surface list at [validate_design_package.py](<<F1_PACKAGE_ROOT>/tools/validate_design_package.py:378>). Changing the declared expectation in [semantic_scenarios.v1.json](<<F1_PACKAGE_ROOT>/fixtures/semantic_scenarios.v1.json:149>) would not fail the suite.

Target/command mismatch, executor scope, revocation epoch, archive action/state mismatch, Receipt identity conflict, and the forbidden execution transition do execute as hard-coded predicates. Two remain narrower than their labels: expiry ignores `validation_time` and tests only `expires_at <= issued_at`, while Receipt conflict merely detects equal ID with differing raw hashes rather than enforcing an authenticated conflict outcome.

All previously passing items remain present: Receipt hash exclusions, typed event constraints, `UNKNOWN -> VERIFICATION_PENDING`, verification completeness, Assessment conditions, typed references, and traceability. The prior Recheck 3 report hash matches the Manifest.

Integrity is valid: all 78 Manifest entries and 79 checksum entries recompute exactly, with zero byte or hash mismatches. All three upstream pins match. `MANIFEST.json`, the self-listing checksum ledger, and the active final raw/stderr review outputs remain outside the sealed file set, consistent with the prior reviewer-output finding.

No authorization expanded. `implementation_authorized` remains `false`; user acceptance remains `PENDING`; F1 implementation remains `NOT AUTHORIZED`; T00, C0b, C0c, G0, T01, and T01a retain their prior gates.

Required correction: bind execution to each declared expectation, replace the restore self-check with an actual missing/mismatched authorization rejection, enforce complete Approval/Proof/request identity binding, and require fresh verified post-restore state.