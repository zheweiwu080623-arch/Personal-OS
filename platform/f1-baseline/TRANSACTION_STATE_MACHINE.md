# Transaction State Machine

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Proposal lifecycle

```text
DRAFT -> PROPOSED -> PENDING_APPROVAL
                    -> DENIED | EXPIRED | CANCELLED
```

Proposal revisions are immutable. A changed target, parameter or verification
contract requires a new revision.

## 2. Approval lifecycle

```text
PENDING -> APPROVED -> CONSUMED
        -> DENIED
        -> EXPIRED
        -> REVOKED
```

Only UOS trusted channel may decide. Only one decision/consume succeeds.

## 3. Execution lifecycle

```text
APPROVED -> DISPATCH_PENDING -> DISPATCHING
                              -> RECEIPT_RECEIVED
                              -> FAILED | UNKNOWN | EXPIRED | CANCELLED
```

`DISPATCH_PENDING` stores exact command hash and idempotency key before
consuming Approval.

`UNKNOWN -> VERIFICATION_PENDING` is allowed only after reconciliation finds
authenticated evidence that the target mutation already applied. It must not be
inferred from timeout or delivery status.

## 4. Receipt lifecycle

```text
RECEIVED -> AUTHENTICATED -> ACCEPTED
         -> REJECTED_AUTH
         -> DEDUPLICATED
         -> CONFLICTING
```

Only authenticated Executor Receipts may produce `RECEIPT_RECEIVED`.

## 5. Verification lifecycle

```text
VERIFICATION_PENDING -> DONE
                     -> NOT_DONE
                     -> PARTIAL
                     -> UNKNOWN
```

Operational `BLOCKED` is a coordination status and not a verification verdict.

## 6. External delivery lifecycle

```text
NOT_ATTEMPTED -> QUEUED -> SUBMITTED -> CONFIRMED_EXTERNAL
                       -> FAILED
                       -> FALLBACK_LOCAL
                       -> UNKNOWN
```

This state does not determine User Transaction completion.

## 7. Canonical transaction projection

| Internal condition | Projection |
|---|---|
| Receipt unauthenticated | `DISPATCHING` or reconciliation `UNKNOWN` |
| Receipt APPLIED/NO_CHANGE | `VERIFICATION_PENDING` |
| Receipt FAILED/REJECTED | `FAILED` |
| Receipt UNKNOWN | `UNKNOWN` |
| Verification DONE | `DONE` |
| Verification NOT_DONE | `NOT_DONE` |
| Verification PARTIAL | `PARTIAL` |
| Verification UNKNOWN | `UNKNOWN` |

## 8. Illegal transitions

- Proposal directly to `DONE`.
- Approval `CONSUMED` back to `APPROVED`.
- Receipt directly to `DONE`.
- Operational `BLOCKED` used as a VerificationResult.
- `UNKNOWN` retried as if the target had not changed.
- External delivery success treated as target verification.
- Any Agent mutation from `PROPOSED` to `APPROVED`.
