# Master Architecture Plan

> **Status**: `PARTIAL / NEEDS REVIEW`
> **Reported source**: `PersonalOS_Master_Architecture_Plan_v1_0.pdf`
> **Reported version/date**: V1.0 discussion draft / 2026-11-18
> **Original PDF**: not present in the verified workspace; page-level citations unavailable
> **Synchronization**: [plan-sync.md](plan-sync.md)
> **Authority**: this Markdown file is a structured secondary representation for
> navigation and engineering planning. It is not a declaration that the source
> PDF was independently verified or that the target architecture is implemented.

## 1. Purpose

Personal OS is a person-centred platform for connecting personal context,
multiple Agents, real working environments, and long-running workflows.

It is not:

- one super-Agent;
- one chat window with broader permissions;
- a conventional personal information manager;
- a promise that every module described here is implemented.

The architecture separates stable authority, replaceable capability, execution,
evidence, and public documentation so that the system can evolve without
silently accumulating duplicate owners.

## 2. Three persistent loops

| Loop | Purpose |
| --- | --- |
| Personal Life & Growth | Understand personal state, goals, learning, plans, and changing circumstances |
| Collaborative Production | Coordinate people and Agents around Projects, Workspaces, Artifacts, proposals, and review |
| Agent Lifecycle & Evolution | Register, run, observe, evaluate, recover, retire, and improve Agents and capabilities |

The loops share references and policy, but they do not share one mutable
universal database.

## 3. Seven logical layers

| Layer | Responsibility | Current engineering mapping | State |
| --- | --- | --- | --- |
| Experience Shell | Continuous navigation, task workspace, notifications, approvals and device adaptation | Cairn UI, University OS Learning/Research surfaces, local web views | Partial |
| Personal Context & Intelligence | Personal state, goals, context, memory, evidence and assessment inputs | University OS private stores and bounded context | Partial, privately implemented |
| Agent & Workflow Control | Agent profiles, instances, runs, plans, workflow execution and recovery | Codex/Relay prototype plus component-specific runners | Prototype |
| Collaboration Kernel | Proposals, negotiations, shared working state and cross-Agent coordination | CWP / new collaboration kernel not located | Not located |
| Extension Runtime | Adapters, tools, connectors, execution environments and capability isolation | Cairn modules/capabilities, component adapters | Partial |
| Ability Ecosystem | Versioned Ability packages, manifests, discovery, installation, upgrade and revocation | Cairn manifests and a proposed platform module registry | Design / partial |
| Governance & Learning | Authority, policy, approval, audit, evidence, evaluation and feedback | R2/F1 contracts, local permission checks, tests | Design accepted; runtime incomplete |

The layers are logical boundaries. They do not imply seven microservices.

## 4. Three system planes

### Control Plane

Owns identity, ownership, policy, capability selection, workflow state,
approval, scheduling, retries, and recovery.

### Execution Plane

Performs bounded work through an Agent runtime, connector, tool, Adapter, or
target-system Executor. Execution reports a receipt; it does not declare the
desired outcome complete.

### Data Plane

Stores owner-specific state and references. Artifact content remains with the
external authoring environment where appropriate; Personal OS stores identity,
version, relationship, status, policy, receipts, and evidence.

## 5. Four data domains

| Data domain | Examples | Current tendency |
| --- | --- | --- |
| Personal Domain | Goals, context, learning, research, preferences, personal evidence | University OS / user-confirmed state |
| Agent Domain | Agent profiles, instances, runs, sessions, context snapshots, tool invocations | Component-local; unification proposed |
| Work Domain | Projects, workspaces, tasks, workflow runs, proposals, artifacts, revisions | Cairn, University OS, Git and external applications |
| System Domain | Policies, approvals, capabilities, registry state, audit, telemetry, errors | Distributed; platform contracts proposed |

## 6. Core objects

The planning vocabulary includes:

`User`, `Agent Profile`, `Agent Instance`, `Agent Run`, `Project`,
`Workspace`, `Session`, `Task`, `Workflow`, `Artifact`, `Revision`,
`Proposal`, `Operation`, `Evidence`, `Event`, `Memory`, `Policy`, and
`Ability`.

The following distinctions are mandatory:

- Agent Instance is not Agent Run.
- Agent Run is not a Task.
- Agent process exit does not imply task failure or success.
- Chat-session end does not imply workflow completion.
- Artifact metadata is not the authoritative content of an external editor.
- Execution receipt is not independently verified evidence.
- Capability declaration is not proof of implementation.

## 7. Cross-system invariants

1. User is the final authority.
2. Each canonical object has one writer.
3. Agent reasoning never becomes owner authority merely by being registered.
4. High-impact actions require exact, scoped approval.
5. Proposal, approval, execution, receipt, evidence, and fact remain distinct.
6. Missing or unavailable state remains explicit.
7. Cross-owner writes use versioned commands or contracts.
8. Every important completion claim points to code, test, receipt, or reviewed
   evidence.

