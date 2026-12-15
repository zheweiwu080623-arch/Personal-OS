# 学习 · Learning Workspace

`kind: view` — the Slice 2 learning workspace. University OS remains the only
writer for courses, units, sessions, evidence, activities, handbooks and
preparation artifacts. Cairn may write TaskEnvelope intents and human decisions
to loop-owned inbox files; it never writes `codex-planner.db` from this module.

## Task-oriented shell

- Left: Learning navigation plus the current Learning Task / pending proposal list.
- Centre: a real learning-goal input, inline Impact Proposal Cards, the selected
  task's prerequisites, acceptance criteria, segmented blocks and Critic summary,
  followed by the existing portfolio surfaces (courses, domains, materials,
  handbooks, assessment, projects and dialogue).
- Right: completion checks, linked preparation artifact and ExecutionReceipt
  status. A receipt becomes `Accepted` only after the user clicks accept.

The page reads `/api/workspace/learning-loop` (mtime-cached JSON, no Python cold
start), submits manual goals to `/api/workspace/learning-loop/goals`, and sends
approve/edit/reject decisions through the shared proposal inbox. Manual goals
are always available; Canvas/material event triggers default off.

## Real state vs static templates

Course cards, progress, pending materials, sessions, evidence, assessments and
Learning Tasks are real University OS/loop projections (`Real & Verified` or an
explicit Pending/Failed/Stale state).

The old methodology maps (knowledge tree, diagnosis template, route, resource
map, weekly template and learning loop) are kept only under the Guide surface
inside a `Read-only 模板 · 不代表当前学习状态 · 无写操作` section. They are not
counted as progress and do not claim current course state.

## Closed loop

Manual goal or opted-in event → `LearningTaskHandler` impact analysis → unified
ChangeSet (structured learning task + segmented study blocks) → deterministic
validator and HITL → applied ledger change → UOS projections → preparation
artifact + ExecutionReceipt → user accept or rollback/Stale.

`TEST_ONLY` and static guidance are never presented as real learning evidence.
