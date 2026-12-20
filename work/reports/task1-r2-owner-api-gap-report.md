# Task 1 R2 — Owner API Gap Report

日期：2026-12-20

## 1. Implemented without Owner expansion

- Research/Learning Project create；
- Research Project edit: title、research area、motivation、stage、maturity、next action；
- Learning Project edit: title、objective、motivation、status；
- Owner readback + refresh；
- Task Workspace read model；
- four status axes；
- existing dependency read semantics；
- queued lifecycle command；
- durable command receipt listing；
- queued receipt acceptance；
- Evidence / Artifact / Run context display；
- Action Inbox explicit separation。

## 2. BLOCKED_BY_OWNER_APPROVAL

| Capability | Missing authoritative contract | Current behavior |
| --- | --- | --- |
| TaskIntent → Formal Task | approved create/apply endpoint returning formal TaskRef + readback | Intent stays queued; UI displays blocked |
| Edit formal Task | writable title/objective/description/outcome endpoint with revision | read-only fields + explicit gap |
| Assignee / human handoff | Human Assignee field + Owner validation | Not exposed / UNKNOWN |
| Priority / due date edit | revision-checked mutation contract | displayed read-only |
| Reorder | stable order mutation contract | read-only grouping only |
| Add/remove dependency | formal TaskRef mutation + cycle/authority validation | dependency read-only; unresolved stays unknown |
| Pause / Resume | Owner state-machine mapping separate from block/unblock | only supported command queue exposed; no optimistic state |
| Archive / Reopen | formal lifecycle API and audit event | unavailable |
| Project archive/delete | authoritative command | unavailable |
| Agent assignment / live AgentRun | Agent Core HTTP/UI adapter and approved provider boundary | `NOT_CONNECTED` |
| Generic Evidence write | formal Evidence owner command and completion policy | display refs only |

## 3. Why UI cannot fill the gap

Creating a local Task object, changing browser state or writing a new Cairn Task table would
violate one-owner and would make refresh/readback untruthful. Current command queue also does
not prove a consumer applied the command; only a newer Owner snapshot can do that.

## 4. Required approval package

Before implementing blocked mutations, approve a versioned contract covering:

- formal Task create from an applied Intent；
- per-Task revision and expected-revision conflict；
- allowed fields and assignee enum；
- dependency edges with cycle/existence validation；
- lifecycle transitions and idempotency；
- consumer receipt / applied readback；
- Evidence and Acceptance ownership；
- backward compatibility and migration from current projection。

No schema or migration was changed in R2.
