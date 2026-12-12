# Migration and Compatibility Plan

> **STATUS**: PROPOSED — DESIGN ONLY  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Principles

- no production migration in F1;
- add contracts before moving data;
- preserve old readers during transition;
- each projection names source owner/revision;
- preserve D11 operational task IDs;
- no title-based merge;
- backup and rollback are mandatory before later migration authorization.

## 2. Cairn source and Assessment

| Field | Value |
|---|---|
| Source | `source-item.v1`, processor/connector rows |
| Target | `source_item.v2`, `source_revision.v1`, `assessment.v1` |
| Owner | Cairn |
| Transformation | map stable source/external IDs; compute content hash; create revisions; map current rule output to Assessment |
| Validation | source identity, hash, revision, provenance, no illegal transformation |
| Rollback | keep legacy tables/readers; disable new projection |
| Risk | connector refresh can erase history |
| Authorization | dedicated Cairn migration task |

## 3. UOS personal state

| Field | Value |
|---|---|
| Source | `goals.json`, `tasks.json`, `opportunities.json`, proposals, sessions |
| Target | goal, planning task, curated opportunity, Proposal, SessionSummary |
| Owner | UOS |
| Transformation | add stable IDs/refs; preserve local task separation; map proposal stores explicitly |
| Validation | no duplicate canonical writer; no history loss |
| Rollback | preserve original JSON and compatibility readers |
| Risk | multiple Proposal/session representations |
| Authorization | dedicated UOS migration task |

## 4. Approval and Receipt

| Field | Value |
|---|---|
| Source | `permissions.json`, `agent_sessions.json`, Evidence receipts |
| Target | approval.v1, session_summary.v1, execution_receipt.v1 |
| Owner | UOS/Executor |
| Transformation | map legacy approval records; mark unbound records non-approvable; receipt re-ingest only with authenticity proof |
| Validation | atomic consume; proof binding; no inferred approval |
| Rollback | retain historical audit, disable new executor path |
| Risk | old approvals lack required fields |
| Authorization | F3/F5 implementation authorization |

## 5. Pigeon

| Field | Value |
|---|---|
| Source | outbox records and result schema |
| Target | pigeon.outbox.v1 and Cairn SourceItem |
| Owner | Pigeon -> Cairn |
| Transformation | outbox adapter; synthetic-only P1 |
| Validation | duplicate/replay, source provenance, delivery/execution split |
| Rollback | disable adapter; legacy outbox remains |
| Risk | real communication leakage |
| Authorization | F2/F6 integration task |

## 6. Irreversibility and backup

No irreversible transformation is authorized. Later migration must first:

- snapshot source data;
- produce pre/post counts and hashes;
- preserve source backups;
- define tested restore;
- obtain dedicated migration authorization.

## 7. Forbidden migration

- direct cross-repo DB editing;
- in-place rewrite of dirty worktrees;
- deleting legacy records;
- backfilling user decisions from inferred values;
- importing a dirty Dashboard worktree wholesale.
