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

## Resident mode (local always-on)

- `apps/cairn/lib/schedule-loop-bridge.mjs` + a one-line sink hook in
  `lib/store.mjs`: when Cairn is started with `SCHEDULE_LOOP_BRIDGE=on`, every
  new DDL / external notification (allowlist: `ddl`, `mail`, `rss`, `ical`,
  `canvas`, `qq`, `connector:*`) is appended to
  `data/schedule-loop/intake.jsonl` with stable hash ids (idempotent).
- `apps/cairn/scripts/schedule-loop-bridge-sidecar.mjs`: a read-only sidecar
  that polls a running Cairn's `GET /api/state` and feeds the same intake
  file, for instances that were started without the env flag (e.g. the tray
  watchdog). First run only establishes a baseline; history is never replayed.
- `scripts/manage-schedule-loop.py` provides `start` (Cairn bridge + sidecar +
  `run_loop --watch`), `status` (health, queue and pending approvals),
  `stop` (only processes it started) and `smoke` (injects one synthetic
  notification through the real chain and cleans up).
- `scripts/deepseek-call.py` is the DeepSeek CLI adapter; it reads
  `DEEPSEEK_API_KEY` or `scripts/.deepseek-api-key` (gitignored) and never
  prints key material. Without a key the runner degrades to offline mode.

## Offline vs DeepSeek live — 8 masked real-format inputs

Measured 2026-12-13 with `scripts/eval-schedule-loop-live.py` on the same
8 synthetic fixtures (`scripts/eval-fixtures/schedule-loop-real-inputs.json`);
no personal data, no key material in any transcript or log.

| 指标 | 离线确定性基线 | DeepSeek live |
| --- | --- | --- |
| 结构化提取（标题精确命中） | 0 / 8（整行当标题） | 2 / 8 精确命中；其余均为语义化重写标题（如「提交《数据结构》实验三报告（附带测试截图）」） |
| 多任务切分 | 0（每行恒 1 任务） | 部分：待办清单 3 条仅提取 1 条，双 DDL 仅提取 1 条 |
| DDL 截止提取 | 0 / 5（完全不提取） | 2 / 5 提取出日期，但**年份误推为 2024**（输入未含年份） |
| 确定性校验拦截 | 无冲突 | 2 次把错误年份的排程判为 HIGH 风险并转人工审批（校验器按设计兜住幻觉） |
| 触发人工审批次数 | 0 | 2 |
| 兜底触发率 | 100%（确定性模式本身） | 0%（8/8 模型直出） |
| 平均延迟 | 约 49 ms | 约 2.9 s |

结论：live 模式的语义结构化明显优于离线整行拷贝，但模型对“无年份日期”的
推断仍会出错——这正是确定性校验器 + 分级人工接管存在的意义。生产侧已于
2026-12-13 真实跑通一条 Canvas 通知（“Final Argumentative Essay”，结构化
为 HIGH 优先级 30 分钟任务并排入日程）。
