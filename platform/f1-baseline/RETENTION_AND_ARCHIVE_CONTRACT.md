# Retention and Archive Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Distinct concepts

| Concept | Meaning |
|---|---|
| Archive | Hide from active surfaces; preserve explicit lookup/restore |
| Restore | Authorized transition back to active state |
| Purge | Physical deletion under owner retention policy |
| Retention | Owner-specific lifetime/export/deletion rule |
| Evidence Sealing | Freeze and verify an evidence package |

No generic Archive API combines all five.

## 2. Synthetic P1 pilot

- only synthetic archived rows may receive temporary purge exemption;
- evidence must be sealed and checked before cleanup;
- cleanup occurs under explicit owner task;
- cleanup evidence includes scope, count, hashes, timestamp, residual check;
- exemption is not permanent retention.

## 3. Real data

Before F7:

- each owner defines retention policy;
- export/deletion authority is explicit;
- user visibility and audit are defined;
- no synthetic default is reused.

## 4. Archive event

Minimal archive event remains immutable and separate from notification content.

## 5. Retention cleanup event

Cleanup produces:

- policy ID/version;
- owner;
- objects/count in scope;
- sealed evidence ref;
- cleanup result;
- residual verification;
- timestamp.
