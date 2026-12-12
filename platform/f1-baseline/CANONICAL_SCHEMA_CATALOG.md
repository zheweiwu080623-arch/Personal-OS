# Canonical Schema Catalog

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Schemas

| Schema | Core fields | Owner | Version rule |
|---|---|---|---|
| `source_item.v2` | source identities, times, content hash, revision, provenance, freshness, tombstone | Cairn | breaking field/semantic change => v3 |
| `source_revision.v1` | item ID, revision, hash, observed/captured time, supersession | Cairn | additive optional field => v1.x doc update |
| `source_reference.v1` | owner, item ID, revision, hash, freshness | Cairn | immutable reference semantics |
| `typed_ref.v1` | owner, object type/ID, revision, hash | any owner | immutable ref contract |
| `assessment.v1` | source refs, method, outputs, confidence, rationale, validity, supersession | Cairn | method changes are data; shape changes => v2 |
| `context_snapshot.v1` | transaction, source versions, selected refs, freshness, privacy scope, unknowns | UOS | immutable revision |
| `goal.v1` | goal identity, title, why, horizon, status | UOS | semantic shape version |
| `planning_task.v1` | UOS TaskRef, project/goal refs, due, priority, status, source | UOS | semantic shape version |
| `curated_opportunity.v1` | UOS owner, source/assessment refs, score, rationale, user status | UOS | semantic shape version |
| `action_proposal.v1` | transaction, context ref, exactly one action, target/params/hash, verification plan | UOS | revision is immutable |
| `session_summary.v1` | UOS context, runtime ref, tools/actions/evidence refs, unresolved | UOS | append-only summary version |
| `approval.v1` | exact action envelope, user channel, nonce/expiry, status | UOS | breaking state shape => v2 |
| `authorization_proof.v1` | exact approval/command/target/parameter binding, nonce, expiry, revocation, scope | UOS | proof envelope version |
| `execution_command.v1` | approval/command IDs, proof, target version, payload hash, deadline | UOS | immutable command version |
| `execution_receipt.v1` | command/tx refs, executor identity, proof ref, outcome, raw refs | Executor | additive result fields only where compatible |
| `executor_authenticity.v1` | executor/issuer, Receipt/command hash, nonce, expiry, revocation, proof material | Executor | proof contract version |
| `transaction_event.v1` | tx, actor, transition, refs, reason, timestamp | UOS | event version |
| `event_envelope.v1` | event identity/type/producer, correlation, idempotency, payload, provenance | event producer | envelope version |
| `evidence.v1` | subject, provenance, confidence, source raw ref, journal ref | UOS | append-only version |
| `verification_result.v1` | independent query, expected/observed, verdict, evidence | UOS | fixed verdict vocabulary |
| `feedback.v1` | explicit user source, target tx, scope, preference delta | UOS | semantic shape version |
| `error.v1` | code, class, retryable, owner, detail, correlation | contract producer | common version |
| `pigeon.outbox.v1` | versioned synthetic source and separate execution/delivery state | Pigeon | adapter version |
| `archive_action_request.v1` | exact archive/restore action, target/version, proof, idempotency | Cairn Executor | action contract version |

## 2. Common rules

- Required IDs use opaque strings; timestamps are RFC3339 UTC.
- Hashes use lowercase SHA-256 hex.
- Unknown fields are rejected unless the schema explicitly permits extension.
- All cross-owner refs include owner, stable ID and revision/hash where relevant.
- Null means “known absence”; unknown state requires an `UNKNOWN`/`unknowns`
  representation rather than an invented value.
- Every schema includes `schema` and `schema_version`.
- Compatibility policy is additive optional fields in a major version; otherwise
  create a new major schema.

## 3. Schema files

See `schemas/` and `SCHEMA_REFERENCE_MAP.json`.
