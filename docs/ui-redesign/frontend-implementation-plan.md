# Frontend Implementation Plan — PDF-aligned Shell + Learning Canvas v1.3

## 1. Goal

Deliver a runnable canonical frontend that follows the 37-page design PDF for shell/page geometry, preserves the two allowed visual themes and wallpaper mechanism, and makes Learning an end-to-end Interactive Learning Canvas demo with honest frontend fixtures.

## 2. File plan

| File | Purpose |
|---|---|
| `apps/cairn/public/redesign.html` | New canonical shell entry |
| `apps/cairn/public/v13.css` | Theme tokens (`p5` Black/Red, `p3r` Blue/White), responsive grids, shell, pages, Learning Canvas |
| `apps/cairn/public/v13/model.js` | Pure state/schema helpers: demo data seed, mastery/evidence separation, complex multiplication, vector field math, quiz scoring, controlled code interpreter, persistence |
| `apps/cairn/public/v13/shell.js` | Shared top bar, search/command palette, More menu, theme switch, notifications, wallpaper adapter |
| `apps/cairn/public/v13/pages.js` | Project Catalog/Workspace, Activity+Inbox, Research, Workflow Studio, proposed Docs/Code/Video companions, Learning list/requirements/tracks/materials/progress/builder/tutor |
| `apps/cairn/public/v13/learning-canvas.js` | PDF/Markdown handout flow, step outline, derivation, complex-plane cell, vector-field cell, controlled code cell, checkpoint quiz, Tutor, auto-record/resume |
| `apps/cairn/public/v13/app.js` | Hash router, view mounting, theme/background startup, state/event wiring |
| `apps/cairn/public/index.html` | Default redirect changes to `redesign.html`; classic query compatibility retained |
| `apps/cairn/tests/ui-redesign-v13.test.mjs` | Pure model/math/code/state tests |
| `apps/cairn/tests/ui-redesign-v13-browser.mjs` | Real Chrome E2E: both themes, Learning full path, interactive cells, persistence, tablet layout, screenshots |
| `docs/ui-redesign/*` | Source audit, traceability, plan, Learning spec, state matrix, final report |

## 3. Routes / components

| Route | Component / PDF mapping |
|---|---|
| `#/projects` | Project Catalog (L1-01) |
| `#/activity`, `#/inbox` | Activity + Inbox (L1-02) |
| `#/home` | Control Room / daily overview |
| `#/projects/research_project:rproj_alpha`, `#/research` | Research Project Workspace (L2-01) |
| `#/projects/research_project:rproj_alpha/tasks/task_lit_alpha` | Literature Review Task (L3-01) |
| `#/projects/research_project:rproj_alpha/tasks/task_exp_alpha` | Experiment / Analysis Task (L3-02) |
| `#/learning` | Learning Overview |
| `#/learning/courses` | My Courses / Course workspace |
| `#/learning/courses/:id` | Course Detail / Learning Course Workspace (L2-02) |
| `#/learning/requirements` | Course Requirements (lightweight checkbox) |
| `#/learning/tracks` | Independent Learning Tracks |
| `#/learning/canvas?course=…&lesson=…&step=…` | Interactive Learning Canvas (L3-03 + Notebook cells) |
| `#/learning/builder` | Course Builder |
| `#/learning/materials` | Materials Library |
| `#/learning/practice` | Practice & Assessment |
| `#/learning/progress` | Progress / Mastery |
| `#/learning/tutor` | Current-context Tutor |
| `#/domains/unconnected` | Unconnected Domains (L2-03) |
| `#/workflow` | Multi-branch Workflow Studio |
| `#/documents`, `#/code`, `#/video` | Proposed professional workspace + Companion Sidebar |
| `#/tasks` | Auxiliary All Tasks |

## 4. Theme & shell work

1. Implement token sets for `p5` (black/red) and `p3r` (deep blue/white-cyan); all components use tokens, no theme-specific layout forks.
2. Read initial theme from `localStorage.planner-theme` (also honor `p5`/`p3r`); persist on switch; optionally post `/api/prefs` like classic UI.
3. Add wallpaper adapter: call `/api/wallpapers`, apply theme-mapped still preview to a background layer; fall back to local gradients when unavailable. Never block app boot on it.
4. Unified top bar: brand, Home, Project, Research, Learning, Workflow, Docs, More, search, notifications, profile/theme. Calendar opens classic renderer; Video/Code/Activity/Inbox live under More.
5. Keep `workbench.html` and classic pages untouched for regression/bridge.

## 5. Learning implementation

### Structure
- Track → Course → Module → Unit → Lesson → Step.
- Requirements are separate from lessons.
- Course Builder demo creates a Track draft, lists imported materials, shows an editable outline, and commits it into local state after confirmation.

### Canvas
- Left: course/lesson outline and step status.
- Center: continuous handout flow with explanation, source excerpt, derivation, interactive visualization/demo, quiz, summary and explicit source/AI labels.
- Right: contextual Tutor actions and progress; collapses into drawer on tablet.
- Step navigation records Viewed/self-report separately from objective Practice/Demonstrated evidence.
- Persist current lesson/step, cell parameters, quiz answers/attempts and scroll hint to localStorage.

### Required interactive cells
1. PDF Source Cell: local file chooser, page/zoom controls, browser find attempt, annotation note and source locator; no upload.
2. Math / Derivation Cell: expand next step, show all, hide.
3. Complex multiplication cell: modulus + angle sliders; draw original/result vectors and numeric result.
4. Vector field cell: divergence strength + curl strength sliders; draw real SVG arrows in two panels; Reset; optional collapsed implementation details.
5. Code Cell: visible, editable teaching code with Run/Reset; deterministic whitelist interpreter and clear “controlled demo” label.
6. Checkpoint: three-question understanding check with per-option feedback and weak-concept diagnosis.

## 6. Other modules minimum alignment

- Research: use PDF L2-01/L3-01/L3-02 content structure and sample-backed labels.
- Workflow: draw a multi-branch/parallel/merge graph with router, bounded loop, approval, fallback and scratch/namespace labels; no execution claim.
- Docs/Code/Video: show proposed professional surface plus Personal OS Companion Sidebar; all edit/render controls disabled with missing-owner reason.
- Calendar: preserve classic renderer via `/index.html?classic=1&tab=calendar`.

## 7. Implementation order

1. Pure model/data/math helpers + unit tests.
2. CSS token system and shared shell/router.
3. Project/Research/Activity/Learning overview pages.
4. Learning Canvas and all required interactive cells.
5. Builder/materials/requirements/progress/tutor.
6. Proposed Workflow/Companion pages and theme/background.
7. Browser E2E, screenshots, responsive checks, regression, report.

## 8. Risks / boundaries

- Learning fixtures are frontend demo data, not University OS persistence.
- PDF import browser support varies; the UI stores object URLs locally and marks it demo mode.
- Arbitrary untrusted code execution is not implemented; the Code Cell uses a controlled whitelist interpreter.
- No backend/API/schema/owner/runtime change; real AI generation, cloud sync, PDF parsing, and native editor control stay pending owner APIs.

