# Repository and Module Map

This document separates repository ownership, runtime interaction and planned
integration.

## Repository Relationship Map

```mermaid
flowchart TB
  Public["Public GitHub repositories"]
  Private["Private local repositories"]
  Local["Local-only prototypes"]
  Missing["Unverified sources"]

  Public --> POS["Personal-OS"]
  Public --> Cairn["Cairn"]
  Private --> UOS["University OS"]
  Private --> Pigeon["Pigeon"]
  Private --> Relay["Agent Relay"]
  Private --> Platform["Platform contracts"]
  Local --> Recorder["Dataset Recorder"]
  Local --> Projection["UOS Metadata Projection"]
  Missing --> CWP["CWP / Collaboration Kernel"]

  POS -. imports public lineage .-> Cairn
  POS -. imports private source; Push blocked .-> UOS
  POS -. imports private source; Push blocked .-> Pigeon
  POS -. imports private source; Push blocked .-> Relay
  POS -. imports local prototype; Push blocked .-> Platform
```

## Runtime Interaction Map

```mermaid
flowchart LR
  Source["External sources"] --> Cairn["Cairn"]
  Cairn -->|normalized external state| UI["Local UI / API / MCP"]
  Cairn -->|fixed bounded bridge| UOS["University OS"]
  UOS -->|read-only context| Agent["Agent / Codex"]
  Agent -->|proposal| UOS
  UOS -. planned approved command .-> Executor["Target-system Executor"]
  Executor -. planned receipt .-> UOS
  UOS -. planned independent read-back .-> Verify["Verification"]
  Pigeon["Pigeon"] -->|transport facts| Cairn
  Relay["Agent Relay"] -->|development receipt| Platform["Portfolio evidence"]
  Platform -. planned capability routing .-> Agent
  CWP["CWP"] -. planned collaboration .-> UOS
```

## Actual call types

| Edge | Type | Current state |
| --- | --- | --- |
| Cairn → University OS | local CLI/HTTP read bridges for selected views | implemented, component-specific |
| Cairn → Pigeon | local mail/drop and result lookup paths | implemented prototype |
| Agent → University OS | bounded read context / controlled operation | partial |
| University OS → target executor | permission-gated local tools | partial |
| Executor → University OS evidence | receipt ingestion path | component-specific |
| Relay → Codex → tests → DSH | isolated development workflow | prototype |
| Platform → runtime | platform capability routing | planned only |
| CWP → kernel | collaboration API | unknown |

## Diagram legend

- Solid edge: implemented, exercised component-specific path.
- Dashed edge: documentation, planned, partial, prototype, or development-time
  relationship as named by the label.
- Source import into the candidate monorepo does not grant public redistribution
  authority. The current remote is Public and the push gate is `Blocked`.
- The complete approval → execution → receipt → independent verification chain
  is planned; no solid edge may be used to imply that it is end-to-end verified.

## Planned integration

- common module/capability registry;
- common invocation and result envelope;
- policy-constrained capability router;
- independent verification coordinator;
- cross-device session and artifact reference model;
- collaboration kernel;
- public end-to-end scenario.

No planned edge may be drawn as a solid implemented path.
