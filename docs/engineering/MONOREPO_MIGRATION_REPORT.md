# Canonical Monorepo Migration Report

> Status: migration plan under DSH review; a disposable preview has passed but
> no real canonical staging clone has been
> created and no source has been pushed
> Base commit: `aef5220163fccca570f3a125e1c22eaf46b7e14d`  
> Proposed branch: `feat/monorepo-consolidation-2026-12-10`

## 0. Authority and status

- The user selected monorepo convergence in `AUTHORITY_V3_TASK.md`
  (`SHA-256 15E45A05B85F354AED21992AB84F2B36EDEBB9ADB5504D8FACA78F1FDCBCBF48`).
- The topology decision is recorded in `USER_TOPOLOGY_DECISION_R1.md`.
- The resulting worktree is **Experimental**, not Canonical-public, until source,
  licenses, tests, security and publication boundaries pass review.
- This migration does not reopen R2 and does not authorize F1 implementation,
  T00, C0b Phase B, C0c, G0, T01 or T01a.

## 1. Safety model

- Keep the existing `docs/personal-os-portfolio-remediation` branch unchanged.
- Create a separate experimental staging clone under
  `work/monorepo-staging/Personal-OS`.
- Keep the staging remote named `origin`, set its push URL to a disabled
  sentinel, and install a pre-push guard. Direct guard invocation with the
  target branch ref must fail until a recorded publication approval exists.
- Original component repositories remain untouched and are treated as migration
  sources only.
- No reset, clean, checkout-overwrite or Force Push.

## 2. Directory target

```text
apps/cairn/
systems/university-os/
services/pigeon/
services/agent-relay/
platform/contracts/
platform/tests/
platform/tools/
tools/dataset-recorder/
tools/uos-metadata-projection/
docs/engineering/
scripts/
tests/integration/
```

Existing public architecture, roadmap, decisions, validation assets and
screenshots remain in place.

## 3. Git history strategy

Use `git subtree add` without squash for the four committed repositories:

| Source | Ref | Target prefix |
| --- | --- | --- |
| Cairn | public `origin/main` @ `7a8c82d` (contains local `92727a6`) | `apps/cairn` |
| University OS | `main` @ `a83f57d` | `systems/university-os` |
| Pigeon | `main` @ `d372fb0` | `services/pigeon` |
| Agent Relay | `main` @ `f2e9646` | `services/agent-relay` |

This preserves their existing commit histories under the imported paths.

【实测】A disposable dry-run completed at
`work/monorepo-staging/_subtree-dry-run-public-20261210`:

- Cairn: 22 imported commits, 26 Cairn history commits, 423 tree files and 32
  total commits in the disposable validation history;
- University OS: 2 commit objects, 252 files;
- Pigeon: 2 commit objects, 73 files;
- Agent Relay: 2 commit objects, 19 files;
- final dry-run HEAD: `8214530f65ae8d94e4ae369d733de34822fb8926`;
- disabled push URL made `git push --dry-run` fail with exit code `128`.

Evidence: `MIGRATION_EVIDENCE/SUBTREE_PUBLIC_CAIRN_DRY_RUN.bundle` and
`MIGRATION_EVIDENCE/SUBTREE_PUBLIC_CAIRN_DRY_RUN.txt`.

Platform has no commit. Dataset Recorder and UOS Metadata Projection are not Git
repositories. They are imported as provenance-labelled snapshots rather than
fabricated histories.

## 4. Dirty worktree overlay

After history import, overlay the current functional source from each original
worktree as a separate commit per component.

- Use `git ls-files -co --exclude-standard` as the inventory source.
- Capture pre-overlay status, combined patch and untracked manifest privately.
- Use the machine-readable `SOURCE_DISPOSITION.json`; no prose-only exclusion is
  sufficient. Every source file has an include/exclude reason; include rows have
  a target path and excluded rows have `target_path: null`.
- Preserve source, tests, contracts, docs, required static assets and explicitly
  synthetic fixture JSONL.
- Exclude runtime stores, credentials, account config, mail, logs, caches,
  worktrees, generated evidence, browser profiles and local absolute paths.
- Compare imported baseline files with current overlays by SHA-256.

The derived-source sanitizer is a required migration step. It copies the 1,304
included source files, applies deterministic path/email remediation and records:

- `SANITIZATION_RESULT.json`;
- `PATH_SANITIZATION_MAP.json`;
- `CONTENT_SANITIZATION_MAP.json`;
- `SANITIZED_SOURCE_PRIVACY_SCAN.json`.

Current measured result: 168 content changes, 60 files with path remediation and
zero unallowlisted hits after rescanning all 1,304 files.

The resulting commits must say that they preserve pre-migration dirty work; they
must not claim the source was previously committed in the component repository.

## 5. Required root assets to add

- `components.json` schema v3 with real `path`, entrypoints, test commands,
  visibility, ownership and source lineage.
- `scripts/verify-all.ps1` and `scripts/verify-all.sh`.
- `scripts/verify-component.mjs` or equivalent component selector.
- `scripts/verify-docs.mjs`.
- `.github/workflows/monorepo-ci.yml`.

