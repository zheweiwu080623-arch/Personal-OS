# Personal OS Architecture

> **Scope**: As-Is engineering architecture. The To-Be logical architecture is
> in [the Master Architecture Plan](docs/architecture/master-architecture-plan.md).

## Current engineering structure

Personal OS currently exists as multiple independently owned components:

| Plane | Current owner | Actual implementation |
| --- | --- | --- |
| External information | Cairn | public local web app, HTTP API, MCP surface, connectors, modules, capabilities, SQLite |
| Personal state and evidence | University OS | private JSON/JSONL state, evidence, observations, Learning, Research and bounded context |
| Agent reasoning | Codex / other Agent runtimes | reads bounded context and creates plans/proposals; no canonical data ownership |
| Authorized execution | Pigeon and target-specific executors | prototype communication and narrow execution paths; receipts remain component-local |
| Engineering iteration | Agent Relay + Codex + DSH | isolated worktree, implementation, tests, review bundle and receipt |
| Contracts | Personal OS Platform | schemas, fixtures and acceptance harness; no runtime |

The candidate canonical monorepo contains Cairn at `apps/cairn`, University OS at
`systems/university-os`, Pigeon at `services/pigeon`, Agent Relay at
`services/agent-relay`, Platform contracts under `platform/`, and the two local
prototypes under `tools/`. Data ownership remains component-specific. Source
co-location does not change ownership and does not grant public redistribution
authority; the current Public remote remains push-blocked.

## Actual implemented data flow

```text
External source
  -> Cairn connector
  -> normalized local record
  -> Cairn UI / local API / bounded capability
  -> University OS read-only context projection
  -> Agent proposal
  -> user decision when authority is required
```

The stricter reverse direction is the target contract:

```text
ActionProposal
  -> exact policy / approval binding
  -> ExecutionCommand
  -> target-system Executor
  -> ExecutionReceipt
  -> independent target read-back
  -> Evidence / Verification
```

The first half is partially implemented across component-specific paths. The
full reverse chain is not implemented as one deployed Personal OS runtime.

## Actual component graph

See [Repository and Module Map](docs/architecture/repository-and-module-map.md)
for the public/private graph and supported edge types.

```mermaid
flowchart LR
    Source["External sources"] --> Cairn["Cairn"]
    Cairn --> UI["Cairn UI / API / MCP"]
    Cairn -->|fixed read bridge| UOS["University OS<br/>private"]
    UOS --> Agent["Agent bounded context"]
    Agent --> Proposal["Proposal"]
    Proposal --> Approval["Policy / user approval"]
    Approval -. planned common runtime .-> Executor["Target Executor"]
    Executor -. receipt .-> Verify["Independent verification"]
    Pigeon["Pigeon<br/>prototype"] --> Facts["Transport facts"]
    Facts --> Cairn
```

## Ownership matrix

| Data | Canonical owner | Agent access | Current state |
| --- | --- | --- | --- |
| External source content | Cairn | Read | Implemented subset |
| External tasks / raw signals | Cairn | Read and propose | Implemented subset |
| User goals and personal context | University OS / user-confirmed state | Bounded read, propose changes | Private implementation |
| Planning tasks | University OS | Bounded read / controlled write | Private implementation |
| Learning and research records | University OS | Bounded read / controlled writes | Private product slices |
| Evidence and observations | University OS | Append or propose through controlled contracts | Private implementation |
| Action proposal | Agent or workflow | Create and explain | Partial |
| Approval and transaction authority | University OS transaction domain | No direct Agent authority | F1 design accepted, implementation not authorized |
| Execution receipt | Data-owning Executor | Import as evidence input | Component-specific |
| Credentials | User-controlled secret store | Never in prompts | Local convergence pending |

The same canonical object must not have two independent writers. Cross-system
reads preserve source, time, freshness and provenance.

## Invariants

- `Capability != Implementation`
- `ActionProposal != Approval`
- `Approval != Execution`
- `ExecutionReceipt != Evidence`
- `Evidence != FACT`
- An unavailable source is not empty.
- Partial synchronization remains partial and names the failed source.
- Unknown data remains unknown.
- A planned experiment is not a completed experiment.
- Registration does not grant trust or execution authority.

## Compatibility snapshot

- Cairn: `1.2.0` / `Vol.2.6`; Node.js 22 or newer.
- Public Cairn commit verified in this snapshot:
  `7a8c82dfc3749b6fd4061091fdfff3290e256782`.
- University OS local verification environment: Python `3.14.7`.
- Personal-OS repository: mixed-language monorepo with documentation and
  component verification CI.
- University OS, Pigeon, Relay, Platform and local prototypes each retain their
  own runtime and data ownership boundaries.

## Failure and representation rules

Cairn, University OS and future platform views must distinguish:

- fresh, stale, unavailable, offline, disabled, error and unknown;
- implemented, partial, prototype, planned and blocked;
- proposal, approval, execution, receipt, evidence and fact;
- public source, private source, local-only prototype and not located.

## Historical documents

Old release notes and design snapshots remain for traceability. They do not
override the current [Implementation Matrix](docs/IMPLEMENTATION_MATRIX.md) or
the accepted R2/F1 decision boundary.
