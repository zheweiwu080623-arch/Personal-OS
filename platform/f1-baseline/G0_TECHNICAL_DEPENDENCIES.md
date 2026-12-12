# G0 Technical Dependencies

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Deferred technologies

| Area | F1 freezes | G0 must select |
|---|---|---|
| Approval proof | exact-action proof required | signature/token mechanism, keys, revocation |
| Executor authenticity | independent proof required | process identity/signature/service identity |
| Cairn local auth | per-service capability + ACL channel | concrete ACL/socket/token implementation |
| Same-user isolation | threat must be addressed | AppContainer/process/token constraints |
| Storage | owner-scoped stores and append-only journals | files/DB schemas/indexes |
| Outbox/inbox | durable handoff semantics | concrete storage/transport |
| Verification | independent owner read | adapter protocol/versioning |
| Dashboard | selective extraction only | extraction/merge implementation |

## 2. Security G0 questions

- Can same-user Agent read signing material?
- Does approval require online UOS validation?
- How long is revocation epoch/TTL?
- How is key rotation performed?
- How are Executor proofs registered/revoked?
- What is the failure outcome for stale proof?

## 3. Gate rule

F1 contract design does not authorize G0. G0 still requires its own explicit
user authorization and review.
