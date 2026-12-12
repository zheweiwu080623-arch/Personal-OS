# F1 Scope and Dependency Map

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Authorized scope

This task authorizes contract and design work under
`F1_FOUNDATION_CONTRACT_DESIGN_R1_20261108`.

Allowed:

- read-only source and document inspection;
- schemas, API/event contracts, examples and fixtures;
- offline schema/fixture validation;
- DSH document review.

Not allowed:

- business code changes;
- schema deployment or data migration;
- real service/API/MCP/connector calls;
- real private data;
- Approval/Executor implementation;
- Git mutation.

## 2. Gate dependency

| Gate | Applies to F1 contract design? | Applies to F1 implementation? | Current |
|---|---|---|---|
| R2 freeze | yes; baseline required | yes | FROZEN |
| T00 Final Gate | no automatic implication | yes for P1 implementation | NOT PASS |
| C0b Phase B | no | required where dynamic behavior is claimed | NOT RUN / NOT AUTHORIZED |
| C0c / D-07 / D-08 | no | required deliverable closure | NOT AUTHORIZED |
| G0 design gate | design-review context remains relevant | mandatory before implementation | NOT AUTHORIZED |
| T01/T01a | not reclassified as PASS | BLOCKED | BLOCKED |

The newer user F1 Design task permits design work. It does not turn any gate
into PASS and does not authorize implementation.

## 3. Roadmap-era conflict

The older Master Plan requires a P1 design-gate sequence before P1 execution.
The frozen R2 baseline and the current explicit F1 Design task are later user
decisions. Resolution for this package:

- this package may define F1 contracts;
- it may not claim P1-T01 or G0 PASS;
- implementation remains blocked by current gates.

This is recorded as `DEP-01` in `OPEN_QUESTIONS_AND_RISKS.md`.

## 4. Design dependencies

| Workstream | Depends on | Can be completed now |
|---|---|---|
| Object/ownership contracts | Frozen OD-01/02/03 and AD-01/02 | yes |
| Approval proof abstraction | Frozen OD-05/06 | yes; concrete crypto deferred to G0 |
| Receipt authenticity abstraction | AD-02 | yes; concrete mechanism deferred |
| Pigeon source contract | OD-08; synthetic-only P1 | yes |
| Archive/restore contract | OD-04, AD-01 | yes; implementation not |
| Transaction/recovery | R2 transaction framework | yes |
| Migration plan | current code inventory | design only |
| Live behavior proof | C0b/G0/T01 gates | no |

## 5. Explicitly deferred to G0/implementation

- signature or key algorithm;
- Windows ACL/AppContainer mechanism details;
- actual storage engine implementation;
- final JSON Schema field approval;
- API server implementation;
- migration execution;
- UI final design;
- production retention durations.
