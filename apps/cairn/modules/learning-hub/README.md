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

## Winter Preparation task-first adapter (2026-12-19)

The Learning task-first entry now mounts `learning-winter.js` for the
`learning-hub` domain. This is an additive University OS Learning projection,
not a second task database or an LMS dashboard.

- Default view: selectable task queue → task detail → secondary learning
  process panel. Resources, concepts and the six-week framework are secondary
  navigation.
- Every task remains a University OS Learning Unit; the parent project is
  `Winter Preparation — Mathematics & Computer Science Foundations`.
- `learning_resources` and `knowledge_concepts` are additive collections in the
  existing `learning_workspace.json`. The single verified MATH1860J PDF is
  referenced by slide ranges; four official GC descriptions are syllabus-scope
  sources; missing official lecture materials remain PENDING without invented
  URLs or PDFs.
- Concept mastery is separate L0–L3 with supporting Evidence. Saving Evidence
  never auto-completes a task; completing a task never auto-upgrades an
  unselected concept. `NEEDS_REWORK` never raises mastery.
- Fixed bridge endpoints: `GET /api/learning/winter`,
  `POST /api/learning/winter/bootstrap`, task workflow/reorder endpoints and
  `POST /api/learning/winter/evidence`.
- Scope is strictly winter preparation. No spring timetable, Calendar write or
  model call is made by this surface.
