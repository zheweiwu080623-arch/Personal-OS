# Intake Closure Gaps and Risks

## Accepted closure scope

All six audited failures have code fixes and isolated verification. Final status of the closure scope is **Implemented & Verified** on synthetic data.

## Remaining limits / decisions

- No real Canvas/email/Feishu/arXiv/RSS provider, paid model, production data or resident 3210 switch was exercised. Those remain `Implemented but Unverified` for live external conditions.
- Existing historical duplicate Intents are only grouped in the read projection; no cleanup is authorized or performed. Raw intake remains auditable.
- Resident 3210 still runs the non-Git copy. Deploying this repair needs a separately approved backup, diff, cutover and rollback plan.
- Old browser tests assume direct `switchTab()` mounts full modules. Product now deliberately keeps Task-first default and enters full workspace through a visible normal button. Their original failures are retained; `run-closure-acceptance.mjs` is the stronger replacement for real Owner data. Test files should later be rewritten in a separate approved test-maintenance change, not silently weakened here.
- `winter-preparation-browser.mjs` passed 16 checks then timed out waiting for M1 completion; no Winter workflow code was changed in this closure. Related Winter unit, closure Learning UI, and Workbench tests pass. Treat the browser timeout as a residual test-stability issue requiring separate diagnosis.
- Connector full-sync still clears shadow rows before reinsert; this was outside the six authorized fixes. ICS projected event identity is transactional, but connector shadow replace remains documented risk.
- Learning portfolio bootstrap performs writes during UI load; this was pre-existing and outside the six fixes. Restart read-back was verified using hashes captured immediately before restart.
- Profile/schema changes are additive and backward compatible. Real databases were not migrated.

## Status classification

| Capability | Status |
| --- | --- |
| ICS identity upsert + unique guard + failure retry | Implemented & Verified |
| Learning capture persistent idempotency + concurrency/replay | Implemented & Verified |
| Material Move atomicity + old project removal | Implemented & Verified |
| Research trigger revision fingerprint + concurrent dedupe | Implemented & Verified |
| Full Learning/Research workspace reachable from normal UI | Implemented & Verified |
| Real providers / real model semantics | Implemented but Unverified |
| Resident 3210 cutover | Blocked pending explicit user authorization |

No commit, push, merge, deployment, Multi-Agent or N3 work was performed.
