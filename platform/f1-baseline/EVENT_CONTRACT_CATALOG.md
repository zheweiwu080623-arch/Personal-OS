# Event Contract Catalog

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Events

| Event | Producer | Consumers | Payload |
|---|---|---|---|
| `source.item.ingested` | Cairn | Cairn/UOS | SourceItem + SourceRevision |
| `assessment.published` | Cairn | UOS | Assessment + source refs |
| `context.snapshot.created` | UOS | Proposal/audit | ContextSnapshot |
| `proposal.created` | UOS | Approval UI/Agent | ActionProposal |
| `approval.decided` | UOS trusted channel | Transaction coordinator | Approval status |
| `command.issued` | UOS outbox | Executor/Agent | ExecutionCommand |
| `receipt.received` | UOS inbox | transaction/audit | authenticated Receipt |
| `transaction.event.appended` | UOS | projections | TransactionEvent |
| `evidence.recorded` | UOS | verifier/UI | Evidence ref |
| `verification.completed` | UOS verifier | transaction | VerificationResult |
| `feedback.recorded` | UOS | planning | Feedback |
| `archive.changed` | Cairn archive Executor | Cairn surfaces/UOS | archive/restore event |
| `pigeon.outbox.recorded` | Pigeon | Cairn source adapter | versioned outbox envelope |
| `retention.cleanup.completed` | owner | audit | cleanup evidence |

## 2. Envelope

Every event includes:

```text
event_id
event_type
schema
schema_version
producer
occurred_at
transaction_id
correlation_id
idempotency_key
payload
provenance
```

`event_envelope.v1` is normative; domain objects are carried under `payload`.
Contract version rejection applies to the envelope and nested domain payload.

## 3. Delivery

- At-least-once delivery.
- Consumer dedupe by `event_id` and idempotency key.
- Acknowledgement only after durable inbox append.
- Unknown schema version is quarantined as `UNKNOWN`.

## 4. Machine-readable contract

See `events/personal_os_events.asyncapi.yaml` and
`events/state_transitions.v1.json`.

## 5. External delivery distinction

`pigeon.outbox.recorded` is not UOS completion. `execution_status` and
`delivery_status` remain separate.
