# Project Status

Snapshot date: **30 November 2026**

Status describes what is actually present in the current working implementation,
not the intended end-state. Public documentation alone does not make a feature
`Implemented`.

## Status definitions

| Status | Meaning |
| --- | --- |
| **Implemented** | A usable path exists and has been exercised by tests or a real local run |
| **Partially Implemented** | A meaningful subset exists, with explicit missing sources, workflows, or compatibility |
| **Prototype** | Contracts or a narrow workflow exist, but the component is not production-general |
| **Planned** | Design intent only; no deployed or reproducible path is claimed |

## Current capability matrix

| Capability | Status | Evidence and boundary |
| --- | --- | --- |
| Cairn local server and web UI | Implemented | Live `GET /api/health`; portable suite `149/149` |
| Tasks, calendar, notifications and weekly schedule | Implemented | Browser screenshots and route tests |
| Canvas and IMAP ingestion | Implemented for configured accounts | Source-specific behavior requires user credentials and network access |
| arXiv, RSS/Atom, ICS, JSON API and local-file ingestion | Implemented | Tested connector paths in public Cairn source |
| OAuth-only source onboarding | Planned | Not included in the verified connector set |
| Module registry and capability runtime | Implemented | Manifest discovery, bounded execution and permission checks |
| Today attention and briefing UI | Partially Implemented | UI renders working data and explicit degraded/partial states; complete ranking depends on available local services |
| Learning Workspace | Implemented as a local product slice | Projects, units, sessions, evidence, course lifecycle, teaching/evaluation and handbook versions |
| Research Workspace | Implemented for literature, questions, protocols and run governance | Run registry and approval gates exist; no benchmark execution is claimed |
| LongMemEval retrieval benchmark | Planned | Dataset approval and run approval are still separate user decisions |
| University OS state/evidence plane | Implemented privately | Source is not distributed in this public repository |
| Read-only agent context and proposal boundary | Partially Implemented | Local contract/adapter path exists; broad third-party compatibility is not claimed |
| Pigeon communication/execution | Prototype | Receipt, retry and redaction semantics tested; environment adapters remain private |
| Fully autonomous consequential action | Planned / not claimed | The system requires explicit authority and evidence |
| Hosted multi-user service | Not offered | Personal OS is a local-first system |

## Verification summary

- Cairn portable tests: **149/149 PASS**.
- University OS tests: **825 tests, 0 failures, 0 errors** after clearing an
  invalid inherited Git test environment.
- Pigeon tests: **23 PASS**.
- Cairn syntax checks: **PASS**.
- Screenshot server health: **PASS**.

Exact commands and caveats are in [docs/verification.md](docs/verification.md).

## Open risks

1. Cairn's dependency audit reports one moderate DOMPurify vulnerability (with
   multiple upstream advisories) and one low KaTeX vulnerability. The versions
   are not part of this documentation repository, but should be upgraded and
   regression-tested before production deployment.
2. University OS source is not publicly reproducible from this repository.
3. OAuth-only integrations and OCR remain incomplete.
4. The current research snapshot demonstrates governance and experiment
   readiness, not empirical results.
5. Pigeon execution remains a prototype and is intentionally outside the public
   runtime surface.