## 8. Core services

| Service | Stable responsibility |
| --- | --- |
| Identity & Ownership | Principal, owner, scope and stable references |
| Contract Registry | Versioned schemas, API and event catalogs |
| Capability Registry | Capability discovery, compatibility, health and activation |
| Policy / Approval | Permission decision and exact human authorization |
| Transaction Coordinator | Correlation, idempotency, state transitions and outbox |
| Execution | Bounded invocation of a selected implementation |
| Receipt Ingestion | Persist executor-reported results without promoting them to fact |
| Evidence & Verification | Append evidence and independently read back target state |
| Event Ledger | Append immutable transitions and corrections |
| State Projection | Build disposable views from authoritative records |
| Observability | Correlation, redaction, cost, latency, errors and audit |

## 9. Ability model

### Distinctions

- **Capability**: a declared function with input/output and effects.
- **Ability**: a versioned package that may provide one or more capabilities.
- **Adapter**: integration boundary for an external application or service.
- **Connector**: source/transport integration.
- **Skill**: a model-facing or user-facing reusable procedure; it is not an
  authorization boundary.
- **Workflow Template**: a reusable composition of steps and policies.

### Proposed Ability manifest

The minimum manifest should include:

- identity and version;
- source and integrity reference;
- provided capabilities and schemas;
- required permissions and data scopes;
- side effects;
- dependencies and compatibility range;
- health, budget, timeout and failure metadata;
- installation, upgrade and revocation metadata;
- trust class;
- test and conformance entry points.

### Lifecycle

```text
discovered -> verified -> installed -> enabled
     |            |           |          |
     +--------- rejected <----+------> disabled
                                      -> upgraded
                                      -> revoked
```

Registration does not imply trust, enablement, execution authority, or a
successful health check.

## 10. Domain, Artifact, and Revision model

- A Project groups intent and bounded work.
- A Workspace groups context and tool surfaces for a task.
- A Task states a desired outcome and acceptance condition.
- An Artifact is a stable reference to content or software.
- A Revision points to an immutable version or external revision.
- A Proposal suggests an operation but is not authorization.
- An Operation describes a concrete execution attempt.

External editors retain ownership of their document content. Personal OS may
store references, revisions, hashes, status, provenance, and governance data.

## 11. Event Ledger and State Projection

### Event Ledger

- append-only;
- correlation and transaction IDs;
- producer identity;
- schema and schema version;
- idempotency key;
- provenance;
- immutable correction or supersession events.

### State Projection

- derived, rebuildable, and disposable;
- records source-of-truth references and projection version;
- never becomes the sole canonical store;
- must represent stale, partial, unavailable and unknown states.

## 12. Memory model

Memory is not one undifferentiated vector database. Candidate memory classes
include:

- user-confirmed facts;
- inferred observations;
- episodic project/session records;
- procedural knowledge;
- preferences;
- temporary working context.

Each class requires source, confidence, scope, retention, correction,
invalidation and retrieval policy. Forgetting is a governed operation, not a
silent overwrite.

## 13. Agent lifecycle

```text
profile
  -> instance
  -> run
  -> bounded context
  -> proposal / operation
  -> receipt
  -> evidence
  -> evaluation / feedback
  -> pause / recover / retire
```

Profiles are durable configuration. Instances are active identities or
allocations. Runs are executions with budgets, policy revisions, logs and
terminal states. A dead runtime is `unknown` until reconciled; it is not
automatically failed or complete.

## 14. Workflow model

A Workflow Definition declares:

- inputs and acceptance conditions;
- typed steps and dependencies;
- permissions and approval points;
- retry and timeout policy;
- idempotency and compensation;
- persisted checkpoints;
- pause/resume/recovery semantics;
- artifact and evidence outputs.

A Workflow Run records the immutable definition version, inputs, policy
revision, checkpoints, attempts, terminal state and evidence references.

## 15. Resource-level conflict management

Conflicts are handled at the granularity of the affected object:

- current-state record plus revision;
- event stream for history;
- optimistic concurrency for writes;
- explicit conflict records for semantic disagreement;
- CRDT only where concurrent collaborative text is genuinely required;
- no last-write-wins for permissions, task priority, evidence, or approval.

## 16. Existing project inheritance

| Existing project | Inherited responsibility | Target architecture relationship |
| --- | --- | --- |
| Cairn | External information, local work surfaces, capabilities | Data-owning application and Extension Runtime participant |
| University OS | Personal state, evidence, approvals, context | Data-owning application and governance participant |
| Pigeon | Communication and execution transport | Authorized execution adapter |
| Agent Relay | Codex, test, DSH and Git engineering loop | Development-time engineering infrastructure |
| Personal OS Platform | Contract and acceptance harness | Contract foundation; no runtime yet |
| Dataset Recorder | Synthetic event capture and provenance | Evaluation/data observation prototype |
| UOS Metadata Projection | Owner-side field projection | Privacy-boundary prototype |
| CWP | Collaboration kernel candidate | Unverified / Repository Not Located |

