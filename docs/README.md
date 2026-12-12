# Documentation Index

Start with the repository [README](../README.md). The documentation describes
the candidate canonical monorepo while keeping As-Is behavior, planned work and
the public/private publication boundary separate.

## Architecture reader

| Document | Purpose |
| --- | --- |
| [Master Architecture Plan](architecture/master-architecture-plan.md) | Structured To-Be planning representation |
| [Plan synchronization](architecture/plan-sync.md) | Source PDF status and unresolved source gaps |
| [Repository Map](repository-map.md) | Component paths, lineage, status and reproducibility |
| [Repository and Module Map](architecture/repository-and-module-map.md) | Repository and runtime relationship diagrams |
| [Implementation Matrix](IMPLEMENTATION_MATRIX.md) | Honest As-Is / To-Be capability state |
| [Roadmap](ROADMAP.md) | E0-E6 and Engineering Loop EL0-EL7 path |
| [Decision records](decisions/README.md) | Accepted, proposed and unresolved architecture decisions |
| [Glossary](architecture/glossary.md) | Shared object and architecture terminology |

## Engineer / developer

| Document | Purpose |
| --- | --- |
| [Current architecture](../ARCHITECTURE.md) | As-Is engineering planes and ownership |
| [Architecture overview](../architecture/overview.md) | Implementation-status diagram |
| [Core modules](core-modules.md) | Responsibility of each actual component |
| [Project status](../project-status.md) | Capability and evidence summary |
| [Setup and local run](setup-and-run.md) | Run the monorepo verification entry and selected components |
| [Verification](verification.md) | Baseline, migrated and CI evidence, including partial states |
| [Demo guide](demo/README.md) | Synthetic scope and three-minute script |
| [Components registry](../components.json) | Machine-readable component snapshot |
| [Components schema](../schemas/public-components.v3.schema.json) | Registry contract |
| [Documentation validator](../scripts/verify-docs.mjs) | Deterministic local/CI checks |

## Governance and safety

| Document | Purpose |
| --- | --- |
| [Publication boundaries](../PUBLIC_BOUNDARIES.md) | Approved, blocked and always-excluded material |
| [Security policy](../SECURITY.md) | Reporting, data handling and dependency boundary |
| [Release safety review](release-safety.md) | Visibility, history, sanitization and dependency gates |
| [Third-party notices](../THIRD_PARTY_NOTICES.md) | Runtime dependency licenses and versions |
| [Contributing](../CONTRIBUTING.md) | Public contribution and evidence rules |
| [Screenshots](../screenshots/README.md) | Synthetic-data screenshot provenance |
