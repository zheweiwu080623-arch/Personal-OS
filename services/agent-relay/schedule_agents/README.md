# Schedule Agents — Mini Collaboration Loop

Experimental multi-agent loop for schedule and learning tasks. This is the
`MINI_COLLABORATION_LOOP`; it is NOT the CWP / Collaboration Kernel and the
sealed F1 implementation remains NOT AUTHORIZED.

## Pipeline

`intake (University OS)` → `run_loop (Ingest → Planner → deterministic
Validator → risk-based HITL policy)` → `writeback (University OS projections)`
→ `Cairn Today gadget (read projection + decisions + completion events)` →
`completion flow (release future blocks + Critic memory candidates)`.

Nothing here ever writes Cairn's `codex-planner.db`.

## Running the loop

```powershell
# 1. Feed one or more intake lines (University OS side)
python -X utf8 -m university_os.schedule_loop.intake --text "周五交机器学习作业"

# 2. Run the loop once (offline deterministic mode; CI-safe)
python -X utf8 -m schedule_agents.run_loop --mode offline

# 3. Watch mode: poll for new intake lines and decision/completion inbox files
python -X utf8 -m schedule_agents.run_loop --mode offline --watch
```

Environment (all optional; defaults live under `SCHEDULE_LOOP_DATA_DIR`):

- `SCHEDULE_LOOP_DATA_DIR` — loop ledger directory
  (`schedule_loop.sqlite3`, `intake.jsonl`, `intake.cursor`, `decision-inbox/`);
- `SCHEDULE_LOOP_INTAKE_PATH` — JSONL intake file;
- `SCHEDULE_LOOP_INBOX_DIR` — decision + completion inbox written by Cairn;
- `SCHEDULE_LOOP_WRITEBACK_DIR` — University OS data dir the Applied state is
  written back to (`store/tasks.json` records with `source=schedule_loop`,
  `schedule_loop/schedule_loop_blocks.json`, `schedule_loop/proposal_view.json`).
  Without it the runner never touches the personal data directory.

Idempotency: intake lines are hash-identified and cursor-tracked; re-running
the runner replays nothing, creates no duplicate tasks and no duplicate
approval requests.

## Live model mode

```powershell
$env:SCHEDULE_LOOP_LLM_CMD = '<your DeepSeek provider command>'   # stdin JSON, stdout text/JSON
python -X utf8 -m schedule_agents.run_loop --mode live
```

`UNIVERSITY_OS_LLM_CMD` is used when `SCHEDULE_LOOP_LLM_CMD` is absent.
Provider values are never printed by code, logs or docs. When no provider is
configured the loop uses deterministic fallbacks (CI keeps `--mode offline`).

## Evaluation

```powershell
python -X utf8 scripts/eval-schedule-loop-live.py --mode offline
python -X utf8 scripts/eval-schedule-loop-live.py --mode live
```

Both modes run the same 8 masked real-format inputs
(`scripts/eval-fixtures/schedule-loop-real-inputs.json`) and write sanitized
`metrics.json` + `transcript.md` under `artifacts/eval-schedule-loop-live/`.

## Completion feedback

Cairn's Schedule Loop card sends `complete` / `postpone` events to the inbox.
The runner marks the task completed (or moves future blocks one day later) —
always through a checkpointed ChangeSet with `base_revision` validated by the
deterministic validator. Critic candidates land in
`schedule_loop_memory_candidates.json` strictly as `status=pending_review`
with `confidence` and `evidence_refs`; they are never auto-promoted to rules.
