# Demo Setup

## Requirements

- Node.js 22 or newer;
- npm;
- a Chromium-based browser;
- Git.

## Clone the candidate monorepo

```bash
git clone https://github.com/zheweiwu080623-arch/Personal-OS.git Personal-OS
cd Personal-OS
git switch feat/monorepo-consolidation-2026-12-10
cd apps/cairn
npm install
```

## Isolate data

PowerShell:

```powershell
$env:PLANNER_DATA_DIR = "$PWD\.demo-data"
```

Bash:

```bash
export PLANNER_DATA_DIR="$PWD/.demo-data"
```

The directory is disposable and must not point at a real personal data store.

## Verify before running the UI

```bash
node tests/run-portable.mjs
```

Expected migrated internal result: `149/149` test-file invocations pass. The
public parent baseline `7a8c82d` remains `126/126`; the two counts are distinct.

## Start

```bash
npm start
```

Open `http://127.0.0.1:3210`.
