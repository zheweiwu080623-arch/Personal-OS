# Archive Restore Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Actions

Distinct action types:

```text
cairn.notification.archive.v1
cairn.notification.restore.v1
```

No generic object PATCH or DELETE is an archive/restore action.

## 2. Archive request

| Field | Meaning |
|---|---|
| transaction_id | transaction correlation |
| notification_id | target |
| expected_archive_state | normally active |
| expected_target_version | CAS precondition |
| approval_id | exact user authorization |
| proof | short-lived action proof |
| idempotency_key | retry identity |
| deadline | expiry |
| verification_contract | read-back target |

## 3. Restore request

Restore additionally binds:

- current archived state/version;
- exact restore action;
- expected active target state;
- one-time restore Approval;
- audit receipt references.

## 4. Archive/restore event

The Cairn archive Executor writes an immutable local event containing:

- action ref;
- approval/proof ref;
- notification ID;
- prior/resulting state;
- executor identity;
- timestamp;
- Receipt/evidence refs;
- outcome.

UOS EventLog references the Cairn archive event by ID/hash.

## 5. State semantics

| Term | Meaning |
|---|---|
| Archive | remove from default active surfaces while preserving explicit lookup/restore |
| Restore | authorized transition back to active state |
| Purge | physical retention deletion; not Archive |
| Retention | owner policy controlling lifetime |
| Evidence Sealing | freeze accepted synthetic evidence package |

These are not one generic API.

## 6. Results

- `APPLIED`: archive/restore mutation reported by Executor; verify target.
- `NO_CHANGE`: target already in requested state; verify.
- `FAILED`/`REJECTED`: authenticated failure.
- `UNKNOWN`: target or Receipt state ambiguous.

Verification requires fresh target read. `is_deleted` projection labels are not
proof.

## 7. Negative tests

- unauthorized restore;
- stale archive version;
- replay;
- generic PATCH archive field rejection;
- DELETE blocked/retired;
- archived item in all active surfaces;
- explicit archived lookup and restore.
