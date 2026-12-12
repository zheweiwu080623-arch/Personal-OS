# Migration Matrix

| Component | Source path | Target path | History | Current dirty state | Design stage | Source visibility | License | Push gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Personal-OS | `work/public-repos/Personal-OS` | root | preserve the 2-commit public history and preserve `aef5220` as base | clean remediation branch; no file changes | n/a (existing public repo) | Public | MIT | BLOCKED by mixed-component gate |
| Cairn | `cairn` | `apps/cairn` | subtree import from public `7a8c82d`; local `92727a6` is its ancestor | reviewed reconciliation and dirty overlay required; provenance captured | Defined | Public | MIT | BLOCKED by combined monorepo gate |
| University OS | `university-os` | `systems/university-os` | subtree import @ `a83f57d` | overlay required | Defined | Private/local | missing | BLOCKED |
| Pigeon | `pigeon` | `services/pigeon` | subtree import @ `d372fb0` | overlay required | Defined | Private/local | MIT | BLOCKED pending publication decision |
| Agent Relay | `RELAY_MVP` | `services/agent-relay` | subtree import @ `f2e9646` | overlay required | Defined | Private/local | missing | BLOCKED |
| Platform | `personal-os-platform` | `platform/contracts` + `platform/tests` + `platform/tools` | snapshot import; no commit | snapshot + file manifest | Defined | Private/local | missing | BLOCKED |
| F1 Contract Baseline | accepted F1 design package | `platform/f1-baseline` | derived sanitized snapshot; original sealed hashes retained | raw DSH traces excluded; generated manifest required | AcceptedWithFindings | Private/local | missing | BLOCKED |
| Dataset Recorder | `dataset-recorder-mvp` | `tools/dataset-recorder` | snapshot import; no Git | source-only snapshot | Defined | Local-only | missing | BLOCKED |
| UOS Metadata Projection | `uos-metadata-projection-prototype` | `tools/uos-metadata-projection` | snapshot import; no Git | source-only snapshot | Defined | Local-only | missing | BLOCKED |
| CWP | not found; search evidence recorded | none | none | none | Conceptualized | Not Located | none | `Not Located` |

## Migration rules

- File counts are not sufficient evidence.
- Every migrated file must have source path, target path, SHA-256 and lineage.
- Runtime data and credentials are excluded regardless of component visibility.
- Private source may be placed in a private staging clone but not pushed to the
  current public repository.
