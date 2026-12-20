# Task 1 R2 — Task Lifecycle Report

日期：2026-12-20

## 1. Supported lifecycle commands

Existing command service accepts the seven bounded commands above. Each:

- requires an existing formal Task；
- requires expected revision equal to current Task ledger revision；
- requires a stable idempotency key；
- writes one immutable command receipt file；
- returns HTTP 202 `queued`；
- does not mutate browser Task status。

## 2. UI behavior

- command buttons are chosen from current Task status；
- terminal `done/cancelled` tasks expose no command buttons；
- unavailable ledger revision disables commands；
- 409 revision conflict is shown as warning；
- success toast says queued；
- R2 command inbox read reloads durable queued receipts；
- receipt ID and idempotency key remain traceable。

## 3. Command state vocabulary

The UI only displays states supported by current Owner/read model:

- `queued` from command inbox；
- execution receipt states from existing receipts；
- verification/acceptance states from existing axes；
- unknown/unavailable where no state exists。

It does **not** infer `accepted/running/succeeded/applied` from HTTP 200/202 or file presence.

## 4. Revision / idempotency / retry

`submitTaskCommand` guards stale revision and deterministic command ID. The UI preserves these
limits. Retrying an identical idempotency key reuses the same receipt path; the test suite
continues to verify Workbench/Relay idempotency and revision conflict behavior.

## 5. Missing state machine

Pause/Resume distinct commands, apply/readback consumer state, archive/reopen and direct
edit/dependency mutations are not defined by the current service. They are not synthesized.

## 6. Evidence

- Workbench R2 browser 33/33；
- existing Relay approval/apply/rollback paths pass；
- R2 command reader unit test；
- R2 Task browser displays durable queued command receipt after queueing。
