# ADR-0004: Preserve Missing Master-Plan Source as Unverified

- **Status**: Accepted
- **Date**: 2026-12-09
- **Confidence**: High

## Context

The V2.0 remediation brief identifies a 26-page V1.0 discussion draft dated
2026-11-18, but the PDF was not found during the audit.

## Decision

Create a structured Markdown planning representation only from verified task
text and existing project decisions. Mark source PDF synchronization as
`Needs Review`. Do not fabricate page references, decision text, or a SHA-256.

## Consequences

- The public architecture is useful but incomplete as a source transcription.
- `D-01` through `D-18` remain unknown.
- A later PDF ingestion will produce an explicit diff and review round.
