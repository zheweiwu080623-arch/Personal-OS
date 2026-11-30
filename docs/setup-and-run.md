# Setup and Local Run

## What this repository runs

This repository contains documentation and screenshots only. It has no
`package.json`, build step, or executable application.

The public Cairn implementation is available at:

<https://github.com/zheweiwu080623-arch/Cairn>

## Prerequisites

- Node.js 22 or newer;
- npm;
- a current Chromium-based browser;
- optional: a local University OS checkout for the read-only integration.

## Start Cairn

```bash
git clone https://github.com/zheweiwu080623-arch/Cairn.git cairn
cd cairn
npm install
npm start
```

Open <http://localhost:3210>.

To avoid reading or writing an existing personal data directory, use an
isolated demo location.

PowerShell:

```powershell
$env:PLANNER_DATA_DIR = "$PWD\.demo-data"
npm start
```

Bash:

```bash
PLANNER_DATA_DIR="$PWD/.demo-data" npm start
```

The first launch creates a local SQLite database and presents onboarding.
Credentials are optional for the empty local interface.

## Verify Cairn

The public Cairn repository uses a portable test entry point:

```bash
node tests/run-portable.mjs
```

The verified snapshot passed `149/149` tests on Node.js `24.20.0`.

## University OS integration

University OS is a private source tree in this edition. To run the full
cross-system workflow, a separate local checkout and its documented read-only
adapter configuration are required. This repository intentionally does not
include credentials, machine paths, runtime data, or private launch scripts.

## Screenshot conditions

The four published screenshots were captured on 30 November 2026 from a real
local Cairn build using an isolated data directory. The dataset was synthetic,
the Codex home and University OS stores were isolated, and the local wallpaper
was disabled. No live personal database was used.
