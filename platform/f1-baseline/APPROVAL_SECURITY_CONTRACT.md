# Approval Security Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Trusted channel

Frozen decision:

```text
DEDICATED_UOS_UI
+ OS_AUTHENTICATED_RPC
+ SHORT_LIVED_EXACT_ACTION_PROOF
```

## 2. Approval request

UOS presents:

- user-readable action summary;
- exact target and target owner;
- expected target version;
- parameters;
- canonical parameter hash;
- irreversible side effects;
- expiry;
- verification contract.

## 3. RPC boundary

Trusted UI calls UOS authority service over an OS-authenticated local channel.
The channel establishes process/channel identity and user-interaction provenance;
it does not authenticate itself as approval.

## 4. Exact action proof

Abstract proof contains:

```text
proof_version
approval_id
transaction_id
proposal_id
proposal_revision
command_hash
target_owner
target_id
expected_target_version
parameter_hash
nonce
issued_at
expires_at
revocation_epoch
executor_scope
```

The proof may be signed or online-validated. Concrete algorithm is a G0 task.

## 5. Atomic consume

One local UOS transaction must:

1. CAS Approval `APPROVED -> CONSUMED`;
2. append ExecutionCommand;
3. append outbox item;
4. move transaction to `DISPATCHING`.

If crash recovery is used, a durable `DISPATCH_PENDING` intent precedes the
operation and recovery recreates the exact command. The Approval cannot be
re-armed.

## 6. Revocation and expiry

- A proof is invalid after expiry or revocation epoch.
- An AuthorizationProof with `revocation_epoch` lower than the Approval's
  current `revocation_epoch` is rejected.
- A withheld command expires.
- A consumed Approval cannot be reactivated.
- Changed action requires a new Proposal revision and Approval.

## 7. Failure recovery

| Failure | Result |
|---|---|
| consume succeeds, command append fails | recovery from dispatch intent; transaction UNKNOWN until reconciled |
| command append succeeds, outbox append fails | local transaction retry or explicit partial-state reconciliation |
| Agent never receives command | command expires; no execution |
| Executor rejects proof | no mutation; refusal audit |
| Evidence ingestion fails after execution | verify target, then repair evidence link; approval is not reusable |

## 8. Required tests

- concurrent one-use consume;
- bad fingerprint/action/target/version;
- expired/revoked/replayed proof;
- Agent mutation of command bytes;
- crash at each atomic boundary;
- failure audit for every rejection.
