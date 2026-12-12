# Setup and Local Run

## What this repository runs

The candidate Personal-OS tree is a mixed-language monorepo. Cairn is under `apps/cairn`,
University OS under `systems/university-os`, Pigeon and Agent Relay under
`services/`, Platform contracts under `platform/`, and local prototypes under
`tools/`.

## Prerequisites

- Node.js 22 or newer;
- npm;
- Git;
- a current Chromium-based browser.

A Python 3.14 environment is required for the Python components.

## Install and run Cairn

The feature branch is not yet public. Use a reviewed private staging checkout,
or a public checkout only after the publication gate is approved.

```bash
cd apps/cairn
npm install
```

## Verify before starting

```bash
node tests/run-portable.mjs
```

Expected internal verification: `149/149` portable test-file invocations pass.

Public Cairn `7a8c82d` has 126 file entries. The monorepo carries the internal
149-entry suite; the two counts are not interchangeable.

## Use isolated state

PowerShell:

```powershell
$env:PLANNER_DATA_DIR = "$PWD\.demo-data"
npm start
```

Bash:

```bash
PLANNER_DATA_DIR="$PWD/.demo-data" npm start
```

Open <http://127.0.0.1:3210>. The first launch creates a local SQLite database.
Credentials are optional for the empty local interface.

## Validate the monorepo

```bash
./scripts/verify-all.ps1
```

The root runner verifies docs, the v3 component registry, every selected
component, structural integration and current/history privacy scans. Explicit
partial results such as the Platform F1 full-validator state are retained.

## University OS integration

University OS source is under `systems/university-os`. Its runtime data,
credentials and local configuration remain excluded from Git. Public source
distribution remains blocked pending the component-license decision.

## Screenshot conditions

The four published screenshots were captured from a real local Cairn build with
an isolated data directory, synthetic data, an isolated Agent home and the local
wallpaper disabled.
