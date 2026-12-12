# Personal OS Dataset Recorder — Synthetic MVP

This directory is a standalone, batch-only prototype for reliable recording of
synthetic Personal OS events. It does not read Cairn, University OS, Pigeon,
Agent Relay, platform, email, chat, device, or personal-memory data.

## Run

```powershell
cd "<PERSONAL_OS_ROOT>\dataset-recorder-mvp"

<USER_HOME>\scoop\apps\python\3.14.7\python.exe -B -X utf8 `
  recorder.py `
  --config fixtures\config.json `
  --source-root fixtures `
  --output-dir . `
  --dataset-id ds_pos_recorder_synthetic_v1 `
  --dataset-name "Personal OS Dataset Recorder Synthetic MVP"
```

For a deterministic replay, add a timezone-aware clock:

```powershell
--clock 2026-11-12T12:00:00+08:00
```

Exit codes:

- `0`: every source stream was consumed successfully.
- `2`: the batch completed with one or more source-stream failures.
- `1`: invocation/internal/capture failure.

## Files

- `recorder.py`: CLI, source adapters, normalization, idempotency, cursors, and manifest generation.
- `capture.jsonl`: append-oriented normalized records.
- `cursor.json`: recorder-owned per-stream source position and failure state.
- `manifest.json`: immutable-input metadata, counts, coverage, checksums, and limitations.
- `quarantine.jsonl`: created only when a source failure is isolated. It records failure metadata, never the invalid/private raw payload.
- `capture-recovery.jsonl`: created if an incomplete trailing capture write is repaired after a process crash.
- `.recorder.lock`: OS-held single-writer lock; the file may remain, but the lock itself is released when the process exits or crashes.
- `fixtures/config.json`: synthetic stream configuration.
- `fixtures/sources/`: synthetic University OS, Agent Relay, and Cairn-shaped JSONL.
- `tests/`: standard-library unit tests.

## Adapters

### University OS JSONL

Uses a separate consumed source boundary and retained record anchor. The
consumed boundary stores the latest byte offset and physical line number; the
anchor stores the last validated non-empty record's byte offset, physical line
number, and SHA-256. Blank lines advance only the consumed boundary. Every later
run re-verifies the retained anchor before reading new bytes, even after
arbitrarily many blank-only batches. The adapter stops before an incomplete or
invalid record and never advances past the last valid boundary.

### Agent Relay events

Uses both byte offset and monotonic numeric `event_id`. Exact replay is
deduplicated; a new `event_id` is retained even when it refers to the same task
or revision. A previously unseen event behind the saved event-ID cursor is
retained with an `EVENT_ID_BEHIND_CURSOR` quality flag rather than discarded.

### Cairn decision snapshots

Reads synthetic snapshot rows only. Each row is labelled
`SNAPSHOT_DERIVED` and `NOT_AN_IMMUTABLE_EVENT_HISTORY`. Changes to
`seen_count` or `last_at` create a new captured revision; the adapter never
claims that the intermediate occurrences can be reconstructed.

## Reliability properties

- At-least-once source reads with idempotent normalized capture.
- Capture is flushed and fsynced before the cursor is atomically replaced.
- A crash after capture but before cursor replacement causes replay, not
  duplicate records.
- Exact duplicates are skipped by a stable identity/revision deduplication key.
- New source revisions append new records and never overwrite older ones.
- Single-writer enforcement uses an OS lock, so a killed process does not leave
  a permanently held lock.
- Incomplete JSONL tails and malformed records stop cursor advancement and are
  recorded in `cursor.json` plus metadata-only quarantine.
- Blank or whitespace-only lines can advance the consumed byte/line boundary
  without replacing the last real record anchor used for integrity checking.
- A legacy `dataset-cursor.v1` state without explicit boundary fields is
  upgraded lazily. An old empty hash that still has a preceding record is
  marked `LEGACY_EMPTY_ANCHOR_RECOVERED_UNVERIFIED` for that first migration
  run; future runs verify the recovered hash.
- A crash during a capture append may leave only an unterminated final fragment.
  The next run removes only that fragment, logs the byte count to
  `capture-recovery.jsonl`, and replays from the unchanged source cursor.
- A synthetic-only marker is required at the fixture root, and every source path
  must resolve inside that root.

## Privacy boundary

The normalizer is an allowlist, not a deny-list. It projects only:

- stable source identity, stream, event ID, and revision;
- normalized timestamps and original time text;
- event type and actor;
- stable references;
- explicit model/prompt/workflow metadata when supplied;
- schema, adapter, privacy, quality, and unknown flags.

It never copies message bodies, prompts, tool input/output, attachments,
passwords, tokens, private memory, or chat content. Missing model, prompt, or
workflow versions remain `null` and are named in `unknowns`.

## Test

```powershell
<USER_HOME>\scoop\apps\python\3.14.7\python.exe -B -X utf8 `
  tests\run_tests.py
```

The suite contains 44 tests covering initial and incremental ingestion, exact
duplicates, event revisions, crash replay, cursor recovery, incomplete/corrupt
JSONL, Relay idle/invalid/behind-cursor behavior, missing and mixed-offset
timestamps, value-level canary privacy, checksums, deterministic full-fixture
replay, source hashes, path containment, `finished_at`, compound source failures,
cursor-boundary integrity, blank-only sources, anchor retention, physical line
provenance, consecutive blank batches, restart migration, blank-before-invalid
and blank-before-incomplete tails, Relay blank batches, and OS-lock reuse.

## Non-goals

This is not a production collector, daemon, platform Schema, annotation system,
or real-data pilot. Ground Truth remains a separate human process. Production
integration requires explicit owner authorization, SourceRegistry scope,
retention policy, field-level privacy review, and a frozen source baseline.
