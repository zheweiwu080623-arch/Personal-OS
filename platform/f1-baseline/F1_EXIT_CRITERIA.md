# F1 Exit Criteria

> **STATUS**: PROPOSED — DSH PASS WITH FINDINGS — USER ACCEPTANCE PENDING  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Design exit criteria

- all required documents present;
- machine-readable schemas present;
- OpenAPI and event contract present;
- four fixture classes cover every schema;
- offline validation passes;
- DSH review reports no unresolved blocking finding;
- user acceptance recorded separately.

## 2. Contract completeness

- stable IDs;
- owner/writer;
- required/optional/nullability;
- enums;
- provenance;
- revisions;
- errors;
- compatibility policy.

## 3. Safety

- no implementation hidden in design;
- no real data;
- no permission bypass;
- no gate expansion;
- historical D11/C0a preserved;
- R2 hash binding verified.

## 4. Not exit criteria

- DSH PASS is not user acceptance.
- User acceptance is not F1 implementation authorization.
- F1 design completion is not G0 or T01 PASS.
