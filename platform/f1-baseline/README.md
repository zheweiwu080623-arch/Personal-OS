# Personal OS F1 Foundation Contract Design R1

> **STATUS**: PROPOSED — DSH PASS WITH FINDINGS — USER ACCEPTANCE PENDING  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING  
> **F1_AUTHORIZATION**: CONTRACT DESIGN ONLY

## Purpose

This package converts the frozen R2 architecture into proposed, testable
contracts for future implementation.

It contains:

- canonical object schemas;
- ownership and writer rules;
- cross-project API and event envelopes;
- transaction, approval, receipt, restore and verification semantics;
- migration and compatibility planning;
- synthetic acceptance tests;
- machine-readable schemas, OpenAPI/AsyncAPI, and fixtures.

## Non-claims

- No business repository was modified.
- No schema was deployed.
- No data migration occurred.
- No real service, API, connector or private data was accessed.
- No Approval UI, Executor, signing mechanism or runtime was implemented.
- DSH PASS would not make these contracts user-accepted or implemented.

T00, C0b Phase B, C0c, G0, T01 and T01a retain their prior status.

## Reading order

1. `F1_SCOPE_AND_DEPENDENCY_MAP.md`
2. `F1_REQUIREMENT_TRACEABILITY.md`
3. `IMPLEMENTATION_GAP_REGISTER.md`
4. `OWNERSHIP_AND_WRITER_MATRIX.md`
5. `CANONICAL_SCHEMA_CATALOG.md`
6. `API_CONTRACT_CATALOG.md`
7. `EVENT_CONTRACT_CATALOG.md`
8. `TRANSACTION_STATE_MACHINE.md`
9. `IDEMPOTENCY_AND_RECOVERY.md`
10. Security, adapter, assessment, evidence, retention and migration documents
11. `SYNTHETIC_ACCEPTANCE_TEST_PLAN.md`
12. `G0_TECHNICAL_DEPENDENCIES.md`
13. `F1_EXIT_CRITERIA.md`
14. `OPEN_QUESTIONS_AND_RISKS.md`

## Frozen baseline inputs

- [R2 Architecture Freeze Record](<<PERSONAL_OS_ROOT>/personal os/docs/architecture/R2_ARCHITECTURE_FREEZE_R1_20261108/ARCHITECTURE_FREEZE_RECORD.md>)
- [R2 User Adjudication](<<PERSONAL_OS_ROOT>/personal os/docs/architecture/R2_USER_ADJUDICATION_R2_20261107/USER_ADJUDICATION_RECORD.md>)
- R2 Candidate Architecture at
  `<PERSONAL_OS_ROOT>/personal os/docs/architecture/COMPREHENSIVE_ARCHITECTURE_R2_20261107`

## Contract status vocabulary

- `EXISTING_IMPLEMENTED`: verified current behavior;
- `EXISTING_PARTIAL`: implementation exists but misses required invariants;
- `DOCUMENTED_ONLY`: described without a working implementation;
- `PROPOSED`: this design package;
- `MISSING`: no implementation or contract evidence;
- `CONFLICTS_WITH_FROZEN_BASELINE`: current behavior contradicts a frozen rule.
