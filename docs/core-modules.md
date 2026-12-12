# Core Modules

This page describes component responsibilities. Exact implementation stages and
public reproducibility are in the
[Implementation Matrix](IMPLEMENTATION_MATRIX.md).

## Cairn

**Status: Implemented local application; imported from the MIT-licensed public
lineage plus reviewed internal changes.**

Cairn is the external-information plane. It runs as a local Node.js web
application on `127.0.0.1:3210` and uses SQLite for local state.

Core responsibilities:

- ingest and normalize external sources;
- present today, schedule, task and notification views;
- expose bounded capabilities to the rest of the system;
- load optional modules from declarative manifests;
- preserve source identity, freshness and unavailable states.

Implemented source families include Canvas, IMAP email, arXiv, RSS/Atom,
calendar ICS, generic JSON APIs and local files. This is a broad but not
universal connector set.

Public baseline verification snapshot: commit
`7a8c82dfc3749b6fd4061091fdfff3290e256782`, `126/126` portable test-file
invocations. The internal dirty-overlay baseline is `149/149`; the migrated
result must preserve the public-only sanitization changes before it is accepted.

## Module and capability runtime

**Status: Implemented.**

Cairn's module system separates the stable application shell from optional
features. A module declares its entry point, data reads/writes, permissions and
capabilities. The runtime supports:

- view, processor and gadget modules;
- manifest-driven discovery;
- capability execution with explicit input schemas;
- bounded write actions;
- disable/registration policies;
- failure results that remain visible to the UI.

The runtime is intentionally not an unrestricted plugin system. Registration
does not grant trust or execution authority.

## University OS

**Status: Implemented private component at `systems/university-os`; public
redistribution is blocked pending a license decision.**

University OS is the personal-state and evidence plane. It maintains
user-confirmed goals, context, tasks, evidence, briefings, learning records and
research records. It also exposes bounded read-only views to the Agent and to
Cairn.

The engineering source and tests are present in the local canonical candidate.
Runtime JSON stores, personal context, evidence records and secrets are excluded.

## Learning workspace

**Status: Implemented as a local product slice.**

The Learning workspace connects a course/domain portfolio to projects, units,
sessions and saved evidence. It distinguishes:

- **Activity:** what the user reports or the system observes;
- **Evidence:** an inspectable output or assessment record;
- **Mastery:** a separate, conservative state that is not inferred from a single
  session or self-report.

It also supports versioned handbooks, local Markdown/KaTeX rendering, contextual
teaching and examiner feedback. External PDFs and unobserved reading remain
explicitly outside the telemetry boundary.

## Research workspace

**Status: Implemented for research setup and run governance; experiment planned.**

The Research workspace tracks literature, questions, gaps, hypotheses,
protocols, datasets, runs and memos. Important implementation properties:

- imported papers, inspected full text and metadata-only records are separate;
- notes require page or section references;
- protocols remain drafts until user approval;
- dataset and run approvals are separate gates;
- runs are immutable and include environment, command, logs, seed and
  reproduction metadata;
- an unexecuted run never displays scientific results.

The portfolio snapshot includes research readiness and an empty result state. It
does not claim a completed LongMemEval benchmark or a supported research result.

## Agent boundary

**Status: Partially Implemented.**

The Agent receives a bounded context packet instead of unrestricted database
access. It can propose actions, explanations and plans. Direct mutation of user
goals, completion claims or confirmed facts is not allowed through this
interface.

Local read-only contracts and adapter paths exist. Compatibility with every
third-party MCP or agent runtime is not claimed.

## Pigeon execution boundary

**Status: Prototype at `services/pigeon`; the component declares MIT, while
public redistribution remains blocked pending the owner's publication decision
and third-party scope review.**

Pigeon represents the communication and execution boundary. The project tests
receipt, retry, redaction and permission semantics. Credentials, mail archives,
the second Codex home, runtime databases and account state are excluded.

The public project should be evaluated as an architecture and a working local
prototype, not as a fully autonomous execution product.

## Agent Relay

**Status: Private engineering-loop prototype at `services/agent-relay`; public
redistribution is blocked pending a license decision.**

Agent Relay tests a development-time workflow:

```text
isolated Git checkout
  -> Codex implementation
  -> automated tests
  -> fixed DSH review bundle
  -> bounded repair
  -> receipt and Git evidence
```

It is not a production Personal OS Workflow Runtime and does not own personal
state. Its latest private suite passed 63/63 tests.

## Personal OS Platform contracts

**Status: Contract and acceptance prototype at `platform/`; public
redistribution is blocked pending a license decision.**

The Platform source contains schema fixtures and acceptance checks. It has no
original commit baseline, no public remote and no runtime. A passing contract
harness does not authorize F1 implementation. The current harness passes 33
fixtures and the four-way exit-code matrix; the F1 full semantic validator
remains `NOT RUN`.

## Dataset Recorder

**Status: Local synthetic prototype at `tools/dataset-recorder`; public
redistribution is blocked pending a license decision.**

The Recorder captures synthetic University OS, Agent Relay and Cairn-shaped
events with append-only JSONL, hashes, cursor recovery, quarantined failure
metadata and a privacy allowlist. Latest private suite: 44/44.

It does not run as a daemon and does not read live personal stores.

## UOS Metadata Projection

**Status: Local synthetic prototype at `tools/uos-metadata-projection`; public
redistribution is blocked pending a license decision.**

The projection separates an owner-side allowlist projection from an isolated
Recorder consumer. The process boundary is useful for testing data minimisation,
but it is not an OS-level security sandbox. Latest private suite: 40/40.

## CWP / Collaboration Kernel

**Status: Unknown / Repository Not Located.**

The planning brief names CWP as a potential collaboration kernel. No repository,
package, interface or executable path was located during the audit. It is not
included as an implemented module.

## Component relationships

- [Repository Map](repository-map.md)
- [Repository and Module Map](architecture/repository-and-module-map.md)
- [Implementation Matrix](IMPLEMENTATION_MATRIX.md)
- [Master Architecture Plan](architecture/master-architecture-plan.md)
