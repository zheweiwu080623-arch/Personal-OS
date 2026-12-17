# Task work surfaces — 2026-12-16

## Objective

Make clicking a task enter a task-specific working surface instead of the old
metadata edit modal. Keep the primary landing scope intact while adding the
second layer described in the approved wireframes.

## Scope

- Add `task-detail-view.js` and `task-detail.css`.
- Render a shared task header, domain working surface, working-notes editor
  and persistent Agent Workflow panel.
- Operational tasks save work notes and advance status through the existing
  Cairn task API. Back returns to the same domain landing.
- Add honest external-workspace shells for Video, Code and Doc. They show the
  real task context but label missing Premiere/VS Code/Word bridges rather
  than inventing application state.
- Render formal Workflow Tasks from the workspace aggregate. The Workflow
  panel draws nodes and connecting lines from the exact TaskRef-linked Run.
- Derive the displayed overall/detail stage from recorded active, failed or
  final Workflow nodes. No fixed loop phases are hard-coded.

## Non-Goals

- No actual Premiere Pro, VS Code or Word automation bridge in this slice.
- No fabricated Workflow for operational tasks without a linked Run.
- No change to Home, Today, Calendar or Notifications.

## Acceptance criteria

- Clicking an operational task never opens the metadata editor by default.
- Video/Code/Doc/Research/Learning/Workflows each render a distinct central
  surface.
- Work notes persist through the real task API and survive reopening.
- Start/complete actions update real task status from inside the work surface.
- A formal task with a linked Run renders graph nodes, executor labels,
  states, attempts and clickable node details.
- A task without a linked Run renders an explicit empty Workflow boundary.

## Tests

- `task-detail.test.mjs`: stage derivation, active/failed/final decisions,
  executor/attempt normalization and legacy node compatibility.
- `task-first-landing-browser.mjs`: 20 real-Chrome assertions including
  operational work-surface entry, notes persistence, status transition,
  back-navigation and a linked formal Run graph.
- Cairn portable full suite: `155/155`.

## Evidence

Implementation is in `public/task-detail-view.js` and `public/task-detail.css`;
`public/task-first-landing.js` now calls the detail mount, and `public/app.js`
provides back/update callbacks. Browser screenshots are generated under
ignored test evidence.

## Known risks

- Real external-app control still requires domain bridges; the present shells
  deliberately do not claim those connections.
- Only recorded Run steps are drawn. Decision/delegation branch edges beyond
  the trace contract require a future explicit graph schema from Agent Relay.

## Next phase

Integrate real external-app bridges and richer Agent-declared dependency/branch
edges per workflow protocol when those owner contracts are available.
