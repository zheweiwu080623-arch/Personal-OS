```text
B01_PROOF_NEGATIVES: BLOCKED
B02_RECEIPT_HASH: PASS
B03_TYPED_EVENTS: PASS
B04_UNKNOWN_RECOVERY: PASS
B06_VERIFICATION_COMPLETENESS: PASS
ASSESSMENT_REFS_TRACEABILITY: PASS
FIXTURE_DEPTH: BLOCKED
GATE_AUTHORIZATION_BOUNDARY: PASS
MANIFEST_INTEGRITY: PASS WITH FINDINGS
FINAL_F1_RECHECK_2: BLOCKED
```

The contracts now correctly exclude both `executor_authenticity` and `received_at` from the Receipt hash; all 14 AsyncAPI messages constrain `event_type` and payload; `UNKNOWN -> VERIFICATION_PENDING` is conditioned on authenticated target evidence; and the other targeted semantic corrections hold.

The remaining blocker is executable proof-negative coverage. [validate_design_package.py](<<F1_PACKAGE_ROOT>/tools/validate_design_package.py:302>) only counts scenario IDs. It does not apply the declared mutations or enforce their expected outcomes. Consequently, executor-scope mismatch, proof expiry, archive action/state mismatch, and related scenarios are declarations rather than executed tests. Proof `revocation_epoch` rejection is also not exercised directly.

The validator passes, all 71 Manifest entries and 72 checksum entries recompute exactly, and all three upstream pins match their actual artifacts. The active `RECHECK2` raw/log files remain undeclared reviewer-owned outputs. No gate or implementation authorization expanded.