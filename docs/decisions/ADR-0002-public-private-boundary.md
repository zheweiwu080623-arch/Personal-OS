# ADR-0002: Public Documentation and Private Source Boundary

- **Status**: Accepted
- **Date**: 2026-12-09
- **Confidence**: High

## Context

Personal OS documents private state, execution adapters and credentials while
also providing a public engineering portfolio.

## Decision

Public repositories may contain:

- architecture, schemas and contract descriptions;
- public source and tests;
- synthetic examples;
- reviewed screenshots and redacted evidence summaries.

Public repositories must not contain:

- personal data or private runtime records;
- credentials, cookies or device keys;
- private source unless publication is explicitly approved;
- machine-specific paths or launch configuration.

Private components may be described through responsibility, interface and
verification boundary, without inventing a public repository.

## Consequences

Some tests are locally verified rather than publicly reproducible. All public
status statements must distinguish these categories.
