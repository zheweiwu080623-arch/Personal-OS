# Core Modules

## Cairn

**Status: Implemented local application.**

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

**Status: Implemented privately; source not included here.**

University OS is the personal-state and evidence plane. It maintains
user-confirmed goals, context, tasks, evidence, briefings, learning records and
research records. It also exposes bounded read-only views to the Agent and to
Cairn.

The public edition documents the contracts and verified behavior, but does not
distribute the source tree or personal data.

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

**Status: Prototype.**

Pigeon represents the communication and execution boundary. The project tests
receipt, retry, redaction and permission semantics, but private environment
adapters and credentials are intentionally absent from the public edition.

The public project should be evaluated as an architecture and a working local
prototype, not as a fully autonomous execution product.
