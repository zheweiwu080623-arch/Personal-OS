# ADR-0001: Separate As-Is and To-Be Architecture

- **Status**: Accepted
- **Date**: 2026-12-09
- **Confidence**: High

## Context

The pre-remediation public documentation used a four-plane engineering view.
The current As-Is document uses a six-row component/owner view. The newer
planning material uses seven logical layers, three system planes, and four data
domains. They answer different questions.

## Decision

Maintain explicit As-Is and To-Be views:

- As-Is describes code, interfaces, data stores and tests that exist now.
- To-Be describes the long-term logical architecture and planned integration.

Every mapping must identify whether an edge is implemented, partial, prototype,
planned or unknown.

## Consequences

- Architecture diagrams cannot silently mix target boxes with shipped runtime.
- Public readers can understand both the vision and the current prototype.
- More than one diagram must be maintained.

## Revisit

Revisit only if one canonical representation can preserve both current and target
state without losing implementation evidence.
