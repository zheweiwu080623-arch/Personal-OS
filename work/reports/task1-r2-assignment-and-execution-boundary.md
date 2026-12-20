# Task 1 R2 — Assignment and Execution Boundary

日期：2026-12-20

## 1. Current authoritative fields

The formal Task read model can expose:

- TaskRef and ProjectRef；
- task kind/status、priority、due date、estimated minutes；
- execution、verification、acceptance axes；
- workflow runs and execution receipts；
- Evidence and artifact refs。

It does **not** expose a Human Assignee field or Agent assignment command。

## 2. UI boundary

- Human Assignee is shown missing/Unknown rather than defaulting to a user or agent；
- Agent assignment is `NOT_CONNECTED`；
- no fake AgentRun, Provider or Worker is created；
- user can continue to queue the supported Task lifecycle commands and use existing Relay
  approval/rollback surfaces。

## 3. Task2 Native Agent Core

R1/R2 never modified Agent Core, Provider code, its SQLite store or credentials. No approved
HTTP/UI adapter exists, so Cairn does not read Task2 internal data. A future adapter must expose
TaskRef/AgentRunRef readback and permission/recovery receipts before the UI displays live runs。

## 4. Acceptance ownership

- execution receipt belongs to the execution source；
- verification is separate；
- Task acceptance can remain pending after execution succeeds；
- UOS Evidence remains Evidence owner；
- user acceptance does not fabricate Evidence or Task completion。

## 5. Future contract

A future assignment package should define Human Assignee、Agent assignment、AgentRunRef、
provider/worker identity、permission、pause/cancel/takeover and idempotency. None was invented in
R2.
