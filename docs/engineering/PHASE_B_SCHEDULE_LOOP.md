# Phase B — Mini Collaboration Loop (experimental)

Branch: `feat/phase-b-schedule-loop`

## What this is

An experimental mini loop for schedule and learning tasks:

- `systems/university-os/university_os/schedule_loop/` — models, SQLite ledger,
  checkpoints with deterministic rollback, pure-function validator, risk-based
  HITL policy, masked projection and review CLI;
- `services/agent-relay/schedule_agents/` — Ingest / Planner / Critic roles,
  pluggable model router (DeepSeek wired through `UNIVERSITY_OS_LLM_CMD`;
  OpenAI / Gemini / Claude reserved but not wired), workflow state machine with
  Suspend / Resume;
- `apps/cairn/lib/routes/schedule-loop.mjs` + `modules/schedule-loop/` — read
  projection and decision inbox for the human console;
- `scripts/eval-schedule-loop.py` — offline benchmark over 25 masked synthetic
  scenarios comparing three strategies.

## Phase B.5 — end-to-end wiring (committed)

The mini loop is now a real closed loop, not a read-only demo:

- **Intake** (`university_os/schedule_loop/intake.py`,
  `schedule_agents/run_loop.py`): local text/CLI intake is cursor-tracked and
  hash-idempotent; re-runs create no duplicate tasks or approval requests.
- **Write-back** (`university_os/schedule_loop/writeback.py`): Applied state is
  rebuilt idempotently into University OS Planning tasks
  (`store/tasks.json`, `source=schedule_loop`) and
  `schedule_loop/schedule_loop_blocks.json`. After a ledger rollback the next
  sync rewinds the projections too.
- **Read surface**: a new read-only `schedule_loop` integration view is
  whitelisted in Cairn's `uos.read.mjs`; the Cairn Today gadget renders applied
  blocks, pending approvals and checkpoints.
- **Completion feedback** (`schedule_agents/completion.py`): `complete` /
  `postpone` events from Cairn (or UOS Planning records marked done/paused)
  release or move future blocks — always via a checkpointed ChangeSet with
  `base_revision` — and Critic candidates are written to
  `schedule_loop_memory_candidates.json` strictly as `pending_review`.
- **Live validation** (`scripts/eval-schedule-loop-live.py`): the 8 masked
  real-format inputs run in `--mode offline` (CI baseline) or `--mode live`
  (DeepSeek through `SCHEDULE_LOOP_LLM_CMD` / `UNIVERSITY_OS_LLM_CMD`), with
  sanitized metrics and transcript. Provider values are never printed.

## What this is NOT

- It is NOT the CWP / Collaboration Kernel.
- It is NOT a platform runtime and does not implement the sealed F1 design
  (F1 implementation remains NOT AUTHORIZED).
- It does not write into Cairn's `codex-planner.db`; Cairn only reads the
  masked projection.

## Verification

- UOS schedule-loop tests and the 825-test regression;
- relay schedule-agents tests (offline FakeProvider), now 90 tests;
- Cairn schedule-loop route tests and the 150-test portable regression;
- benchmark exit 0 with `scripts/eval-schedule-loop.py`;
- `scripts/eval-schedule-loop-live.py --mode offline` exits 0 over the 8
  masked fixtures.