## 17. Six end-to-end scenarios

These are product targets, not claims of current completion.

| Scenario | Desired integrated capability | Current state |
| --- | --- | --- |
| Learning and course management | Context, plan, study, assessment, evidence, next action | Partial local slices |
| Collaborative document writing | Workspace, proposals, revisions, review, external editor | Not implemented end-to-end |
| Software development and testing | Task, context, Codex, tests, review, receipt, evidence | Prototype in Relay; no production loop |
| Premiere collaborative editing | Adapter, render/export verification, project references | Planned |
| Music co-creation | Local media context, proposal, external editing, provenance | Exploratory |
| Remote and proactive assistance | Device presence, approval, bounded execution, recovery | Partial / planned |

## 18. Engineering path E0-E6

| Stage | Goal | Current status |
| --- | --- | --- |
| E0 Read-only Audit | Establish repository, ownership, evidence and safety facts | In progress for this portfolio remediation |
| E1 Kernel Foundation | Deploy identity, contracts, registry, policy and transaction primitives | Not started |
| E2 Agent & Workflow | Agent run, workflow state, pause/resume, receipts | Not started as unified runtime |
| E3 Ability Runtime | Manifest, install, enable, upgrade, revoke, isolation | Design only |
| E4 First Scenarios | One or more end-to-end product slices | Partial Cairn/UOS product surfaces, not unified E4 |
| E5 Multimodal Extensions | Document, media, visual and cross-application Adapters | Planned |
| E6 Personalization & Proactivity | Long-term adaptation under user control | Planned |

## 19. Risks and controls

| Risk | Control |
| --- | --- |
| Concept diagrams mistaken for implementation | Explicit As-Is / To-Be labels and Implementation Matrix |
| Agent gains ambient authority | Capability, execution, and approval separated |
| Receipt mistaken for outcome | Independent target read-back |
| Duplicate owner stores | Registry of canonical owners and writers |
| Overbroad private publication | Public/private component registry and pre-publication scans |
| Fragile long-running work | Persistent state, idempotency, checkpoints and recovery |
| Model/vendor lock-in | Replaceable model and capability interfaces |
| Unbounded memory | Typed memory, provenance, invalidation and retention |
| DSH treated as a security sandbox | Separate OS-level isolation requirement |

## 20. Open decisions

The V2.0 task brief refers to master-plan decisions `D-01` through `D-18`.
The original PDF was not available during this synchronization, so their exact
titles and content cannot be independently transcribed.

Until the source is supplied:

- every `D-01` to `D-18` item remains **Unknown / not accepted**;
- recommendations in this file are engineering proposals only;
- no recommendation may be promoted to `Accepted` by editing this Markdown.

Accepted R2/F1 and ownership decisions that affect public architecture are
indexed in [baseline-decisions.md](../decisions/baseline-decisions.md).
Their private source bundles are not redistributed here.

## 21. Open-source ecosystem

Proposed public/private split:

**Public**

- architecture and schemas that contain no personal data;
- reference implementations;
- Adapter/Ability SDK interfaces;
- synthetic examples and conformance tests;
- documentation, screenshots and public release evidence.

**Private**

- personal data and credentials;
- device keys and trust anchors;
- private launch/configuration paths;
- unconverted user content;
- private-source components whose publication is not authorized.

No license change or external marketplace commitment is made by this document.

## 22. Recommended engineering decisions

These remain recommendations:

1. Preserve the multi-repository structure until the user chooses a different
   delivery topology.
2. Treat Personal-OS as the public platform entry and contract surface.
3. Keep Cairn, University OS, Pigeon and Relay as independently owned systems.
4. Make the documentation validator and component registry deterministic before
   adding platform runtime code.
5. Do not begin E1 from a discussion draft; close the source and decision gaps
   first.

## 23. References

- [Repository map](../repository-map.md)
- [Repository and module map](repository-and-module-map.md)
- [Implementation Matrix](../IMPLEMENTATION_MATRIX.md)
- [Roadmap](../ROADMAP.md)
- [Glossary](glossary.md)
- [Plan synchronization](plan-sync.md)
- [Decision index](../decisions/README.md)

## 24. Follow-up deliverables

1. Locate and hash the original Master Architecture PDF.
2. Compare every section and page against this Markdown.
3. Reconcile `D-01` through `D-18` with later R2/F1 decisions.
4. Replace this file only through a reviewable synchronization change.
5. Keep as-is and to-be diagrams separately maintained.
