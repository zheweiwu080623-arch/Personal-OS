# Cairn–UOS Adapter Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Read paths

Cairn exposes:

- SourceItem/SourceRevision by stable ref;
- Assessment by ID and source revision;
- operational Task snapshot;
- archive state lookup;
- archive/restore verification read.

UOS consumes refs; it does not copy mutable Cairn fields into personal state.

## 2. Task boundary

| Domain | Stable ref | Writer |
|---|---|---|
| Cairn operational task | `ext:cairn:task:<uuid>` | Cairn |
| UOS planning task | `uos:task:<id>` | UOS |

Prohibited:

- title-based merge;
- mutable field copy;
- dual write;
- UOS silent status mutation of Cairn tasks.

A cross-owner status change is an approved ExecutionCommand.

## 3. Assessment and Opportunity

UOS CuratedOpportunity carries:

- source item/revision refs;
- Assessment refs;
- local user status/rationale;
- stale marker when upstream revisions change.

Cairn does not write UOS Opportunity.

## 4. Executor API

Cairn exposes only narrow action contracts for archive/restore. Payload is
exact-action-scoped, proof-validated, target-version checked and idempotent.

## 5. Verification API

Read-only target endpoint returns:

- target ID;
- canonical archive/active state;
- state version;
- observation timestamp;
- source revision/hash.

It does not return the Executor's success assertion as verification.

## 6. Failure behavior

- Cairn unavailable: UOS marks source unavailable/UNKNOWN.
- stale revision: Opportunity marked stale; no silent update.
- proof rejection: no mutation.
- target mismatch: NOT_DONE.
