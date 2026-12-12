# Pigeon Outbox Adapter Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Role

Pigeon is an upstream communication source and transport executor only.
It never owns UOS Approval or Cairn Archive state.

## 2. P1 input

P1 accepts only synthetic `mail-bridge` events. No real mailbox, private message,
device or contact data is permitted.

## 3. Outbox envelope

Required fields:

- `schema: pigeon.outbox.v1`;
- `schema_version`;
- `outbox_event_id`;
- `producer`;
- `synthetic: true`;
- `source_instance`;
- `provider_message_id` (synthetic);
- `route_id`;
- `observed_at`;
- `captured_at`;
- `title_ref` and sanitized body ref;
- `content_hash`;
- `execution_status`;
- `delivery_status`;
- `attempt`;
- `idempotency_key`;
- `provenance`;
- `evidence_ref`.

## 4. Delivery vs execution

`execution_status`:

```text
PENDING | EXECUTING | DONE | FAILED | SKIPPED | UNKNOWN
```

`delivery_status`:

```text
NOT_ATTEMPTED | QUEUED | SUBMITTED | CONFIRMED_EXTERNAL |
FALLBACK_LOCAL | FAILED | UNKNOWN
```

Neither status completes a Personal OS transaction.

## 5. Delivery semantics

- At-least-once outbox delivery.
- Dedupe by outbox event ID/idempotency key.
- Ack after Cairn durable ingestion.
- Replay returns prior receipt or `NO_CHANGE`.
- Provider submission does not prove external delivery.

## 6. Adaptation

Pigeon outbox event -> Cairn adapter -> SourceItem/SourceRevision.

No Pigeon direct database write to Cairn.
