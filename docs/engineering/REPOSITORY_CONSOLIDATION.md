# Repository Consolidation

> Status: planned; public Push blocked

## Direction

Personal-OS is the requested canonical monorepo direction. Component histories
are imported into bounded paths and current dirty source is preserved as an
explicit overlay.

## Consolidation map

| Original authority | Monorepo path | History mechanism |
| --- | --- | --- |
| Personal-OS public documentation | root | existing Git history |
| Cairn | `apps/cairn` | subtree history + dirty overlay |
| University OS | `systems/university-os` | subtree history + dirty overlay |
| Pigeon | `services/pigeon` | subtree history + dirty overlay |
| Agent Relay | `services/agent-relay` | subtree history + dirty overlay |
| Platform | `platform` | snapshot import |
| Dataset Recorder | `tools/dataset-recorder` | snapshot import |
| UOS Metadata Projection | `tools/uos-metadata-projection` | snapshot import |
| CWP | none | not located |

## Ownership

The monorepo changes source location, not data authority. Cairn, University OS,
Pigeon and Agent Relay keep their existing logical ownership and test boundaries.
No shared database or universal runtime is introduced.

## Publication

The current GitHub target is Public. Unlicensed/private component source blocks
the combined branch Push. Original repositories remain preserved.
