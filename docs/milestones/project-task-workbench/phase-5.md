# Project Task Workbench P5 — Retirement, E2E and truthful sync

## Objective

Make the shared Task Center the primary task destination, prove the complete
browser/owner interaction on disposable data, and synchronize verification
claims to executed results without manufacturing governance approval.

## Scope

- Keep the classic Cairn operational-task deep link for compatibility, but
  remove Tasks from the classic primary/core menu and expose Task Center in
  the top bar.
- Add a real Chrome/CDP E2E suite with an isolated server, synthetic owner
  data and the real Relay CLI.
- Add the three new Node test files to Cairn's portable suite.
- Record actual Cairn, University OS, Relay and browser counts.
- Regenerate the final tracked-tree manifest after staging the complete
  change set; retain the existing 114-entry asset freeze.

## Non-Goals

- No deletion of the legacy Cairn operational-task implementation.
- No new publication/license/approval evidence and no modification to grant
  redistribution rights.
- No push, main merge or production-data mutation.

## Acceptance criteria

- `/workbench.html` is reachable from Cairn's top bar and supplies
  Home/Projects/Tasks/Inbox plus the shared three-column Workbench.
- Classic primary navigation no longer presents a duplicate Tasks card.
- E2E proves refresh/cross-domain focus, exact Run isolation, Intent/Proposal/
  Task separation, HITL approval, explicit receipt acceptance, rollback Stale,
  repeated mount cleanup and responsive layout.
- Reported counts match real local execution; missing or skipped checks remain
  explicit.
- Existing publication approval and redistribution decisions stay untouched.

## Tests

Final local execution:

- Cairn portable: `153/153`, zero failures;
- University OS: `837` tests, 0 failures/errors, 1 environment-optional skip;
- Agent Relay: `161/161`;
- Project Task Workbench Chrome E2E: `26/26`;
- Documentation validator: PASS;
- Proposed asset freeze: PASS, 114/114;
- Clean committed tree manifest: PASS, 1,572/1,572;
- Current-tree privacy scan: PASS, 0 unallowlisted hits across 1,573 files;
- Registry layout and prose/count consistency: PASS.

Governance gates after commit:

- `verify-publication-gate.mjs` reports `FAIL` with `approval_present=true`
  and `approval_status=APPROVED`, solely because `HEAD` and its tree no
  longer equal the old record's `approved_commit` / `candidate_tree_oid`.
  This feature branch did not edit the approval to re-bind itself.
- `verify-source-target-committed.mjs` reports the five intentionally changed
  consolidation targets (`app.js`, `index.html`, `run-portable.mjs`,
  `components.json`, `README.md`) as hashes different from the frozen source
  target. Re-baselining that lineage is an owner governance decision, not a
  reason to rewrite approval evidence.

## Evidence

Commit sequence:

- `24643e0` P0 contracts and compatibility;
- `dcbc638` P1 read aggregation and controlled commands;
- `e3b50ab` P2 browser platform;
- `7d91945` P3 shared Task Center;
- `5ea0123` P4a Research adapter;
- `12be6ac` P4b Learning adapter;
- `9f1db5f` is the P5 implementation commit containing the browser E2E,
  navigation retirement, counts, milestone and regenerated tree manifest;
  a documentation-only follow-up records the final clean-tree governance
  gate results above.

The real-browser run uses only disposable synthetic data. It has no
uncaught runtime exception or failed module/API request. No governance
approval file was generated or changed.

## Known risks

- Cairn's local operational/reminder tasks remain accessible only through the
  legacy compatibility deep link; migrating that separate owner slice into
  the shared repository would require an explicit adapter and another
  compatibility pass.
- Historical unbound Research records and multi-Task Learning receipts keep
  their auditable unlinked/bundle semantics until an owner migration splits
  or binds them.
- The branch is local only. Publication, push and merge remain user actions.

## Next phase

No further phase is authorized by this automation. Review the final commit
list and remaining owner-migration risks before any push or merge.