The current public README, ARCHITECTURE, repository map, release safety,
SECURITY, PUBLIC_BOUNDARIES, THIRD_PARTY_NOTICES, implementation matrix,
verification and demo documents must be updated in the same migration branch.
Any claim that the repository is documentation-only, contains no private source,
or safely omits component dependencies must be removed or rewritten to match
the actual tree. The docs validator rejects the known stale phrases.
- Root `package.json` with private monorepo metadata and no runtime application.
- Root `.gitignore` covering all component runtime/private paths.
- Six engineering reports required by V3.0.
- Synthetic integration files under `examples/synthetic/`.

Draft assets are maintained in `work/monorepo-plan-assets/` and will be copied
into the migration branch:

- `schemas/public-components.v3.schema.json`;
- `components.v3.example.json`;
- `scripts/verify-component.mjs`;
- `scripts/verify-all.ps1`;
- `scripts/verify-all.sh`;
- root `package.json`;
- root `.gitignore`;
- root `.gitattributes`;
- `.github/workflows/monorepo-ci.yml`.

## 6. Component verification commands

The exact executable/args/cwd/expected exit code are stored in the v3 registry.

| Component | Command | Cwd | Expected |
| --- | --- | --- | --- |
| Cairn | `node tests/run-portable.mjs --json` | `apps/cairn` | 149/149 internal file invocations |
| University OS | `python -X utf8 tests/run_tests.py` | `systems/university-os` | 825/825 |
| Pigeon | `python -X utf8 -m unittest discover -s tests -p "test_*.py" -v` | `services/pigeon` | 23/23 |
| Agent Relay | `python -X utf8 -m unittest discover -s tests -p "test_*.py" -v` | `services/agent-relay` | 63/63 |
| Platform | `python -X utf8 tests/run_acceptance.py --f1-package f1-baseline --f1-derived-json f1-derived-package.json --report-dir ../artifacts/verify/platform-acceptance` | `platform` | 33 fixtures; 4/4 exit codes; F1 full validator NOT RUN |
| Dataset Recorder | `python -B -X utf8 tests/run_tests.py` | `tools/dataset-recorder` | 44/44 |
| UOS Projection | `python -B -X utf8 tests/run_tests.py` | `tools/uos-metadata-projection` | 40/40 |

The `verify-component` runner uses argv arrays with `shell:false`, records exit
code and output tails, and generates `artifacts/verify/summary.json`.
Platform is reported as `PARTIAL / F1_FULL_VALIDATOR_NOT_RUN`, not full PASS.

The Platform import preserves its existing `contracts/`, `tests/`, and `tools/`
layout beneath `platform/` rather than inventing a second harness.

## 7. CI strategy

Jobs:

1. docs/schema/component registry;
2. Cairn;
3. University OS;
4. Pigeon;
5. Agent Relay;
6. Platform acceptance;
7. Dataset Recorder;
8. UOS Metadata Projection;
9. integration smoke.

If the repository remains public, private components cannot be pushed or
executed as public CI evidence. If it becomes private, all jobs can run under
the repository's access policy. Skips must be explicit and must not be represented
as PASS.

The Windows component matrix is authoritative because Cairn, Pigeon and Relay
contain Windows-specific launch/test paths. Docs/schema verification runs on
Ubuntu. Each job retains a hashed summary artifact.

## 8. Security and license gates

Before any public Push:

- component license and root-license scope review;
- current tree and full candidate-history scan;
- credential/personal-data scan;
- PNG metadata scan;
- forbidden runtime path scan;
- source manifest/hash comparison;
- DSH final review.

The current licensing/publication audit blocks public Push.

The machine-readable disposition is `SOURCE_DISPOSITION.json`. Included browser
profiles, cookies, login/history databases, runtime JSONL, output directories,
lock files and credentials must equal zero.

`COMPONENT_LICENSE_AUDIT.md` records per-component license paths and gaps.
Before public Push, add a root-license scope statement, per-component SPDX
metadata/notices, and updated notices for Cairn's vendored DOMPurify, KaTeX and
marked assets.

## 9. Migration sequence

1. Capture original bundles, patches and manifests.
2. Re-run all baseline tests.
3. DSH reviews this plan.
4. Create experimental staging clone from `aef5220`; disable push.
5. Import committed histories with subtree.
6. Overlay current source per component.
7. Import non-Git prototypes.
8. Add root tooling, registry, docs and CI.
9. Run component and root tests in new paths.
10. Generate migration/source-lineage reports.
11. DSH reviews source completeness and security.
12. Repair findings.
13. Pause for publication/visibility decision. No push URL is enabled before
    this approval.
14. Commit and Push only to the approved branch on the approved repository.

The public Push remains blocked until a separate approval is recorded outside
the candidate commit at `artifacts/publication/PUBLICATION_APPROVAL.json` (or a
path supplied by `PERSONAL_OS_PUBLICATION_APPROVAL`) and every component
license/source-scope item is resolved. The approval binds the exact commit,
Git tree OID and source-target aggregate.

## 10. Acceptance

- All approved source appears at real monorepo paths.
- Each unmodified source file matches its pre-migration canonical SHA-256.
- Each modified source file matches `final_expected_sha256`, retains its
  `sanitized_expected_sha256`, and appears in the content sanitization map.
- Dirty worktree changes are represented in overlay patches/commits.
- No runtime/private/credential file is included.
- Tests run from new paths.
- Root verification works.
- DSH final review passes or only non-blocking suggestions remain.
- Public visibility/license gate is explicitly approved before Push.
