# Personal OS

**A local-first personal AI infrastructure prototype that separates external
information, personal state, agent reasoning, evidence, and authorized action.**

![Cairn Today overview](screenshots/01-today-overview.png)

This repository is the public engineering portfolio and documentation surface
for the project. The working Cairn source is available separately; personal
state, credentials, runtime databases, and machine-specific execution adapters
remain private.

Portfolio snapshot: **30 November 2026**

## Why this project exists

Most personal assistants collapse external facts, personal context, memory,
plans, tool calls, and completed actions into one opaque conversation or
database. Personal OS instead makes the boundaries explicit:

```text
external world -> Cairn -> bounded context -> Agent proposal
                                      -> user approval
                                      -> authorized execution
                                      -> receipt -> independent evidence
```

The design target is a system that can help with real work without silently
owning the user's goals, inventing completion, or treating a tool response as
proof that a real-world outcome happened.

## What is working now

| Area | Status | Public evidence |
| --- | --- | --- |
| Cairn local web application | **Implemented** | Runnable source, live UI, local API and SQLite store |
| Tasks, calendar, notifications and weekly schedule | **Implemented** | Real browser screenshots and route tests |
| External source ingestion | **Partially Implemented** | Canvas, IMAP email, arXiv, RSS, ICS, JSON APIs and local files; OAuth-only sources are still planned |
| Module and capability runtime | **Implemented** | Manifest-driven modules, capability execution and bounded file/notification actions |
| Learning workspace | **Implemented as a local product slice** | Projects, units, sessions, evidence, course portfolio and versioned handbooks |
| Research workspace | **Implemented for setup and run governance** | Literature, questions, protocol/run gates and empty-result discipline |
| University OS state and evidence plane | **Implemented privately, documented publicly** | The source tree is not redistributed in this repository |
| Read-only agent interface | **Partially Implemented** | Local contracts and adapters exist; broad third-party client compatibility is not claimed |
| Authorized external execution | **Prototype** | Pigeon paths exist in the private workspace; they are not part of this public edition |
| Fully autonomous operation | **Planned / not claimed** | Consequential actions still require explicit authority |

See [project-status.md](project-status.md) for the detailed status and
[docs/verification.md](docs/verification.md) for exact commands and results.

## Explore the engineering evidence

- [Architecture and ownership](ARCHITECTURE.md)
- [Architecture diagram](architecture/overview.md)
- [Core modules](docs/core-modules.md)
- [Interface screenshots](screenshots/README.md)
- [Setup and local run](docs/setup-and-run.md)
- [Verification results](docs/verification.md)
- [Release safety review](docs/release-safety.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Run the public Cairn implementation

This repository itself is documentation-only and has no build or test script.
To inspect the public Cairn application:

```bash
git clone https://github.com/zheweiwu080623-arch/Cairn.git cairn
cd cairn
npm install
npm start
```

Open `http://localhost:3210`. Node.js 22 or newer is required.

For a disposable local demo, point the data directory somewhere isolated:

```powershell
$env:PLANNER_DATA_DIR = "$PWD\.demo-data"
npm start
```

The public edition does not include University OS source, private execution
adapters, or the data needed to reproduce the full personal workflow.

## Important limitations

- The project is a working local prototype, not a hosted or multi-user service.
- Some UI panels expose `PARTIAL` or unavailable states when a local companion
  service is missing; these states are intentional rather than hidden.
- The Research Workspace can prepare literature, protocols and immutable run
  manifests, but no LongMemEval benchmark was executed for this portfolio.
- OAuth-only sources, OCR for unreadable PDFs, cloud databases, and fully
  automatic end-to-end scheduling are not implemented.
- The current dependency audit reports one moderate DOMPurify vulnerability
  (with multiple upstream advisories) and one low KaTeX vulnerability in the
  linked Cairn working tree. See
  [docs/verification.md](docs/verification.md) for versions and status.

## Public/private boundary

This repository must not contain personal goals, schedules, mail, observations,
credentials, cookies, private keys, runtime databases, logs, or local absolute
paths. The screenshots use isolated demonstration data and were captured from a
running local build. See [PUBLIC_BOUNDARIES.md](PUBLIC_BOUNDARIES.md) and
[SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).
