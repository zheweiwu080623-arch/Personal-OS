# Task 1 R2 — Project Workspace Report

日期：2026-12-20  
状态：IMPLEMENTED for Owner-supported fields

## 1. Implemented

`v13/r2-workspace.js` loads:

- `/api/workspace/projects/:kind/:id`
- `/api/research/projects/:id` or `/api/learning/projects/:id`

Project Workspace now shows:

- Project RootRef/name/type/domain/status；
- Owner objective / motivation；
- desired outcome / next action when supplied；
- Research stage/maturity or Learning status；
- task counts：total/open/active/blocked/done；
- explicitly linked Task list；
- project-level unlinked Runs；
- Constraints/open questions、Decisions、Resources collections when the Owner returns them；
- explicit `Not exposed by the current Owner API` when absent。

## 2. Real Owner edit

Research form supports:

- title；
- research_area；
- motivation；
- stage；
- maturity；
- next_action。

Learning form supports:

- title；
- objective；
- motivation；
- status。

Flow:

`form → PATCH owner API → success toast → hierarchy refresh → raw Owner readback → form refresh`

Real Chrome R2 test created a modern Research Project, changed research area to
`Human-AI Collaboration`, stage to `PILOT`, maturity to `LITERATURE_SUPPORTED`, next action to
`Run an Owner-backed R2 pilot`, then read those values back from University OS.

## 3. Project activity / decisions

The UI renders real Owner fields when present. The Workbench fixture in one browser test uses
a minimal older Research state whose `project_detail` endpoint is unavailable; that test
correctly displays one owner-detail warning and `Not reported`, not fabricated values.
A separate modern-owner R2 browser path verifies full edit/readback.

The legacy `ui-redesign-v13` project edit remains compatible: when Owner detail has not hydrated,
the form sends only fields the existing legacy form always owned.

## 4. Task-first layout

Project retains a Task list and explicit ProjectRef links. New work begins as TaskIntent,
which remains queued until formal Owner application. No Task is inferred from title.

## 5. Evidence

- `task1-r2-evidence/browser-results.json`：R2 unified browser 39/39；
- screenshot `11-r2-project-workspace-p3r-1440.png`；
- `v13-regression-results.json`：47/47。

## 6. Remaining gaps

Project archive/delete, generic Project schema unification and Decision/Resource write APIs
are not exposed and remain without UI mutation.
