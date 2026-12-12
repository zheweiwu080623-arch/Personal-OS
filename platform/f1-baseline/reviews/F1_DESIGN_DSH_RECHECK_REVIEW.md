```text
B01_AUTHORIZATION_PROOF: PASS WITH FINDINGS
B02_RECEIPT_AUTHENTICITY: BLOCKED
B03_EVENT_ENVELOPE: BLOCKED
B04_STATE_MACHINE: BLOCKED
B05_API_IDEMPOTENCY: RECONCILED
B06_VERIFICATION_COMPLETENESS: PASS WITH FINDINGS
MAJOR_CORRECTIONS: BLOCKED
GATE_AUTHORIZATION_BOUNDARY: PASS
MANIFEST_INTEGRITY: PASS WITH FINDINGS
FINAL_F1_RECHECK: BLOCKED
```

The validator passes: 24 schemas, 24 valid/boundary/invalid/version fixtures, 12 semantic checks, two YAML contracts, zero errors. That result does not cover the remaining semantic gaps.

**Blocking residuals**

- **B-02:** The Receipt hash excludes only `executor_authenticity`, so it includes `received_at` ([execution_receipt.v1.schema.json](<<F1_PACKAGE_ROOT>/schemas/execution_receipt.v1.schema.json:32>)). In the fixture, `received_at` occurs after completion and after proof issuance, making it unknowable to the signing Executor ([core.valid.json](<<F1_PACKAGE_ROOT>/fixtures/core.valid.json:267>)). Define `received_at` as executor-observed time, or exclude it from the canonical Receipt hash.

- **B-03:** All 14 AsyncAPI messages reference the envelope, but `event_type` is unconstrained and `payload` is only `"type": "object"` ([event_envelope.v1.schema.json](<<F1_PACKAGE_ROOT>/schemas/event_envelope.v1.schema.json:12>)). Every channel therefore accepts every event type and arbitrary payload, contradicting the claimed nested-domain validation.

- **B-04:** `UNKNOWN` may only transition to `DISPATCHING` or `FAILED` ([state_transitions.v1.json](<<F1_PACKAGE_ROOT>/events/state_transitions.v1.json:54>)). Reconciliation read-back that finds the target applied cannot enter `VERIFICATION_PENDING`, because verification transitions begin only at that state ([state_transitions.v1.json](<<F1_PACKAGE_ROOT>/events/state_transitions.v1.json:78>)). Receipt was added, but complete recovery remains unencoded.

**Material findings**

- B-01’s proof schema and both `$ref`s are correct. Negative coverage remains incomplete for command tampering, proof `revocation_epoch`, executor-scope mismatch, expiry, and archive action/state binding.
- B-06 requires an object, fresh timestamp, freshness, and evidence candidate for success. Empty objects and empty-string evidence references remain schema-valid.
- Assessment conditionals do not require `method.model_used` or `model_output_ref` for `MODEL_ASSISTANCE`, do not require a user override for `USER_DECISION`, and do not bind deterministic mode consistently ([assessment.v1.schema.json](<<F1_PACKAGE_ROOT>/schemas/assessment.v1.schema.json:51>)).
- Pigeon fields are now aligned. Typed refs are improved, but remaining task references are still bare strings.
- Traceability includes OD-06/OD-07 and uses the correct archive schema name, but OD-04 remains absent from the main traceability table.
- Semantic fixtures remain assertions rather than complete distinct negative instances; required Receipt replay/conflict, transition-legality, and archive-surface/restore cases are absent.
- OpenAPI covers the catalogued operations through one archive action endpoint rather than the two paths listed in the catalog. The action enum makes the behavior equivalent, but the documents should be aligned.

The Manifest’s 66 entries, 67-file checksum ledger, R2 freeze manifest, freeze DSH result, and decision-pack manifest all match byte-for-byte. The current recheck output files remain undeclared reviewer-owned exclusions. No gate status or implementation authorization was expanded.