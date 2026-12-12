# Relay Schema Boundary

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Reference use only

Agent Relay may inform:

- receipt identity;
- idempotency key;
- producer/version metadata;
- test/result artifact refs;
- terminal status/reason;
- complete artifact hashing.

## 2. Forbidden

- Relay runtime in P1;
- Relay task state as UOS user transaction state;
- Relay Approval or user authority;
- Relay worker lifecycle as Personal OS transaction lifecycle;
- shared mutable schema package before separate review.

## 3. UOS independent receipt

`execution_receipt.v1` is defined by Personal OS. It may use Relay patterns but
must carry:

- transaction/command/approval IDs;
- authenticated Executor proof;
- target before/after refs;
- outcome and idempotency;
- timestamps;
- sanitized raw refs.

## 4. F5 mapping

OD-09 may be revisited before F5 interface freeze. Until then, no runtime
dependency exists.
