# Tablet Bridge v0.1

`tablet_sync.v1` is a bounded, one-way import path for files explicitly exported
from an authorized Android shared-storage directory into University OS.

The first target is StarNote's PDF export directory confirmed by the existing
tablet sync configuration: `/sdcard/Documents/StarNote`.  Actual files in the
historical PC return directory are `StarNote/export/*.pdf`.  The current ADB
daemon cannot start on this host, so the live device path remains an explicit
hardware-verification blocker; no success is inferred from the historical path.

## Existing implementation audit

| Capability | Existing state | v0.1 result |
| --- | --- | --- |
| ADB discovery | `university_os/device_adb.py` parses `adb devices -l`; explicit serial and paths only | Reused |
| StarNote observation | Existing adapter records metadata only; it does not pull bytes | Extended by a separate transfer engine |
| Explicit source registry | `SourceRegistry` already owns source scope, permission, enable/disable, last attempt and cursor | Reused; `tablet-sync` uses the same registry |
| Observation/Evidence | Existing deduplication, provenance, conflict and observation lifecycle | Reused; no second evidence or task DB |
| Run/cursor/source health | Existing observer records runs and refuses cursor advance after failure | Same semantics applied to tablet artifacts |
| 14/14 transfer check | This was the Cairn PC-to-tablet course-material push audit, not a tablet-to-PC pull path | Not reused as a reverse-transfer implementation |

The historical 14/14 check maps to `cairn/lib/workbook.mjs:110`
(`copyToWorkbook`), `cairn/lib/course-sync.mjs:947` (course push) and
`cairn/lib/course-sync.mjs:986-1006` (device size recheck), with the recorded
outcome in `CURRENT_STATE.md` and `work/reports/2026-10-25-fa26-material-sync.md`.
It proves the PC-to-tablet transfer path and idempotent repeat-sync work; it is
not source-to-PC integrity verification.  Cairn tests currently reference the
course-folder/policy seams but do not import `workbook.mjs`, so v0.1 adds a
direct FakeAdb test suite rather than treating that historical check as a
reverse-import test.

## Source configuration

Copy [docs/tablet-sync.source.example.json](docs/tablet-sync.source.example.json)
to a private local path.  The raw serial is never persisted: derive
`device_id_ref` during registration with `--serial`; only its SHA-256 reference
and the public alias remain in `personal/store/sources.json`.

Required source boundary:

* `remote_root` must be an explicitly confirmed shared-storage directory below
  `/sdcard/` or `/storage/`; root and whole-storage scopes are rejected.
* `allowed_extensions` defaults to StarNote/course-document formats.
* `local_target` is a versioned content-addressed artifact root, not a mirror.
* `enabled=false` in the template is intentional.  Registration and enabling are
  separate explicit actions.
* `task_mappings` can propose a task link.  It records confidence and reason and
  always requires confirmation; it cannot complete a task.

Register:

```powershell
cd "<PERSONAL_OS_ROOT>\university-os"
python -X utf8 run.py tablet source register --config "<private-source.json>" --serial "<serial>"
python -X utf8 run.py tablet source list
```

`tablet source template` prints the same copyable template without guessing a
serial, device or remote path.

## Commands

```powershell
# Read-only device discovery; output uses alias/hash references, never the raw serial
python -X utf8 run.py --json tablet discover --adb-path "<adb.exe>"

# One manual source run
python -X utf8 run.py --json tablet run --source tablet:matepad:starnote

# Current contract/status, including the explicit "polling, not realtime" label
python -X utf8 run.py --json tablet status

# Artifact, immutable versions, Evidence refs and Observation refs
python -X utf8 run.py --json tablet artifact show art_...

# Polling worker. First pass is startup reconciliation; later passes are polling.
python -X utf8 run.py tablet daemon start --interval 900
python -X utf8 run.py tablet daemon status
python -X utf8 run.py tablet daemon stop
```

At 900 seconds the contract says **每 15 分钟检查一次**.  This is bounded
polling, not realtime file watching.  If the device is unavailable and later
appears, the worker labels the next pass `device_connected`.

## Transfer and integrity contract

1. Read the authorized root with fixed `find` commands at bounded depth.
2. Reject an out-of-root path, control character, shell-sensitive filename or
   any symbolic link.  Do not follow links.
3. Read `stat` and source `sha256sum` for every eligible regular file.
4. Pull changed bytes to `<local_target>/.staging/<run_id>/`.
5. Require staged size and SHA-256 to equal source size and SHA-256.
6. Atomically commit the bytes into a content-addressed immutable blob.
7. Record an artifact/version; then add Evidence and normalize an Observation.
8. Advance `last_successful_cursor` only if every eligible operation succeeded.
9. On source disappearance, write a tombstone Evidence/Observation.  Never
   delete local bytes or prior Evidence.

`verified=1` is reserved for the full source-hash/staged-hash check.  If source
hashing is unavailable, the file fails and the successful cursor does not move.

Artifact trace:

```text
source_id
  -> artifact_id + normalized_remote_path
  -> immutable version_id + content_hash + local blob
  -> Evidence event artifact_imported
  -> Observation with artifact_ref/version_ref/source_run_ref
  -> optional SYSTEM_PROPOSED task candidate (confirmation required)
```

`ActionProposal != ExecutionReceipt`; `ExecutionReceipt != Evidence`;
`Evidence != FACT`.  Merely importing a file never sets a task to DONE.

## Run states

| State | Meaning |
| --- | --- |
| `RUNNING` | Single-instance lock is held or the last run is still active |
| `SUCCESS` | Complete authorized snapshot reconciled; cursor may advance |
| `PARTIAL` | Some file operations succeeded and at least one failed; cursor stays put |
| `FAILED` | Snapshot failed or all attempted file operations failed; cursor stays put |
| `UNAVAILABLE` | ADB/device/root missing, offline or unreadable; not treated as empty |
| `UNAUTHORIZED` | Source disabled or device not authorized |

## Storage and ownership

University OS owns only its own source binding, artifact manifest, version
manifest, run state, Evidence and Observations:

* `personal/store/sources.json`
* `personal/store/tablet_artifacts.json`
* `personal/store/tablet_artifact_versions.json`
* `personal/store/tablet_source_state.json`
* `personal/store/tablet_sync_runs.jsonl`
* `personal/store/evidence.json`
* `personal/store/observations.json`
* `personal/tablet_sync/snapshots/<source>/<snapshot>.json`
* `<local_target>/blobs/<hash-prefix>/<sha256>`

Cairn task authority, University OS completion authority and the read-only MCP
boundary are unchanged.

## Verification status

The synthetic end-to-end run `tsrun_b241200701f6` imported three files and
verified all three; repeat run `tsrun_b53f46df5670` transferred zero, reported
three deduplicated files and preserved all artifact/version/Evidence/Observation
IDs.  The mapped task remained `open`.

Live hardware verification is **BLOCKED** on 2026-10-28: configured ADB exists,
but `adb devices -l` cannot start its daemon (`cannot connect to daemon`).

See `contracts/tablet_sync.v1.schema.json`,
`milestones/phase-tablet-bridge-v0.1.md`, and
`work/reports/2026-10-28-tablet-bridge-v0.1.json`.
