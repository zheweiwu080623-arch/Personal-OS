# Task-first primary landings — 2026-12-16

## Objective

Make the six domain entries visible from the default Cairn shell show work
before domain resources. `Research / Learning / Video / Code / Doc /
Workflows` remain first-level task domains; Home, Today, Calendar and
Notifications stay unchanged.

## Scope

- Add the shared task-first landing renderer and its scoped dark styling.
- Route only `research-hub`, `learning-hub`, `video-hub`, `code-hub`,
  `doc-hub` and `collab-hub` through it in the classic `switchTab` path.
- Render open tasks first as 92px full-width rows with status, context/source,
  due date, priority and state. Put domain resources after the task list.
- Combine Cairn operational tasks with readable formal Workflow Tasks, retain
  explicit source labels, support search, completed-task reveal and existing
  New Task/task editor actions.
- Keep Home, Today, Calendar and Notifications on their original renderers.

## Non-Goals

- No changes to task-detail work surfaces, embedded Premiere/VS Code/document
  editors, dynamic Agent stages or Workflow graph. Those follow after the
  primary landing confirmation.
- No deletion of existing Research/Learning/Video/Code/Doc/Workflow business
  data or authority.
- No guessed domain assignment for untagged legacy tasks.

## Acceptance criteria

- Clicking each of the six domain buttons shows tasks in the first viewport
  before any domain resource.
- Task rows remain large, grid-aligned, keyboard/click actionable and sorted
  with the most urgent work first.
- Completed tasks are hidden initially and appear only through the explicit
  toggle; search returns a truthful empty state.
- Home, Today, Calendar and Notifications contain no task-first replacement.
- Existing task creation and operational-task detail entry remain usable.

## Tests

- `task-first-landing.test.mjs`: domain mapping, task classification, date /
  status / priority normalization, source merge and completed-task retention.
- `task-first-landing-browser.mjs`: real Chrome against an isolated Cairn
  data directory, 15 assertions covering all six domain entries and four
  preserved pages, screenshots, search, completed toggle, New Task and task
  open actions.
- Cairn portable full suite: `154/154`.

## Evidence

The implementation is in `public/task-first-landing.{js,css}`, with the six-tab
switch in `public/app.js` and module/CSS loading in `public/index.html`.
Actual browser screenshots are generated under ignored test evidence.

## Known risks

- Legacy domain classification for unprefixed tasks uses explicit keywords;
  uncertain untagged tasks appear only in Home/Calendar until the owner adds
  a real domain.
- Formal Workflow Tasks are shown from the unified task list; whether a specific
  task has an active Run is resolved in the later task-detail/workflow work,
  not invented on this landing.

## Next phase

After primary-landing confirmation, implement the per-domain task work
surfaces and Agent-defined stage/Workflow graph.
