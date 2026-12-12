# Repository Map

Snapshot: **2026-12-10**. This map records actual Git and monorepo evidence.
`Repository Not Located` is a valid result and must not be replaced with an
invented URL.

| Project | Repository | Visibility | Version / commit | Entry point | Responsibility | Verification |
| --- | --- | --- | --- | --- | --- | --- |
| Personal-OS | `https://github.com/zheweiwu080623-arch/Personal-OS` | Public repository; Push blocked | candidate canonical migration branch | root | platform entry and source integration | documentation and root verification |
| Cairn | history imported from public Git | Public source | `1.2.0` / `Vol.2.6`; public `7a8c82d` lineage | `apps/cairn` | external information and local work surfaces | `apps/cairn/tests/run-portable.mjs` |
| University OS | private history imported | Private | `a83f57d` lineage + dirty overlay | `systems/university-os` | personal state, evidence, approvals and context | `systems/university-os/tests` |
| Pigeon | private history imported | Private | `d372fb0` lineage + dirty overlay | `services/pigeon` | communication and execution transport prototype | `services/pigeon/tests` |
| Agent Relay | private history imported | Private | `f2e9646` lineage + dirty overlay | `services/agent-relay` | Codex/test/DSH/Git engineering loop prototype | `services/agent-relay/tests` |
| Personal OS Platform | private snapshot | Private | no original commit | `platform/` + `platform/f1-baseline` | contracts and acceptance harness | `platform/tests/run_acceptance.py` |
| Dataset Recorder | local snapshot | Local-only prototype | `0.1.1` | `tools/dataset-recorder` | synthetic event capture and provenance | component tests |
| UOS Metadata Projection | local snapshot | Local-only prototype | `0.1.1+owner-projection.1` | `tools/uos-metadata-projection` | owner-side allowlist projection | component tests |
| CWP / Collaboration Kernel | `Unverified / Repository Not Located` | Unknown | Unknown | Unknown | proposed collaboration kernel | N/A |
| Provenance work | split across Recorder and UOS prototypes | Local-only | see Recorder / Projection | see those entries | provenance and source-boundary experiments | 44 + 40 local tests |

## Repository relationships

```mermaid
flowchart LR
  POS["Personal-OS monorepo"] --> Cairn["Cairn<br/>apps/cairn"]
  POS --> UOS["University OS<br/>systems/university-os"]
  POS --> Pigeon["Pigeon<br/>services/pigeon"]
  POS --> Relay["Agent Relay<br/>services/agent-relay"]
  POS --> Platform["Platform<br/>platform/"]
  POS --> Recorder["Dataset Recorder<br/>tools/dataset-recorder"]
  POS --> Projection["UOS Projection<br/>tools/uos-metadata-projection"]
  Cairn -->|fixed bounded bridge| UOS
  UOS -->|evidence and context contracts| Cairn
  Pigeon -->|delivery/source facts| Cairn
  Relay -.->|development receipt| POS
  CWP["CWP<br/>not located"] -. planned integration .-> Platform
```

Solid runtime edges require an implemented interface. Dashed edges are
documentation, publication, planning, or development-time relationships.

## Public verification boundary

The canonical worktree contains the audited source snapshots, but the combined
repository Push gate is blocked. Source presence is not public redistribution
approval.

The absence of a public repository does not make a private component fictional,
and the presence of a design document does not make it implemented.

See [repository-and-module-map.md](architecture/repository-and-module-map.md)
for component responsibilities and runtime boundaries.
