# Task 1 R2 — TaskIntent to Formal Task Report

日期：2026-12-20  
状态：BLOCKED_BY_OWNER_APPROVAL

## 1. Existing supported behavior

POST `/api/workspace/task-intents` validates:

- schema `personal-os.task-intent.v1`；
- Task type `schedule|research|learning`；
- source；
- objective；
- typed context refs；
- constraints；
- payload；
- stable idempotency key。

It writes an append-only intake record and returns `status=queued`. Duplicate key returns the
same deterministic intent ID without duplicate intake.

## 2. What R2 preserved

- UI still queues TaskIntent；
- queued intent does not appear as a formal Task；
- ProjectRef is used only when typed context includes an explicit Project ref；
- no title or LLM inference assigns Project ownership；
- Activity/Inbox keeps intents separate from proposals/decisions；
- formal create gap is visibly marked beside the form。

## 3. Why formalization is blocked

Source audit found no approved API that:

1. accepts a TaskIntent for application；
2. returns a formal Task ID/TaskRef and revision；
3. identifies the applying Owner；
4. provides idempotent apply readback；
5. proves whether an external consumer accepted or rejected it。

Writing a second Task object in Cairn or browser state would violate the one-owner rule.

## 4. Approval package reference

The minimal proposed create/apply command and compatibility requirements are in
`task1-r2-schema-change-decision-pack.md`.

## 5. Test evidence

- real UI TaskIntent queue remains queued；
- Workbench R2 browser 33/33；
- no optimistic formal Task appears；
- formal creation gap panel visible。
