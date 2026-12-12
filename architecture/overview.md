# Architecture Overview

This is the **As-Is** engineering diagram. Solid lines represent implemented
component-specific paths. Dashed lines are partial, prototype or planned. The
long-term target architecture is documented separately.

```mermaid
flowchart LR
    User["User<br/>final authority"]

    subgraph CairnBox["Cairn - external information"]
        UI["Local web UI<br/>tested"]
        API["Local HTTP / MCP / SQLite<br/>tested"]
        Connectors["Connector layer<br/>implemented subset"]
        Runtime["Modules + capabilities<br/>implemented"]
    end

    subgraph UOSBox["University OS - personal state"]
        State["Goals / context / planning tasks<br/>private"]
        Learning["Learning slice<br/>private"]
        Research["Research governance<br/>private"]
        Evidence["Evidence / observations<br/>private"]
        Approval["Approval / transaction authority<br/>design accepted; runtime incomplete"]
    end

    Agent["Agent reasoning<br/>bounded context + proposals"]
    Pigeon["Pigeon<br/>communication prototype"]
    Relay["Agent Relay<br/>engineering-loop prototype"]
    Platform["Platform contracts<br/>no runtime"]
    Executor["Target Executor<br/>component-specific"]
    Verification["Independent verification<br/>partial / planned"]

    User --> UI
    UI --> API
    API --> Connectors
    API --> Runtime
    API -->|fixed bridge| State
    API -->|fixed bridge| Learning
    API -->|fixed bridge| Research
    State --> Agent
    Learning --> Agent
    Research --> Agent
    Agent --> User
    Evidence --> Agent
    Agent -. proposal .-> Approval
    Approval -. authorized command .-> Executor
    Executor -. receipt .-> Verification
    Verification -. independent result .-> Evidence
    Pigeon -->|transport facts| API
    Platform -. planned router/registry .-> Agent
    Relay -. development receipt .-> Platform

    classDef implemented fill:#dff3e4,stroke:#176b35,color:#102018
    classDef partial fill:#fff0c7,stroke:#8a6200,color:#241b05
    classDef prototype fill:#ffe0dc,stroke:#9b3c31,color:#29110f
    classDef planned fill:#e7e9ee,stroke:#626977,stroke-dasharray:5 4,color:#1d2026
    classDef user fill:#dce9ff,stroke:#265c9c,color:#101a2b

    class UI,API,Runtime implemented
    class Connectors,State,Learning,Research,Evidence,Agent,Verification partial
    class Pigeon,Relay,Executor prototype
    class Platform planned
    class User user
```

## Deliberate separation

1. Cairn owns external information and local operational surfaces.
2. University OS owns personal state and evidence in the private implementation.
3. The Agent owns reasoning and proposals, not canonical data.
4. Approval authority and execution are separate.
5. An executor receipt is not independently verified evidence.
6. Platform contracts do not become a runtime merely because schemas exist.

## Further reading

- [Repository and module relationships](../docs/architecture/repository-and-module-map.md)
- [Target architecture](../docs/architecture/master-architecture-plan.md)
- [Implementation Matrix](../docs/IMPLEMENTATION_MATRIX.md)
- [Verification](../docs/verification.md)
