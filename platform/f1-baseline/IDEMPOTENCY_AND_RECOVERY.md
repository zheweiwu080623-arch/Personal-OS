# Idempotency and Recovery

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Idempotency identity

Canonical key:

```text
sha256(
  transaction_id
  + command_id
  + target_owner
  + target_id
  + expected_target_version
  + canonical_parameter_hash
)
```

### 1.1 `canonical_json_v1`

All hashes use UTF-8 JSON with:

- lexicographically sorted object keys;
- no insignificant whitespace (`separators=(",", ":")`);
- Unicode NFC string normalization;
- RFC3339 UTC timestamps;
- lowercase SHA-256 hex;
- numbers normalized to shortest finite JSON representation;
- absent and `null` values not treated as equivalent.

Hash domains:

- `canonical_parameter_hash` hashes only the canonical `action.parameters` object;
- `command_hash` hashes the complete command object excluding `command_hash` and
  `authorization_proof`;
- `executor_authenticity.receipt_hash` hashes the Receipt excluding the entire
  `executor_authenticity` object and UOS-only `received_at`, avoiding
  self-reference and post-signing mutation;
- signatures/proofs are domain-separated with their contract name.

Keys are immutable for retries. A changed key requires a new Proposal and
Approval.

## 2. Outbox

UOS writes:

- transaction state;
- immutable ExecutionCommand;
- exact approval proof reference;
- idempotency key;
- dispatch deadline.

The command becomes visible only after durable commit.

## 3. Inbox

Executor/UOS inbox:

- appends message before acknowledgement;
- deduplicates by command/message ID and idempotency key;
- records delivery attempts;
- never destroys previous attempt evidence.

## 4. Acknowledgement

- ack after durable local record;
- unknown ack triggers replay with same key;
- duplicate replay returns original result or `NO_CHANGE`;
- ack does not imply target verification.

## 5. Recovery matrix

| Failure | Recovery | Forbidden shortcut |
|---|---|---|
| UOS crash before dispatch intent commit | no command exists; retry create | infer approval consumed |
| Approval consumed, command/outbox transaction fails | deterministic recreate exact command from pending intent | re-arm same Approval |
| UOS crash after outbox commit | replay same command | create new approval |
| Agent withholds command | expire proof after deadline | reuse proof later |
| Executor crashes before target read | retry after idempotency check | mark success |
| Executor mutates but Receipt absent | independent target read; reconcile | blindly retry |
| Receipt duplicated | dedupe by receipt ID/key | duplicate Evidence |
| Receipt authentication fails | quarantine UNKNOWN; do not accept | trust Agent transport |
| Target read unavailable | UNKNOWN | DONE from timeout |
| Target mismatch | NOT_DONE | BLOCKED as completion |
| External delivery queued/submitted | record delivery status only | mark UOS transaction DONE |

## 6. Reconciliation owner

- UOS transaction recovery service owns transaction/inbox/outbox recovery.
- Cairn archive Executor owns local mutation recovery.
- A user may approve a new Proposal if the old authorization is no longer
  recoverable.
- Agent may retry transport but cannot alter state semantics.

## 7. Evidence

Every reconciliation appends an Event even when no state change is found.
