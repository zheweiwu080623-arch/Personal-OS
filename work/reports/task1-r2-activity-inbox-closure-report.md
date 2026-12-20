# Task 1 R2 — Activity and Inbox Closure Report

日期：2026-12-20

## 1. Activity/Inbox separation retained

Needs You contains only explicit user action records from
`/api/workspace/action-inbox` or `requires_user_action=true`. Observed source warnings remain
separate.

## 2. Task workspace closure

Task read model combines:

- linked runs；
- execution receipts；
- Evidence refs；
- artifacts；
- schedule blocks；
- activity events；
- queued command receipts。

These remain separate panels and keep their source identity. They are not flattened into a
generic “status”.

## 3. Receipt acceptance

The R2 UI can queue acceptance for a non-stale, succeeded, verified receipt. The request is
visible in command inbox history as queued. Acceptance remains pending until Owner readback.

## 4. Inbox rules

- normal Task status changes do not automatically become Inbox items；
- Source Warning is not promoted to user action；
- Agent proposal is not fact；
- queued TaskIntent is not a formal Task；
- Receipt is not Evidence and Evidence is not FACT。

## 5. Evidence

- R2 browser verifies explicit action/warnings separation；
- Workbench browser verifies approval、apply、acceptance pending、rollback；
- R2 command inbox reader shows queued command and queued receipt acceptance separately。

## 6. Remaining gap

No live AgentRun/provider stream is connected to Cairn UI. When no authoritative run/receipt
is present, UI says so and does not manufacture activity.
