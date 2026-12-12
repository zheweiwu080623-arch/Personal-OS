# Project Status

Snapshot date: **2026-12-10**

Status describes actual implementation, tests and public reproducibility. A
design document or a module name alone does not make a feature `Implemented`.

## Status definitions

This page uses the same stage vocabulary as the
[Implementation Matrix](docs/IMPLEMENTATION_MATRIX.md):

`Conceptualized`, `Designed`, `Contract Defined`, `Implemented`, `Tested`,
`End-to-End Verified`, and `Publicly Reproducible`.

`Partial`, `Prototype`, `Private`, `Local-only`, `Blocked`, `Unknown`,
`Deprecated`, and `Planned` are qualifiers. A qualifier never replaces a stage.

## Current capability matrix

| Capability | Design | Contract | Implementation | Tests | Publicly Reproducible | Qualifier / boundary |
| --- | --- | --- | --- | --- | --- | --- |
| Cairn local server and web UI | Designed | Contract Defined | Implemented | Tested | Public baseline reproducible | Public `7a8c82d`: 126/126; internal candidate overlay: 149/149, not yet public |
| Cairn connectors and capability runtime | Designed | Contract Defined | Implemented | Tested | Partial / public subset | Public baseline subset only; internal connector additions are candidate-only |
| Tasks, calendar, notifications and schedule | Designed | Contract Defined | Implemented | Tested | Partial / public subset | Public baseline product surface only |
| Today attention / briefing | Designed | Contract Defined | Implemented | Tested | Partial / public subset | Public baseline ranking and degraded states only |
| Learning workspace | Designed | Contract Defined | Implemented | Tested | Not Reproducible | private source in `systems/university-os` |
| Research workspace | Designed | Contract Defined | Implemented | Tested | Not Reproducible | private source in `systems/university-os` |
| LongMemEval benchmark execution | Designed | Contract Defined | Not Implemented | Not Run | Not Reproducible | Planned |
| University OS state/evidence plane | Designed | Contract Defined | Implemented | Tested | Not Reproducible | `systems/university-os` / Private |
| Read-only Agent context/proposals | Designed | Contract Defined | Implemented | Tested | Not Reproducible | Partial / Private source |
| Unified approval and transaction chain | Designed | Contract Defined | Not Implemented as unified runtime | Component tests only | Not Reproducible | Design accepted; F1 implementation unauthorized |
| Pigeon communication/execution | Designed | Contract Defined | Implemented | Tested | Not Reproducible | `services/pigeon` / Private prototype |
| Agent Relay engineering loop | Designed | Contract Defined | Implemented | Tested | Not Reproducible | `services/agent-relay` / Private prototype |
| Platform contract harness | Designed | Contract Defined | Implemented harness only | Partial | Not Reproducible | `platform/`; 33 fixtures + 4/4 exit codes; F1 full validator NOT RUN |
| F1 contract baseline | Accepted with findings | Contract Defined | Not Applicable | Derived package Validated; runtime NOT RUN | Not Reproducible | Contract/design artifacts only; no implementation authorization |
| Dataset Recorder | Designed | Contract Defined | Implemented | Tested | Not Reproducible | `tools/dataset-recorder` / Local-only |
| UOS Metadata Projection | Designed | Contract Defined | Implemented | Tested | Not Reproducible | `tools/uos-metadata-projection` / Local-only |
| CWP / Collaboration Kernel | Conceptualized | Not Defined | Not Implemented | Not Run | Not Reproducible | Unknown / repository not located |
| Fully autonomous consequential action | Conceptualized | Not Defined | Not Implemented | Not Run | Not Reproducible | Planned / not claimed |
| Hosted multi-user service | Conceptualized | Not Defined | Not Implemented | Not Run | Not Reproducible | Not offered |

## Verification summary

- Public Cairn `v1.2.0` / `7a8c82d`: **126/126** test-file invocations passed
  in a clean worktree.
- GitHub Actions for `7a8c82d`: 9/9 jobs succeeded in the latest CI run.
- Local Cairn `92727a6` with protected worktree changes: **149/149** passed;
  23 additional test-file entries.
- `105` is a stale CI comment, not the executed public list size.
- University OS private: **825 tests**, zero failures and errors.
- Pigeon private: **23 tests**.
- Agent Relay private: **63 tests**.
- Dataset Recorder: **44 tests**.
- UOS Metadata Projection: **40 tests**.

These are test-file or unittest counts. They are not a universal assertion count.
See [Verification](docs/verification.md).

## Open risks

1. The dirty local Cairn working tree reports one high-severity aggregate
   DOMPurify finding and one low KaTeX finding. Public `v1.2.0` does not declare
   these npm dependencies. Upgrade the local worktree in a separate,
   regression-tested code change.
2. Public path scans cannot prove that no personal data exists in private
   components.
3. University OS, Pigeon, Relay, Platform and local prototypes are not publicly
   reproducible.
4. The Master Architecture source PDF is missing; plan sync is `Needs Review`.
5. DSH read-only mode is not an OS-level sandbox.
6. The complete approval → execution → receipt → verification workflow is not
   implemented.
7. The combined repository cannot be pushed to the current Public GitHub target
   until component licenses and publication scope are approved.
