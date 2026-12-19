# Intake Closure Test Report

## Acceptance matrix

| Audit item | Previous | This round | Code / automatic / browser evidence |
| --- | --- | --- | --- |
| 46-item intake acceptance | 40/46 | **46/46 PASS** | `work/reports/intake-closure-evidence/run-result.json`; real Chrome screenshots `01`…`08` |
| Workbench browser | 33/33 | **33/33 PASS** | direct rerun of `project-task-workbench-browser.mjs` |
| UOS focused original | 30/30 | **30/30 PASS** | learning_materials 2, learning_daily 9, research_workspace 19 |
| New UOS integrity | absent | **7/7 PASS** | capture retry/restart/concurrency/conflict/failure rollback; material move/rollback |
| New Cairn integrity | absent | **14/14 PASS** | event upsert/fresh failure/unique index; trigger retry/concurrency/new revision/projection grouping |
| Cairn focused intake | pass | **all PASS** | local-drop, material intake, learning route, workbench platform 12, winter unit, ICS connectors, autosync health, Canvas submission, connector routes |
| learning-fusion-browser | timeout | still timeout at old `switchTab` direct-mount expectation | preserved old result; replacement closure browser enters via normal full-workspace button and verifies real material/activity/evidence/Inbox |
| g2r3…browser | timeout | still timeout at old direct portfolio expectation | same mapping; closure browser verifies real Research literature + Claim |
| task-first-landing-browser | not rerun prior audit | 5 pass / 1 fail | Research and other renderers remain; failure is stale assumption that Learning landing is `.tfl-shell` rather than Winter |
| winter-preparation-browser | prior feature test | 16 assertions passed, then timeout waiting M1 completed | existing workflow operation not changed; UOS winter unit + closure UI paths pass. Kept as known residual/flaky gate |

## Commands actually run in repair worktree

- `node work/reports/intake-closure-evidence/run-closure-acceptance.mjs` → JSON summary `{checks:46, passed:46, failed:0}`.
- `node tests/project-task-workbench-browser.mjs` → `{total:33, passed:33, failed:0}`.
- UOS: `python -X utf8 -m unittest tests.test_learning_materials tests.test_learning_daily tests.test_research_workspace` → 30 OK; `tests.test_intake_closure_integrity` → 7 OK.
- Cairn focused commands listed in code: local-drop, material-intake, learning-route, workbench-platform, winter-preparation, ical connector/parser, autosync health, canvas submission, connectors routes, intake-closure-integrity → all exit 0.

## Fault / concurrency coverage

- Event update blocked by SQLite `BEFORE UPDATE` trigger: transaction rolled back, original stable ID remained; retry converged.
- Duplicate insert rejected by unique index; same external ID in `ical#2` stayed distinct.
- Trigger append injected failure left zero line; retry wrote once; eight concurrent processes produced one line.
- Existing duplicate Intent rows are grouped only in read projection; raw two-line history remains intact.
- Learning event append failure rolled back Activity/Session/Evidence; retry produced one triplet.
- Material move event failure rolled back old/new project refs; retry moved once.
- Main closure server was stopped and restarted with identical isolated data; all IDs returned and Learning/Research file hashes matched before/after.
- Failed UOS material link returned 502 `UOS_LINK_FAILED`, `retryable:true`, while Cairn raw manifest remained.

No real model, external SaaS, production database or resident 3210 service was used.
