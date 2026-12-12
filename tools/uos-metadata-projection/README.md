# University OS Owner-Side Metadata Projection Prototype

This directory is an isolated, synthetic-only prototype. It does not read a real
University OS `personal/` store, Agent Relay database, Cairn database, Pigeon
outbox, email, chat, or credential file.

## Boundary

```text
synthetic observation_runs.jsonl
        |
        v
owner_projector/projector.py       Process A: owner-side field projection
        |
        v
PROJECTED metadata stream
        |
        v
recorder_consumer/adapter.py       Process B: isolated Recorder consumer
        |
        v
capture.jsonl / cursor.json / manifest.json
```

Process A is the only process in the acceptance path that receives the synthetic
raw-source location. Process B receives only the projected stream directory and
the Recorder configuration. This is an application-process boundary, not proof
of OS-level security isolation.

## Run

```powershell
cd "<PERSONAL_OS_ROOT>\uos-metadata-projection-prototype"

<USER_HOME>\scoop\apps\python\3.14.7\python.exe -B -X utf8 `
  tests\run_tests.py

<USER_HOME>\scoop\apps\python\3.14.7\python.exe -B -X utf8 `
  RUN_PROTOTYPE.py `
  --output-root "<PERSONAL_OS_ROOT>\outputs\POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1" `
  --attempt 1
```

The evidence runner also executes the unchanged formal Recorder 0.1.1 suite
twice. It records source hashes before and after each bound run.

## Frozen source

- Formal upstream: `<PERSONAL_OS_ROOT>\dataset-recorder-mvp\recorder.py`
- Upstream SHA-256: `145E9785980EBE495E3455BD1C385652502EF350B0FF39013C7D87E0A7B70ACF`
- Isolated copy: `recorder_consumer/recorder.py`

The isolated copy adds only the `owner_projected_uos_offset` adapter path and an
additive `owner_projection` block while retaining the existing
`dataset-event.v1` envelope and Recorder 0.1.1 cursor/anchor behavior.

## Explicit non-goals

- no real data pilot
- no SourceRegistry registration or production store mutation
- no daemon or recurring collection
- no model training, annotation, or Ground Truth
- no claim that dual processes equal OS-level isolation
- no change to the formal Recorder, UOS, Relay, Cairn, or Pigeon repositories
