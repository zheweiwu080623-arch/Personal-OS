# F1 Requirement Traceability

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Frozen decisions to contracts

| Requirement | Source | Contract/artifact |
|---|---|---|
| Cairn external acquisition/Assessment | R2 freeze | `source_item.v2`, `assessment.v1`, Cairn adapter |
| UOS personal context/Proposal | R2 freeze | `context_snapshot.v1`, `action_proposal.v1` |
| User final authority | UD-01/UD-08/OD-05/AD-01 | `approval.v1`, approval security contract |
| Agent coordination only | UD-01/OD-03 | Agent boundary, session summary |
| Cairn local write authentication | UD-08/OD-06 | Approval proof interface + Cairn/UOS adapter |
| Owner-scoped Executor | R2 transaction chain | `execution_command.v1`, Executor proof contract |
| Receipt/Evidence/Verification separation | R2/AD-02 | receipt, evidence, verification schemas |
| Task D11 layered model | OD-01 | `planning_task.v1`, TaskRef in Cairn/UOS adapter |
| Opportunity R2 B | OD-02 | `curated_opportunity.v1`, Cairn/UOS adapter |
| Session R2 A | OD-03 | `session_summary.v1` |
| Dashboard selective extraction | OD-07 | `CAIRN_UOS_ADAPTER_CONTRACT.md`, Dashboard boundary |
| Restore exact action | AD-01 | `archive_action_request.v1`, state machine |
| Synthetic Pilot cleanup | OD-04 | retention contract, cleanup event |
| Receipt authenticity | AD-02 | Executor authenticity interface |
| Pigeon upstream adapter | OD-08 | Pigeon outbox contract |
| Relay schema reference | OD-09 | Relay boundary document |
| Deterministic Assessment | OD-10 | Assessment contract |
| Per-owner retention | OD-11 | retention contract |

## 2. Non-negotiable invariants

| ID | Invariant | Enforced by |
|---|---|---|
| INV-01 | Proposal != Approval | schema IDs and states |
| INV-02 | Receipt != Evidence | separate schemas/writers |
| INV-03 | Evidence != FACT | verification required |
| INV-04 | Executor report != verified state | independent verifier |
| INV-05 | No Agent-owned Approval | Approval writer UOS trusted channel |
| INV-06 | One canonical writer | ownership matrix |
| INV-07 | No cross-owner DB mutation | API/event contracts |
| INV-08 | Exactly-once logical effect | idempotency/outbox |
| INV-09 | Target mismatch is NOT_DONE | verification schema |
| INV-10 | Unknown stays UNKNOWN | state/recovery contracts |

## 3. Gap mapping

Implementation discrepancies are listed in `IMPLEMENTATION_GAP_REGISTER.md` and
do not modify the frozen requirements.
