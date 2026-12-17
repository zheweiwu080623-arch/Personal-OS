# Personal OS

**A local-first personal AI infrastructure prototype that keeps external
information, personal state, Agent reasoning, evidence and authorized execution
separate.**

![Cairn Today overview](screenshots/01-today-overview.png)

This branch is the candidate Canonical Personal OS engineering workspace. After
the migration and verification gates pass, it contains the component source,
contracts, tests, architecture and engineering evidence under bounded module
directories. Personal data, credentials and runtime stores remain outside Git.

The target GitHub repository is currently **Public**, while University OS and
several prototype licenses, plus the complete component publication scope, are
unresolved. The branch therefore remains under a publication gate: local
migration work is permitted, but a public Push is blocked until the repository
owner chooses the private/subset visibility model or explicitly approves the
complete publication scope.

Current engineering snapshot: **2026-12-10**

## Problem and motivation

General assistants often collapse external facts, personal context, model
reasoning, tool calls, and completed actions into one opaque conversation or
database. That makes it difficult to answer:

- What did the external world actually report?
- What does the user's current state and evidence support?
- What did the Agent propose?
- Who authorized the action?
- What did the executor actually do?
- Was the target independently checked afterward?

Personal OS makes those boundaries explicit:

```text
external information
  -> bounded personal context
  -> Agent proposal
  -> exact user authority where required
  -> bounded execution
  -> execution receipt
  -> independent evidence / verification
```

The project is an engineering prototype, not a claim that this full chain is
already deployed as one autonomous product.

## What it is and is not

**It is**

- a mixed-language monorepo for a local-first platform;
- a working local information and work-surface prototype through Cairn;
- a private personal-state and evidence implementation through University OS,
  with partial local approval paths and a separate F1 design whose unified
  implementation is not authorized;
- an engineering-loop prototype using Codex, tests, DSH review and deterministic
  evidence;
- a publication-gated engineering workspace whose public distribution boundary
  is not yet approved.

**It is not**

- one omniscient Agent;
- a hosted multi-user service;
- a unified runtime where every component is currently connected;
- a claim that private components are publicly reproducible;
- a completed research result or autonomous external-execution product.

## Current system overview

```mermaid
flowchart LR
    User["User / final authority"] --> Cairn["Cairn<br/>external information + local UI"]
    Cairn -->|bounded read bridge| UOS["University OS<br/>personal state + evidence<br/>private"]
    UOS -->|bounded context| Agent["Agent / Codex<br/>reasoning + proposals"]
    Agent -->|proposal| UOS
    User -->|approval where required| UOS
    Pigeon["Pigeon<br/>communication prototype<br/>private"] -->|transport facts| Cairn
    Relay["Agent Relay<br/>engineering loop prototype<br/>private"] -->|development evidence| Portfolio["Personal-OS<br/>public portfolio"]
    Platform["Platform contracts<br/>design / harness"] -. planned runtime .-> Agent
```

Solid edges are implemented component-specific paths. The platform-wide
capability router, unified workflow runtime and full public end-to-end workflow
remain planned.

## Target architecture

The long-term plan is kept separately from the current engineering structure:

- [Master Architecture Plan](docs/architecture/master-architecture-plan.md)
- [Plan synchronization status](docs/architecture/plan-sync.md)
- [As-Is / To-Be glossary](docs/architecture/glossary.md)

The Master Plan source PDF was not found during the 2026-12-09 audit. Its
Markdown representation is therefore `Needs Review`, not a verified page-level
transcription.

## Repository map

| Project | Visibility | Current role |
| --- | --- | --- |
| Personal-OS | Public repository; Push currently blocked | Canonical engineering entry |
| Cairn | Public source | `apps/cairn` |
| University OS | Private | Personal state, evidence, approvals and context |
| Pigeon | Private | Communication and delivery/execution prototype |
| Agent Relay | Private | Codex/test/DSH/Git engineering-loop prototype |
| Personal OS Platform | Private / no runtime | Contracts and acceptance harness |
| Dataset Recorder | Local prototype | Synthetic event capture and provenance |
| UOS Metadata Projection | Local prototype | Owner-side metadata boundary |
| CWP / Collaboration Kernel | Not located | No source or interface verified |

See the full [Repository Map](docs/repository-map.md) and
[Repository & Module Map](docs/architecture/repository-and-module-map.md).

