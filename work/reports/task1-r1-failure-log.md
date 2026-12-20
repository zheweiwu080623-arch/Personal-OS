# Task 1 R1 — Failure and Recovery Log

日期：2026-12-20

## Test/environment failures observed during implementation

1. Legacy v1.3 browser harness initially expected `/` → `#/projects` after the approved IA changed
   default to Today. Harness expectation was updated to `#/today` + first-run gate dismissal;
   the full 47-check regression then passed. This was an outdated assertion, not a product failure.
2. First targeted `node --test` invocation ran 72 checks: 70 pass, 2 files
   (`fn-settings`, `wallpapers`) failed because `PLANNER_TEST_TMP` was not set. Re-ran those two
   files with an isolated worktree temp dir: 2/2 pass. No assertion was removed or weakened.
3. Project/Workbench browser initially could not locate `chrome.exe` through its default PATH.
   Re-ran with explicit `CHROME_PATH=C:\Program Files\Google\Chrome\Application\chrome.exe`;
   26/26 passed.
4. Initial Needs You browser assertion expected a named item even in an empty isolated action
   inbox. Product correctly showed the truthful empty state; assertion was corrected to accept
   either real explicit item or truthful empty. R1 browser finished 35/35.

## Product/runtime failures

Final R1 unified browser run:

- runtime exceptions: **0**
- unexpected failed requests: **0**
- failures: **0/35**

Final v1.3 browser: 47/47, exceptions/requests 0.  
Final Workbench browser: 26/26, exceptions/requests 0.

## Boundary

No production endpoint, credential, database or 3210 process was used for these failures or fixes.
