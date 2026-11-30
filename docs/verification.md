# Verification Snapshot

Verified on **30 November 2026** in the local Personal OS workspace.

## Scope

These checks validate the local working implementation used to produce the
public documentation. They do not prove that every clone, external service, or
private environment adapter behaves identically.

Environment:

- Windows;
- Node.js `24.20.0`;
- npm `11.19.0`;
- Python `3.14.7`;
- Git `2.55.0.windows.5`;
- headless Google Chrome at a `1500x1000` viewport for screenshots.

## Results

| Check | Command | Result |
| --- | --- | --- |
| Cairn portable suite | `node tests/run-portable.mjs` | **PASS: 149/149** |
| University OS suite | `python -X utf8 tests/run_tests.py` | **PASS: 825 tests, 0 failures, 0 errors** |
| Pigeon suite | `python -X utf8 -m unittest discover -s tests -v` | **PASS: 23 tests** |
| Cairn syntax | `node --check server.mjs`, `public/app.js`, `public/viewmodel.js` | **PASS** |
| Live health | `GET /api/health` from the isolated capture server | **PASS: `ok: true`** |
| Screenshot capture | Four views from the isolated live build | **PASS: 4 PNGs generated** |

## University OS test environment note

The first full run produced two failures and one error after Git subprocesses
received a malformed inherited `GIT_CONFIG_VALUE_0` environment variable.
Clearing `GIT_CONFIG_*` only for the test process produced the clean `825/825`
result above. This was an execution-environment issue; the source tree was not
changed to hide the failure.

## Build, lint and type checking

The public documentation repository has no build, lint, or type-check command.
The linked Cairn source has no separate build step and does not declare lint or
type-check scripts in its `package.json`. Syntax checks and the existing test
suite were run instead; no result is claimed for tools that are not configured.

## Dependency audit

`npm audit --omit=dev` against the Cairn working tree reported:

- **1 moderate vulnerability** affecting DOMPurify `3.2.7`, with multiple
  upstream advisories;
- **1 low vulnerability** affecting KaTeX `0.16.22`;
- **0 high** and **0 critical** advisories in the reported summary.

The public Personal OS repository does not vendor or install these packages. The
advisories remain a remediation item for the linked Cairn application before
production use. Dependency versions and licenses are listed in
[../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Screenshot provenance

The screenshots under [`screenshots/`](../screenshots/README.md) were generated
from the live local application with:

- an isolated Cairn data directory;
- an isolated University OS data directory;
- an empty isolated Codex home;
- synthetic tasks, schedule entries and learning/research state;
- the local wallpaper layer disabled.

No live personal tasks, email addresses, credentials, cookies, runtime database,
or user files are shown.
