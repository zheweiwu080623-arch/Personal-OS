# ADR-0005: Canonical Monorepo Direction

- **Status**: Accepted
- **Date**: 2026-12-10
- **Confidence**: High for topology direction; publication remains undecided

## Context

ADR-0003 proposed retaining the multi-repository topology. In the V3.0 user
brief, the user explicitly requested that Personal-OS become the canonical
monorepo containing valid component source while preserving histories and
boundaries.

## Decision

Personal-OS is the canonical engineering direction. Component source is imported
under bounded paths. Original repositories remain available as provenance and
recovery sources.

This decision supersedes ADR-0003's proposed multi-repository default. It does
not authorize public redistribution of private or unlicensed source.

## Consequences

- one engineering entry point;
- subtree/snapshot lineage;
- mixed-language root verification;
- no forced shared database or runtime;
- public Push gated by separate publication approval.
