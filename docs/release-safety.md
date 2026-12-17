# Release Safety Review

Review date: **2026-12-10**

## Result

The target GitHub repository is Public. A full-source candidate monorepo is not
approved for Push. The blocking conditions are:

- University OS, Agent Relay, Platform and local prototypes do not have a
  confirmed component redistribution license in the audited snapshots;
- Pigeon declares MIT, but its third-party scope and the owner's public
  publication decision still require approval;
- the current included set contains machine-specific paths and personal or
  provider email strings that must be sanitized in the derived source tree;
- a migrated candidate history and its Git bundles must be scanned after the
  actual import, not inferred from the pre-migration public history;
- the user must choose whether the canonical repository becomes Private, remains
  Public with an approved subset, or explicitly approves and licenses the full
  source set.

The four screenshots were created from isolated synthetic state. Their
provenance remains bounded, but their inclusion is reviewed with the rest of the
first publication candidate.

## Current-tree checks

Checked:

- private-key headers;
- common GitHub, OpenAI and AWS token shapes;
- non-synthetic email-address-shaped strings;
- Windows absolute paths and common Unix user-home paths;
- tracked runtime and credential file extensions;
- internal links, JSON syntax and component-registry invariants.

The pre-migration scanner reports `FAIL`: 181 unallowlisted hits across 126 of
the 1,304 included files, consisting of 36 workspace paths, 17 user paths, 10
email strings, 58 generic Windows absolute paths and 60 semantic
identity/goal/media/place/account markers. The generic Windows-path pattern is
separator-agnostic (backslash and forward slash), so forward-slash drive paths
such as the production Pigeon workspace path are counted and sanitized rather
than missed.
Migration therefore requires a deterministic sanitization pass and a
post-sanitization rescan before any commit is eligible for review.

## Git history

The original public `main` baseline has exactly two commits:

1. `6b49d74f102840f62a8e5a06567b53edf49bc08a` - initial public documentation;
2. `b81c87071f45d73958403b327b09b3ef13920946` - 2026-11-30 portfolio expansion.

`git rev-list --count main` returned `2`. The historical statement is not a
safety proof for the candidate branch. After history import, the migration must
scan every candidate commit and the complete diff against `aef5220`, including
deleted files and binary metadata.

## Component boundaries

- Cairn has MIT licensing and a public upstream lineage.
- University OS, Relay, Platform and local prototypes remain blocked until their
  component licenses and public scope are explicitly resolved.
- Pigeon remains blocked until its publication scope is explicitly approved.
- Private component tests are local evidence, not public reproducibility.
- CWP / Collaboration Kernel is `Repository Not Located`.

## Dependency boundary

The protected local Cairn working tree uses three direct runtime dependencies:

- DOMPurify `3.2.7`;
- KaTeX `0.16.22`;
- marked `16.4.2`.

`npm audit --omit=dev` on 2026-12-09 reports one high-severity aggregate
DOMPurify finding across several advisories and one low KaTeX finding. Public
Cairn `v1.2.0` declares no npm runtime dependencies. The migration branch does
include the Cairn source's already-vendored DOMPurify, KaTeX and marked assets,
as well as the included `package-lock.json`. Dependency upgrades belong in a
separately tested Cairn change.

## Automated gate

`.github/workflows/monorepo-ci.yml` is the candidate validation workflow. The
migration branch must run:

```bash
node scripts/verify-docs.mjs
node scripts/verify-publication-gate.mjs --repository-private false
node scripts/verify-component.mjs --all
./scripts/verify-all.ps1
```

The structural validators are deterministic and require no application runtime
dependency installation. Component jobs remain independent and must report
explicit partial or not-run states rather than silently skipping failures.

The `publication-license-approval` job is intended to be a required branch
protection check. It verifies the registry gate, component license scope and
the external `PUBLICATION_APPROVAL.json`. The approval must bind
`approved_commit`, `candidate_tree_oid` and
`source_target_expected_tree_sha256`; changing any of them invalidates it. A public repository fails while the full source
scope remains unapproved. A private repository may pass validation while still
reporting `PRIVATE_CI_ALLOWED_PUBLIC_PUSH_BLOCKED`. Configuring that check as
required in GitHub branch protection remains a repository-owner action and is
not claimed as completed by this file.

On 2026-12-17 the Owner additionally authorized
`frontend/task-first` and `frontend/classic` as named frontend development
branches under a separate fast-forward policy (ADR-0006). This does not change
the release/publication commit binding above. Development pushes must descend
from `9ee2512`, stay fast-forward-only, pass the current-tree privacy scan,
remain clean and cannot delete branches. Force flags, wildcard refs and
`--no-verify` are not part of the authorization.

## Remaining safety items

1. DSH `read-only` is not an OS-level read sandbox.
2. Private credentials remain distributed across component-specific stores.
3. The canonical repository visibility decision remains with the user.
4. Dependency remediation requires a separate tested change.
5. The first candidate Push is blocked until final DSH review and the
   publication approval file both pass the pre-push guard.