## Implementation status

The authoritative status table is
[docs/IMPLEMENTATION_MATRIX.md](docs/IMPLEMENTATION_MATRIX.md). It separates:

- design;
- contract definition;
- implementation;
- tests;
- end-to-end verification;
- public reproducibility.

The strongest public evidence is Cairn. Learning and Research have working
local slices in the private University OS implementation. Several planned
platform services are not implemented.

## Screenshots

The four screenshots were captured from an isolated synthetic-data build:

- [Today and attention](screenshots/01-today-overview.png)
- [Week schedule](screenshots/02-week-schedule.png)
- [Learning workspace](screenshots/03-learning-workspace.png)
- [Research readiness](screenshots/04-research-readiness.png)

See [screenshot provenance](screenshots/README.md) for boundaries.

## Quick start

After a private staging or approved checkout is available, run Cairn from the
repository root. Do not clone the feature branch from GitHub until the public
publication gate has been approved.

```bash
cd apps/cairn
npm install
node tests/run-portable.mjs
npm start
```

Expected internal Cairn verification: `155/155` test-file invocations.

For isolated state:

```powershell
$env:PLANNER_DATA_DIR = "$PWD\.demo-data"
npm start
```

Open `http://127.0.0.1:3210`. Node.js 22 or newer is required.

Run all monorepo checks from the repository root:

```powershell
./scripts/verify-all.ps1
```

See [Setup and Local Run](docs/setup-and-run.md) and the
[public demo guide](docs/demo/README.md).

## Verification

The test-count distinction is explicit:

- **Project Task Workbench candidate (`feat/project-task-workbench`)**:
  `155/155` Cairn portable test-file invocations, University OS `837` tests
  (0 failures/errors, 1 environment-optional skip), Agent Relay `161/161`,
  real Chrome Workbench E2E `26/26`, and task-first landing/work-surface
  browser E2E `20/20`.
- **Public Cairn `v1.2.0` / `7a8c82d`**: `126/126` portable test-file
  invocations passed in a clean worktree; the public CI matrix also passed.
- **Historical local Cairn `92727a6` + dirty worktree**: `149/149` passed and
  contains 23 additional test-file entries relative to the public baseline.
- **105**: stale CI comment only; it is not the executed list size.
- University OS private suite: `825/825`.
- Pigeon private suite: `23/23`.
- Agent Relay private suite: `63/63`.
- Personal OS Platform acceptance harness: 33 fixtures and 4/4 exit-code matrix
  pass; F1 full semantic validator `NOT RUN`.
- Dataset Recorder: `44/44`.
- UOS Metadata Projection: `40/40`.

These are test-file/unittest counts, not assertion counts. See
[Verification](docs/verification.md) for commands, commit boundaries and
environment details.

The **local unreleased Cairn working tree** used for this audit reports one
high-severity aggregate DOMPurify finding and one low KaTeX finding. Public
Cairn `v1.2.0` does not declare these npm dependencies. A dependency upgrade is
a separate code change and is not part of this documentation revision.

## Documentation reading paths

**Architecture reader**

1. [Why and target architecture](docs/architecture/master-architecture-plan.md)
2. [Repository relationships](docs/architecture/repository-and-module-map.md)
3. [Implementation Matrix](docs/IMPLEMENTATION_MATRIX.md)
4. [Roadmap](docs/ROADMAP.md)
5. [Decision records](docs/decisions/README.md)

**Engineer / developer**

1. [Setup and run](docs/setup-and-run.md)
2. [Core modules](docs/core-modules.md)
3. [Verification](docs/verification.md)
4. [Component registry](components.json)
5. [Documentation validator](scripts/verify-docs.mjs)

## Privacy and public boundary

This repository must not contain personal plans, mail, observations, account
data, credentials, private keys, runtime databases, logs or local absolute
paths. See [PUBLIC_BOUNDARIES.md](PUBLIC_BOUNDARIES.md) and
[SECURITY.md](SECURITY.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). Public changes must keep architecture
facts, implementation status and evidence distinct.

## License

The root MIT license covers only material that the component owner has
explicitly placed under that scope. It does not automatically relicense imported
component source. See [LICENSE_SCOPE.md](LICENSE_SCOPE.md),
[the publication boundary audit](docs/engineering/PUBLICATION_BOUNDARY_AUDIT.md)
and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
