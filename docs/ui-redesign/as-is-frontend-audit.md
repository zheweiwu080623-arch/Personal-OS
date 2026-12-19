# As-Is Frontend Audit — UI Redesign v1.3

Date: 2026-12-19  
Branch/HEAD: `frontend/task-first @ 2c7a22152057a9e650c73af56da20c810dfc5fb1`

## 1. Runtime and repository inventory

- The canonical application is `apps/cairn` (plain browser ES modules, Node server, no frontend bundler or typecheck script).
- `/` and `/index.html` currently redirect to `/workbench.html#/projects` unless `?classic=1`, `?tab=calendar`, or `?tab=today`.
- `workbench.html` hosts the B0+B1 Project Catalog, Home metric cards, Activity/Inbox core, and shared Task Workbench. It is visually separate from the main classic Cairn screen.
- Classic `index.html + app.js` remains the daily UI on `?classic=1`: it owns Calendar, Research Hub, Learning Hub, Video, Code, Docs, Collab/Workflow, wallpaper and themes.
- The worktree also contains unfinished concurrent Learning Winter UI and UOS winter-preparation changes. They are preserved and not treated as part of this redesign.

## 2. Existing themes and backgrounds

- `public/styles.css` defines `p5` (Black/Red: `--bg #0b0a0d`, accent `#e60012`) and `p3r` (Klein blue + white/mirror: `--bg #060a1c`, accent `#2e6bff`).
- `public/app.js` persists `planner-theme`, calls `/api/prefs`, swaps body `data-theme`, and applies wallpaper layers from `/api/wallpapers`.
- Wallpaper layers and background motion are classic-shell features. The new shell must keep both theme dimensions and reuse wallpaper/preview data where available, with an offline gradient fallback.

## 3. Existing domain surfaces

| Surface | Current entry | Data truth | Gap for v1.3 |
|---|---|---|---|
| Project Catalog | `/workbench.html#/projects` | Phase 1 hierarchy API + task repository; sample project cards in design fixtures | Not integrated into familiar top navigation; lacks Project Goal/Now/rail; styling separate from classic shell |
| Project Workspace | Catalog right detail | project/task read model | Not a persistent workspace; no Goal/Decisions/Memory/Conversation |
| Task Workspace | `workspace-hub` and legacy `task-detail-view.js` | UOS/Relay projections and commands | Two competing Task shells; Project context not consistently visible |
| Research | classic `research-hub` | UOS research bridge when configured | Rich but isolated from new shell; no unified Workflow / canvas alignment |
| Learning | classic `learning-hub`, current Learning Winter patch | UOS learning bridge, real portfolio/session/evidence when connected | No v1.3 Track→Course→Module→Unit→Lesson→Step model; no active interactive document canvas; Learning Winter is a separate task-first view |
| Workflow | classic `collab-hub` | UOS/Relay trace projections | Existing graph is closer to one-run trace; does not expose a multi-branch authoring canvas |
| Documents / Code / Video | classic hubs | No unified native editor owner | Must remain proposed/Not Connected or companion sidebar; no fake edits |
| Calendar | classic `renderCalendar` | existing owner/renderer | Required exception: do not redesign or replace |

## 4. Current Learning data and limitations

- The backend has real University OS Learning Project/Unit/Session/Evidence/Assessment/Handbook routes and Course Requirements-like tasks in the workspace task API.
- It does **not** currently provide a unified Lesson document, ordered typed cell stream, interactive step state, attempt ledger for arbitrary checkpoints, or course-builder generation API usable by this UI.
- Therefore v1.3 implements a typed frontend adapter:
  - real workspace project/task summaries are read opportunistically;
  - the complete learning demo path uses deterministic, clearly labelled **frontend sample fixtures**;
  - learner state (reading position, checkbox completion, attempts, quiz answers, cell inputs, created tracks) persists only in `localStorage` under a versioned key.
- No user-entered material is sent to any cloud provider. PDF import uses browser-local object URLs only.

## 5. Current visual shell problems

1. Two shells compete: classic `index.html` and `workbench.html`; users see a Task Centre rather than one continuous OS.
2. The new Catalog uses warm green styling and top nav `Projects/Home/Inbox/All Tasks`, whereas the accepted target uses a mature desktop global bar with domain entries and search/profile.
3. Learning is task-centric, not document/canvas-centric; it lacks an interactive textbook surface and direct manipulation cells.
4. Theme switching and wallpapers exist only in the classic shell and do not apply to workbench.
5. No unified route for Learning Overview, My Courses, Course Requirements, Tracks, Course Detail, Canvas, Builder, Materials, Practice, Progress, or Course Tutor.
6. No documented typed state for cell interaction, checkpoints, attempts, and resume.

## 6. As-Is evidence

- Fresh legacy Workbench E2E from prior audit: 33/33; this confirms existing B0/B1/context behavior, not completeness of the target product.
- Current PDF/reference screenshots: `work/reports/task1-b0-b1-screenshots`, `work/design/task1-photoshop/audit/current-task-flow`, `work/design/task1-photoshop/audit/legacy-task-detail`.
- Current PDF audit images: 37 page renders under `work/design/task1-photoshop/audit/docx-final-render/`.
- Existing unit/browser harnesses: `tests/project-task-workbench-browser.mjs`, `tests/task-first-landing-browser.mjs`, `tests/workbench-platform.test.mjs`, plus Cairn portable runner.

## 7. Integration decision

Add a canonical v1.3 browser shell at `public/redesign.html` with a small, framework-free ES-module architecture. Keep:

- `/workbench.html` for B0/B1 regression and compatibility;
- `/index.html?classic=1` for classic Calendar/Daily/Research/Learning and wallpapers;
- `/` default redirect to `/redesign.html#/projects`.

This gives one user-facing default shell while preserving all dirty work and legacy tests. No backend schema, owner contract, or database is changed.

