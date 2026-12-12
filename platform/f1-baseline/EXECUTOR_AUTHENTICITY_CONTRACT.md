# Executor Authenticity Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Frozen requirement

Every ExecutionReceipt requires independently verifiable Executor identity and
source proof. `executor_id` alone is invalid.

## 2. Abstract proof interface

```text
executor_authenticity.v1
  proof_type
  executor_id
  issuer
  issued_at
  expires_at
  receipt_hash
  command_hash
  nonce
  revocation_epoch
  proof_material_ref
```

`proof_material_ref` points to the actual signature, process identity assertion,
or authenticated channel evidence. The algorithm and key lifecycle are deferred
to G0.

`receipt_hash` is computed with `canonical_json_v1` over the Receipt with the
entire `executor_authenticity` and UOS-only `received_at` properties removed.
This exclusion is normative: it avoids self-reference and keeps the signature
computable before UOS receives the Receipt.

## 3. Validation responsibility

UOS receipt inbox validates:

- Executor is registered;
- proof binds exact Receipt hash;
- proof binds command/transaction;
- proof is current and not revoked/replayed;
- Executor is allowed for action/target.

Agent may transport Receipt and proof but cannot mint either.

## 4. Failure outcomes

| Proof result | Receipt action | Transaction |
|---|---|---|
| valid | accept | map outcome |
| missing | reject as unauthenticated | remain DISPATCHING/UNKNOWN |
| wrong receipt hash | reject | UNKNOWN reconciliation |
| expired/revoked | reject | UNKNOWN; target may require read-back |
| unregistered Executor | reject | UNKNOWN; security event |
| valid but outcome UNKNOWN | accept report | UNKNOWN reconciliation |

## 5. Replay protection

Receipt ID, command ID, nonce and idempotency key are deduplicated. A repeated
valid Receipt returns the first accepted result; conflicting payload with the
same identity is a security event.

## 6. G0 dependencies

- concrete proof technology;
- credential/signature/key lifecycle;
- same-user process isolation;
- revocation distribution;
- test harness mechanics.
