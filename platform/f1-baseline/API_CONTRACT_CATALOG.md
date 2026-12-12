# API Contract Catalog

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Logical APIs

| API | Owner | Caller | Side effect | Idempotency |
|---|---|---|---|---|
| `GET /v1/source-items/{id}` | Cairn | UOS/Agent read scope | none | naturally safe |
| `GET /v1/source-revisions/{itemId}/{revision}` | Cairn | UOS | none | naturally safe |
| `GET /v1/assessments/{id}` | Cairn | UOS | none | naturally safe |
| `POST /v1/context-snapshots` | UOS | Proposal engine | creates immutable snapshot | deterministic ID from transaction+source versions |
| `POST /v1/action-proposals` | UOS | planning service | creates Proposal revision | `proposal_create_key` |
| `POST /v1/approval-requests` | UOS trusted channel | Proposal UI | creates pending approval | `approval_request_key` |
| `POST /v1/approvals/{id}/decide` | UOS trusted channel | user UI/RPC | decides approval | one-time decision nonce |
| `POST /v1/approvals/{id}/consume` | UOS authority | command coordinator | consumes Approval and creates dispatch intent | one-time CAS |
| `POST /v1/execution-commands/{id}/dispatch` | UOS | Agent/Executor | outbox transition | command key |
| `POST /v1/execution-receipts` | Executor | UOS inbox | stores authenticated Receipt | `receipt_idempotency_key` |
| `POST /v1/archive/actions` | Cairn archive Executor | UOS/Agent transport | archive or restore state via exact action enum | command key |
| `GET /v1/archive/{id}?include=archived` | Cairn | verifier/UI | none | naturally safe |
| `POST /v1/verifications` | UOS verifier | transaction coordinator | independent read/result | `verification_request_key` |
| `POST /v1/feedback` | UOS | trusted user channel | records explicit feedback | `feedback_key` |
| `GET /v1/transactions/{id}` | UOS | UI/audit | none | naturally safe |

## 2. Error envelope

All APIs return `error.v1` with:

- stable error code;
- owner;
- retryability;
- unknown/ambiguous classification;
- sanitized message;
- correlation/transaction IDs;
- optional retry-after.

Every state-changing POST requires the common `Idempotency-Key` header. Retry of
the same logical operation returns the original result or a deterministic
conflict; it never creates a second command/Receipt/Evidence record.

## 3. Security

- Read calls require scoped service capabilities.
- High-impact writes require Approval proof.
- Executor verifies proof before mutation.
- Loopback is not user proof.
- Unknown fields and cross-target payloads are rejected.

## 4. Machine-readable contract

The proposed envelope is in `openapi/personal-os-f1.openapi.yaml`. It contains
all logical operations listed above. It is a logical contract, not a running
service.
