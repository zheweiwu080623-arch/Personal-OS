# Implementation Matrix

Snapshot: **2026-12-10**

## Component map

| Component | Canonical path | Source state | Public distribution |
| --- | --- | --- | --- |
| Cairn | `apps/cairn` | Public lineage plus reviewed dirty overlay | Allowed by component MIT license after final candidate scan |
| University OS | `systems/university-os` | Private Git history plus dirty overlay | Blocked: component license decision required |
| Pigeon | `services/pigeon` | Private Git history plus dirty overlay | Blocked: publication decision required; MIT component |
| Agent Relay | `services/agent-relay` | Private Git history plus dirty overlay | Blocked: component license decision required |
| Personal OS Platform | `platform` | Snapshot of an unborn/local prototype | Blocked: component license decision required |
| Dataset Recorder | `tools/dataset-recorder` | Non-Git snapshot | Blocked: component license decision required |
| UOS Metadata Projection | `tools/uos-metadata-projection` | Non-Git snapshot | Blocked: component license decision required |
| CWP / Collaboration Kernel | Not located | No source found | Not located / not implemented |

Source presence in the candidate monorepo is not public-distribution approval.

## Status model

`Conceptualized`, `Designed`, `Contract Defined`, `Implemented`, `Tested`,
`End-to-End Verified`, and `Publicly Reproducible` are separate stages.
`Partial`, `Prototype`, `Private`, `Blocked`, `Unknown`, and `Deprecated` are
qualifiers, not substitutes for those stages.

## Capability matrix

| Architecture module | Design | Contract | Implementation | Tests | End-to-End | Publicly Reproducible | Qualifier / visibility | Current evidence and gap |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Experience Shell | Designed | Contract Defined | Implemented in Cairn and University OS surfaces | Tested | Not Verified as one shell | Cairn subset reproducible; full shell not | Partial / mixed public-private | Cairn UI/API tests and private UOS slices; no unified navigation |
| Identity / Principal | Designed | Contract Defined | Not Implemented as a unified service | Component-level tests exist | Not Verified | Not Reproducible | Partial / Private | R2/F1 contract plus local permission paths |
| Project / Workspace | Designed | Contract Defined | Implemented in owner-local UOS/Cairn slices | Tested privately | Not Verified across owners | Not Reproducible | Partial / Private | Need one typed Platform/Workspace mapping |
| Task / Workflow | Designed | Contract Defined | Implemented in Cairn/UOS; Relay workflow prototype | Tested | Not Verified as a unified runtime | Cairn subset reproducible; rest not | Partial / Prototype | Need common run state and recovery |
| Agent Profile / Instance / Run | Designed | Contract Defined | Implemented in prototype scope | Tested privately | Not Verified | Not Reproducible | Prototype / Private | Relay and UOS sessions lack one registry |
| Ability Registry / Manifest | Designed | Contract Defined | Implemented in Cairn; proposed Platform registry not implemented | Tested | Not Verified across runtimes | Cairn subset reproducible; platform not | Partial / Private | Need common manifest and compatibility gate |
| Context / Memory | Designed | Contract Defined | Implemented privately | Tested privately | Not Verified | Not Reproducible | Private | Need public governance/evaluation contract |
| Event / State / Provenance | Designed | Contract Defined | Implemented in UOS; Recorder/Projection prototypes | Tested | Not Verified across components | Local-only prototypes not reproducible | Partial / Private + Local-only | Need shared event IDs and projection contract |
| Artifact / Revision / Proposal | Designed | Contract Defined | Implemented in component-local records/Git references | Tested in slices | Not Verified end-to-end | Not Reproducible end-to-end | Partial | Need external-editor Adapter contract |
| Policy / Permission / Approval | Designed | Contract Defined | Local approval paths implemented; unified F1 implementation not authorized | Tested at component scope | Not Verified | Not Reproducible | Partial / Private | Exact-action chain remains design |
| Observability / Evaluation | Designed | Contract Defined | Implemented in local logs/Relay/Recorder scope | Tested | Not Verified across components | Not Reproducible | Partial / Private + Local-only | Need common correlation schema |
| Checkpoint / Recovery / Retry | Designed | Contract Defined | Implemented in component-local runners | Tested | Not Verified across components | Not Reproducible | Partial / Prototype | Need cross-component resume proof |
| Cross-device / External Adapter | Designed | Contract Defined | Implemented in UOS tablet and Cairn connector slices | Tested | Not Verified end-to-end | Cairn subset reproducible; private paths not | Partial | Need pairing, revocation and safe public examples |
| Collaboration Kernel | Conceptualized | Not Defined | Not Implemented | Not Run | Not Verified | Not Reproducible | Unknown | CWP repository/interface was not located |

Every row now includes an explicit implementation stage plus a qualifier where
needed. `Partial`, `Prototype`, `Private`, `Local-only`, `Blocked` and `Unknown`
never replace the stage value.

## Overall status

Personal OS is a **multi-component engineering prototype collected into one
candidate source tree**, not a deployed unified platform. The strongest verified
public artifact is Cairn. The strongest private state/evidence implementation is
University OS. Relay provides an engineering reviewer loop prototype, but E1/E2
have not started as a unified runtime. The GitHub repository remains under a
publication gate until licenses, visibility and the final candidate scan are
resolved.
