# Workspace Phase 1 — Domain Hierarchy & Data Contract

This document records the read-only contract introduced by Task 1 Phase 1.
It does not grant the browser write access to University OS, Relay or Pigeon
state.

## Typed references

The server (`lib/workspace/refs.mjs`) and browser mirror
(`public/platform/refs.js`) expose the same constants and behavior.

- A typed reference is `{ kind, id, label? }`.
- `parseEntityRef(value, { kind, domain, label })` accepts a typed object or
  canonical `kind:id` string. A bare legacy ID is accepted only with an
  explicit kind or project-domain hint; it is never inferred from a title or
  prefix.
- `formatEntityRef(ref)` returns canonical `kind:id`.
- `isSameEntityRef(a, b)` compares kind and id, not labels.
- Core kinds: `course`, `learning_unit`, `learning_topic`,
  `learning_objective`, `assignment`, `research_project`, `research_stage`,
  `code_repository`, `code_milestone`, `code_feature`, `video_project`,
  `video_stage`, `document_collection`, `document_item`,
  `workflow_definition`, `workflow_run`, `task`, `artifact`,
  `calendar_event`.
- Existing `learning_project` and `engineering_project` remain accepted for
  compatibility.
- `calendar_event` is read-only.

`entityRef(kind, id, label)` remains the generic compatibility constructor used
by task-intent validation; `parseEntityRef` restricts canonical parsing to the
declared entity kinds.

## Relations and hierarchy nodes

A relation edge is:

```json
{
  "from_ref": { "kind": "task", "id": "task_..." },
  "to_ref": { "kind": "task", "id": "task_..." },
  "relation_type": "depends_on",
  "source": "schedule-loop.tasks",
  "confidence": "explicit_mapping"
}
```

Relation types: `belongs_to`, `derived_from`, `blocks`, `depends_on`,
`references`. Confidence values: `authoritative`, `explicit_mapping`,
`unresolved`.

A hierarchy node always exposes:

```json
{
  "node_ref": { "kind": "task", "id": "task_..." },
  "domain": "research",
  "node_kind": "task",
  "parent_ref": null,
  "context_refs": [],
  "children": [],
  "source": "schedule-loop.tasks",
  "revision": null,
  "updated_at": null,
  "freshness": "available",
  "needs_context": true
}
```

## Domain rules

- **Research**: roots come only from authoritative Research Projects.
  `project.stage` is preserved as `current_stage`; no `research_stage` entity is
  synthesized. Tasks and Artifacts without an explicit stage binding stay in
  `unassigned_stage`.
- **Learning**: roots use authoritative Course Offerings, with legacy
  Learning Projects as roots only when no Course Offering already owns that
  Project. Units are nested by exact `project_id -> course.project_ref`.
  Tasks attach only through an explicit `learning_unit` `parent_ref`.
  `mastery_progress` is `null` and is never replaced with task completion.
  Topic, Objective, Assignment, Review and Exercise objects are not fabricated.
- **Code / Video / Documents**: no authoritative owner adapter exists in this
  phase, so status/freshness are `unavailable` and roots stay empty. Real Task
  records that declare one of these domains may appear only in `unassigned`
  with `needs_context: true`.
- **Workflows**: definitions and runs are separate fields. No definition is
  inferred from a Run type. Runs stay linked only through an exact `task_ref`;
  otherwise `link_state` is `unlinked`.

`GET /api/workspace/hierarchies` exposes the read-only hierarchy view;
`GET /api/workspace/hierarchies?domain=research` selects one domain.

## Task dependencies and sorting

- Task `dependencies` are normalized separately from Learning
  `prerequisites`.
- A legacy dependency string resolves only when it exactly matches a known
  Task ID in the loaded snapshot. Typed `{ kind: "task", id }` references also
  require an exact loaded target.
- A resolved dependency is satisfied only when the target Task is `done`.
  Missing, invalid, non-Task, unknown-status, planned, active, blocked,
  cancelled or otherwise unfinished targets keep `is_blocked_by_dependencies`
  true.
- Unresolved dependencies remain in `dependency_details` and
  `unresolved_dependencies`, with unresolved relation edges and warnings.
- Learning `prerequisites` never contribute to
  `is_blocked_by_dependencies`.
- Task, verification and acceptance status axes remain independent.
- `requires_user_action` is `true`, `false`, or `null` (unknown). A missing
  value is never coerced to false. Only explicit `true` enters Action Inbox.

`sortTasksInGroup(tasks)` is a pure in-group function. Its buckets are:

1. explicit `requires_user_action === true`
2. `in_progress`
3. `ready` without unmet dependencies
4. `waiting_review`
5. `blocked` or dependency-blocked
6. `planned` / other non-terminal
7. `done` / `cancelled`

Within a bucket: priority descending, due time ascending, then original order.

## Action Inbox

`GET /api/workspace/action-inbox` returns only explicit user actions:

- Tasks with `requires_user_action === true`;
- pending change proposals with status `AwaitingApproval`.

Each item carries an exact `source_ref`, optional `task_ref` / `project_ref`,
status/freshness and source revision metadata. Missing `requires_user_action`
and ordinary Task statuses such as `waiting_review` are never inferred into
the inbox.

## Sources and freshness

`loadWorkspaceSnapshot` preserves, per source:

- `status`, `freshness`, `updated_at`, `revision`, `reason`, `warnings`;
- legacy `revisions` fields plus `source_revisions.sources` with independent
  Research and Learning revisions.

Freshness values are `available`, `stale`, `unavailable`, `partial`,
`unknown`. Missing or invalid sources are never converted into an empty
success. File reads stay read-only and no UOS business-derived algorithm is
duplicated in Cairn.
