# ADR-0003: Preserve Multi-Repository Structure

- **Status**: Superseded by ADR-0005
- **Date**: 2026-12-09
- **Confidence**: Medium

## Context

The current system consists of independent Git repositories, projects without
remotes, and local prototypes. Merging or restructuring repositories is a
user-controlled architecture and publication decision.

## Decision proposed

Use Personal-OS as the public platform entry and repository map while retaining
independent ownership and release boundaries for Cairn, University OS, Pigeon,
Agent Relay and private prototypes.

## Alternatives

1. Root-level platform repository using submodules or a pinned manifest.
2. Merge public source into one repository.
3. Keep only `personal-os-platform` as the public delivery surface.

## Consequence

This proposal cannot be treated as accepted. GitHub push, merge or release
workflow requires explicit user approval.
