# Architecture Overview

This is an implementation-status diagram, not a roadmap treated as delivered
software. Solid edges indicate the primary working path. Dashed or dotted nodes
are explicitly partial, prototype, or planned.

```mermaid
flowchart LR
    User["User<br/>final authority"]

    subgraph Cairn["Cairn - external information plane"]
        UI["Local web UI<br/>Implemented"]
        API["Local API + SQLite<br/>Implemented"]
        Connectors["Connector layer<br/>Partially Implemented<br/>Canvas / IMAP / arXiv / RSS / ICS / JSON / files"]
        Runtime["Module + capability runtime<br/>Implemented"]
    end

    subgraph UOS["University OS - personal state plane"]
        State["Goals, context, tasks, briefings<br/>Implemented privately"]
        Learning["Learning workspace<br/>Implemented local slice"]
        Research["Research governance<br/>Implemented"]
        Evidence["Evidence and receipts<br/>Implemented privately"]
        Experiment["Benchmark execution<br/>Planned"]
    end

    Agent["Agent reasoning<br/>Partially Implemented<br/>bounded context + proposals"]
    Pigeon["Pigeon execution<br/>Prototype"]
    External["External services and devices"]
    Autonomous["Fully autonomous end-to-end action<br/>Planned / not claimed"]

    User --> UI
    UI --> API
    API --> Connectors
    API --> Runtime
    Connectors --> External
    API --> Agent
    State --> Agent
    Learning --> Agent
    Research --> Agent
    Agent --> User
    User --> Pigeon
    Pigeon --> External
    External --> Pigeon
    Pigeon --> Evidence
    Evidence --> State
    Research -.-> Experiment
    Agent -.-> Autonomous
    Autonomous -.-> Pigeon

    classDef implemented fill:#dff3e4,stroke:#176b35,color:#102018
    classDef partial fill:#fff0c7,stroke:#8a6200,color:#241b05
    classDef prototype fill:#ffe0dc,stroke:#9b3c31,color:#29110f
    classDef planned fill:#e7e9ee,stroke:#626977,stroke-dasharray:5 4,color:#1d2026
    classDef user fill:#dce9ff,stroke:#265c9c,color:#101a2b

    class UI,API,Runtime,State,Learning,Research,Evidence implemented
    class Connectors,Agent partial
    class Pigeon prototype
    class Experiment,Autonomous planned
    class User user
```

## What the diagram deliberately separates

1. Cairn owns what happened outside the user.
2. University OS owns what the user's current state and evidence say.
3. The Agent owns reasoning and proposals, not canonical data.
4. Execution returns a receipt; independently verified evidence remains a
   separate object.

## Current implementation notes

- The UI, local API, module runtime, schedule/task surfaces and test suite are
  runnable from the public Cairn source.
- University OS is a private source tree in this edition. Its public
  documentation describes working local slices but does not distribute source.
- Research setup, literature records, protocol gates and run manifests are
  implemented. A real benchmark run remains planned and approval-gated.
- Pigeon has execution and receipt contracts, but it is still a prototype and is
  not part of the public repository's runtime.

For exact test evidence, see [../docs/verification.md](../docs/verification.md).
