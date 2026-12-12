# Implementation Gap Register

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

Read-only observations; no fix is authorized.

## 1. Cairn

| ID | Classification | Current evidence | Frozen requirement | Gap |
|---|---|---|---|---|
| GAP-C-01 | EXISTING_PARTIAL | `contracts/source-item.v1.schema.json`; `store.mjs` connector_data | SourceItem v2 with provenance/revision/freshness | Existing shape lacks full canonical revision/freshness envelope |
| GAP-C-02 | MISSING / EXISTING_PARTIAL | `signal.v1.schema.json`; priority/rule code | Persistent Assessment tied to SourceItem revision | No canonical durable Assessment object |
| GAP-C-03 | EXISTING_PARTIAL | `notifications.is_deleted`; generic PATCH | narrow archive/restore Executor | Primitive exists only as broad/dirty-worktree behavior |
| GAP-C-04 | CONFLICTS_WITH_FROZEN_BASELINE | `DELETE /api/notifications/:id` | no hard-delete archive bypass | physical deletion remains exposed |
| GAP-C-05 | MISSING | no dedicated archive Receipt/read-back verifier | Receipt + independent verification | no full chain |
| GAP-C-06 | EXISTING_PARTIAL | many read surfaces, inconsistent filtering | active-surface suppression | route audit and uniform semantics missing |

## 2. University OS

| ID | Classification | Current evidence | Frozen requirement | Gap |
|---|---|---|---|---|
| GAP-U-01 | EXISTING_PARTIAL | ProposalStore, WritePlanStore, schedule proposals | one ActionProposal contract | multiple proposal representations |
| GAP-U-02 | EXISTING_PARTIAL | `PermissionGate`; fingerprint and one-use concepts | atomic trusted-user Approval | no trusted channel/proof and known historical concurrency failure |
| GAP-U-03 | CONFLICTS_WITH_FROZEN_BASELINE | `consume()` can be called without fingerprint | fingerprint-bound consume | bypass path |
| GAP-U-04 | EXISTING_PARTIAL | `uos.receipt.append` | authenticated Receipt contract | free-text/default status, weak binding, no Executor proof |
| GAP-U-05 | EXISTING_PARTIAL | mutable Evidence view + JSONL EventLog | immutable evidence + append-only journal | view mutation semantics unresolved |
| GAP-U-06 | EXISTING_PARTIAL | completion evaluator | independent target read-back | evaluator consumes stored evidence; no target reader |
| GAP-U-07 | EXISTING_PARTIAL | SessionStore | UOS personal session summary | runtime conversation boundaries not canonicalized |

## 3. Pigeon

| ID | Classification | Current evidence | Frozen requirement | Gap |
|---|---|---|---|---|
| GAP-P-01 | EXISTING_PARTIAL | execution_status and delivery_status split | source envelope + independent states | no canonical Cairn source adapter envelope |
| GAP-P-02 | EXISTING_PARTIAL | local-drop fallback and synthetic checks | versioned outbox adapter | direct endpoint/legacy fallback remains |
| GAP-P-03 | MISSING | no UOS transaction correlation | transaction/command refs | communication facts are not joined to UOS transaction |

## 4. Relay and Dashboard

| ID | Classification | Current evidence | Frozen requirement | Gap |
|---|---|---|---|---|
| GAP-R-01 | EXISTING_PARTIAL | `agent_relay.receipt.v1` | field reference only | no UOS canonical receipt adapter; Relay runtime excluded |
| GAP-D-01 | EXISTING_PARTIAL | `cairn-dashboard` dirty worktree | selective extraction only | no extraction/API boundary |

## 5. Rule

These gaps must be addressed by future implementation tasks. This design package
does not patch them.
