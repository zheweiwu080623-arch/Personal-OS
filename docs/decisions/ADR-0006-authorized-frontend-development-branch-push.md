# ADR-0006 — Authorized frontend development-branch push

- Status: Accepted
- Date: 2026-12-17
- Authority: Owner (`zheweiwu080623-arch`)

## Context

The existing publication approval intentionally allows only exact approved
publication commits and branch names. It correctly blocks release snapshots
that have not been reviewed, but it also prevents two explicitly separated
frontend work branches from being published for comparison:

- `frontend/task-first`
- `frontend/classic`

## Decision

The Owner selected a separate development-branch policy rather than weakening
the release approval. `PUBLICATION_APPROVAL.json` now contains a
`development_branch_policy` authorized only for those two exact refs.

The original publication approval fields remain the release binding. A
development push:

- must target the same `origin` repository;
- must be a fast-forward descendant of approved baseline `9ee2512`;
- may create/update only the two named `refs/heads/frontend/*` refs;
- cannot delete or force-update a branch;
- requires the checked-out branch and working tree to be clean;
- must pass the current-tree privacy scanner before Git contacts the remote;
- must still satisfy the existing component/source/license scopes and public
  push gate.

## Consequences

- The two frontend branches can be published without rebinding or pretending
  to replace the release publication approval.
- Changes on those branches remain scoped to the named frontend development
  branches; they do not authorize a new release branch or merge to main.
- Future commits on those branches remain pushable while they stay descendants
  of the approved baseline and pass the deterministic checks. Removing a
  branch from authorization requires a new Owner decision in the approval.
- The pre-push validator, not a force-push exception or `--no-verify` flag,
  remains the authority for the push.

## Evidence

- Owner instruction on 2026-12-17: select solution 1 to update the development
  branch governance and publish the two frontend branches.
- `artifacts/publication/PUBLICATION_APPROVAL.json` carries the structured
  authorization reference and scope.
- `tests/integration/publication-guard.test.mjs` covers authorized, unlisted,
  non-fast-forward, deletion, dirty-tree and failed-privacy-scan cases.
