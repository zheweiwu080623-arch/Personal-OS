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

## What this is NOT

- It is NOT the CWP / Collaboration Kernel.
- It is NOT a platform runtime and does not implement the sealed F1 design
  (F1 implementation remains NOT AUTHORIZED).
- It does not write into Cairn's `codex-planner.db`; Cairn only reads the
  masked projection.

## Verification

- UOS schedule-loop tests and the 825-test regression;
- relay schedule-agents tests (offline FakeProvider);
- Cairn schedule-loop route tests and the 149-test portable regression;
- benchmark exit 0 with `scripts/eval-schedule-loop.py`.
