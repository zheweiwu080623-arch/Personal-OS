# Phase C4 · Experience Shell、Research 深化与 Learning Slice 2

日期：2026-12-16  
分支：`feat/phase-c-multiagent-framework`  
定位：**MINI_COLLABORATION_LOOP** 的 Contract-first + Vertical Slice 前端与学习闭环。
不是通用 CWP（Collaboration Kernel），也不是密封 F1 运行时。

> **2026-12-16 · Project Task Workbench follow-up**：本节以下保留 Phase C 的实现与
> 历史证据。新的 `/workbench.html` 已用 `WorkspaceContext v2`、四条独立状态轴、
> `TaskListPane / TaskCanvas / WorkflowSidePanel`、typed repositories 与
> `ModuleHost` 收敛共享入口；Research 五类任务与 Learning Loop 分别通过 adapter
> 接入。旧 `view-tasks` 代码仍是 Cairn 本地 operational-task 兼容深链，但已退出
> 主菜单，主入口改为 `/workbench.html`。最新实测见
> `docs/milestones/project-task-workbench/phase-5.md` 与仓库根
> `docs/engineering/VERIFICATION_REPORT.md`。

## Objective

把前端从“功能模块堆砌”收敛为以 `Project → Task → Workflow → Artifact → Evidence`
为导航轴的三栏任务工作台，并用同一条 Ledger / Validator / HITL / Checkpoint 路径打通
Research 证据提案与 Learning 学习任务闭环。

## Scope

- Experience Shell SDK、Runtime Health、统一状态徽章、Impact Proposal Card、Workflow Inspector；
- 固定领域入口 `Home / Research / Learning / Video / Code / Doc / Workflows`；
- Research 三栏工作台、mtime 上下文抽屉、实验筛选/固定对照/失败重跑、Decision/Memo 审批与回执；
- Learning 手动目标/事件入口、`LearningTaskHandler`、跨实体 `learning_tasks` Ledger 变更、
  分段学习块、准备单产物、ExecutionReceipt、显式接受与回滚 Stale；
- Today Learning 条、周日程绿色学习徽章、占位领域 Unavailable 边界。

## Non-Goals

- 不实现 Video / Code / Doc 的真实执行器，只保留 TaskEnvelope / 三栏骨架与明确不可用状态；
- 不实现 CWP/F1，不启用真实 benchmark 自动执行（精确审批 token 红线不变）；
- 不写 `codex-planner.db`；Cairn 只写 intent / decision inbox / loop 自有文件；
- 不把静态学习方法论模板当作实时进度；
- 不把 `Applied` 当作 `Verified` 或 `Accepted`。

## 分步提交（C4.0 → C4.7）

| 提交 | Hash | 内容 |
| --- | --- | --- |
| C4.0 | `e0b839d` | 共享 workspace/impact/receipt/workflow 契约与 Experience Shell SDK 核心 |
| C4.1 | `f4f42ba` | `/api/workspace/health`、Relay 心跳、全局 Shell 接线 |
| C4.2 | `899662f` | 通用 `steps[].executor` Inspector 与共享 Impact Proposal Card |
| C4.3 | `c21596e` | Research 三栏工作台、上下文抽屉、实验重跑/对照、决策双入口 |
| C4.4 | `047e557` | Research Decision/Memo 统一审批、UOS evidence_refs、执行回执 |
| C4.5 | `d9424cc` | Learning planning context、`LearningTaskHandler`、跨实体 Ledger |
| C4.6 | `942b8ba` | Learning triggers/goals、产物/回执、显式接受、回滚 Stale |
| C4.7 | 本次收口提交 | 三栏 Learning UI、Today/周日程、领域入口、文档与治理 |

## Architecture / Contracts

- 共享契约位于 `systems/university-os/schemas/`；SDK 位于 `apps/cairn/public/workspace-sdk.js`；
- 所有新跨域 HTTP 接口归 `apps/cairn/lib/routes/workspace.mjs`，`server.mjs` 仍为 2098 行
  （< 2100）；
- `ScheduleLoopStore` 新增 `research_records`，并将 `diff.learning_tasks` 应用到既有 `tasks`
  表；`_full_state()` 同步包含研究记录，checkpoint/rollback 覆盖跨实体状态；
- `validate_changeset` 对研究记录强制至少 MEDIUM 人工审查；learning task 校验必填字段/
  验收标准/时间范围/学习块引用；deadline infeasible/overdue 为 HIGH；
- 批准后 `ResearchLoopEffectuator` 调 University OS Research API 并留 receipt；
  `LearningLoopEffectuator` 只生成 loop-owned preparation artifact / receipt / index，不写 UOS；
- 所有读取投影带 mtime 内容校验缓存，不冷启动 Python；仅真实提案动作才调用 UOS bridge。

## Data Ownership / Safety

- University OS：Learning 课程/单元/活动/证据与 Research project/runs/decisions/memos 的权威写入者；
- Agent Relay：只提交 ChangeSet、生成 proposal artifact/receipt 与 index；
- Cairn：只读投影、只写 TaskEnvelope intent 与统一 decision inbox；
- 静态模板位于 Learning Guide 的 `Read-only 模板 · 不代表当前学习状态 · 无写操作`；
- API Key 只引用本地密钥槽位，日志/配置/文档不出现明文；
- 真实 benchmark 仍 `WAITING_FOR_APPROVAL`；`TEST_ONLY_SYNTHETIC_FIXTURE` 必须保留非真实证据标记。

## Automated Verification Evidence

2026-12-16 本地实测（清空 `GIT_CONFIG_*` 环境后）：

- Cairn portable：`150/150` test-file invocations，exit 0；
- University OS：`834/834`（1 项环境可选 skip，0 failure/error），exit 0；
- Agent Relay：`152/152` tests，exit 0（默认 UOS CLI 命令修复后新增 1 项参数回归；收口闸门复跑）。

定向证据：

- `workspace-sdk.test.mjs` / `workspace-route.test.mjs`：状态、Inspector、Impact Card、
  health、research context、decision 双入口、研究提案证据边界、learning goal/view/accept；
- `test_learning_loop.py` / `test_learning_handler.py`：影响分析、跨实体 Ledger、三栏状态读模型、
  artifact + receipt、显式接受保持、rollback 后 Stale；
- `test_research_decision_handler.py` / `test_research_evidence_decisions.py`：最低 MEDIUM、
  审批前无 record、批准后幂等写 UOS、evidence_run_ids/scope 保留；
- `learning-hub-fusion.test.mjs`：Learning 三栏挂载、Task/进度/产物/回执渲染、静态模板只读分离。

## Known Risks / Remaining Gaps

- Video / Code / Doc 只是明确不可用的契约占位，不是可执行能力；
- Learning live 模型推理未在本切片单独接入（影响分析保持确定性，避免把模型判断当事实）；
- 真实 benchmark 执行仍等待既有精确 token 审批路径，不在本轮自动放行；
- 完整 CWP / F1 仍未实现，现有证据只覆盖 Mini Collaboration Loop 垂直切片。

## 9 项 Vertical Slice 联合验收

本地运行实例真实 HTTP 证据：`artifacts/acceptance/c47-http.json`（2026-12-16，Cairn
`127.0.0.1:3210`）；隔离合成数据全链路证据：`artifacts/acceptance/c47-vertical-slice.json`
（`verdict=PASS`，不污染真实个人数据）。两表均为【实测】。

### Research 控制台

| 验收项 | 实测证据 |
| --- | --- |
| Backend capability | 两组合成实验经真实 ExperimentWorker 完成并登记 UOS run；`ResearchDecisionHandler` 生成 MEDIUM memo 提案；批准后 `ResearchLoopEffectuator` 调用 UOS `generate_research_memo`，保留两个 `evidence_run_ids`。 |
| API contract | 运行实例 `GET /api/workspace/research-context?project_id=...` → 200，`personal-os.research-context.v1`，8.66ms；隔离切片验证 `POST /api/workspace/research-decisions/propose` 与 `/api/workspace/proposals/:id/decision` 写入同一链路。 |
| Frontend entry | `GET /` 包含 `Research` 固定领域入口；`GET /api/modules` 返回 `research-hub`；`GET /modules/research-hub/view.js` → 200（7.62ms），包含 `research-context` 数据接线。 |
| UI interaction | 三栏布局含左课题列表、中央问题/文献/固定实验对照与提案表单、右上下文抽屉；页面脚本包含固定对照与 SDK Impact Proposal Card，portable 回归 150/150。 |
| State consistency | 隔离切片：2 个 `COMPLETED` run → `AwaitingApproval` → 人工批准 → UOS memo 的 `evidence_run_ids` 精确等于两个 UOS run id；context 最终显示 receipt=1。 |
| Authorization | 缺 run/非本项目 run 返回 409；真实 benchmark 仍停在 `WAITING_FOR_APPROVAL`；仅人工 approve 后 effectuator 才写 UOS；`TEST_ONLY_SYNTHETIC_FIXTURE` 标记保留。 |
| Execution proof | memo=`rmemo_e9a28ab74bcb`，changeset=`cs_research_memo_234efe25640c6bdd`，receipt=`rcpt_research_623690480e27662c`，`execution_status=Succeeded`、`verification_status=Verified`。 |
| Failure handling | 非法 evidence run → HTTP 409；失败实验仅允许 `retryExperimentJob` 重跑（非 FAILED 抛错）；stale approval 保留 inbox 并记录事件；旧 trace/Inspector 兼容测试通过。 |
| E2E verification | `c47-vertical-slice.json` 的 `research.pass=true`，覆盖 topic → 2 并发 TEST_ONLY 实验 → 提案 → 审批 → UOS memo → receipt。 |

### Learning（Slice 2）

| 验收项 | 实测证据 |
| --- | --- |
| Backend capability | `learning_planning_context` 只读关联课程/单元/前置/资源；`LearningTaskHandler` 生成结构化学习任务 + 分段块；`ScheduleLoopStore` 同一事务应用 `learning_tasks` 与 blocks，checkpoint/rollback/CAS 共用。 |
| API contract | 运行实例 `GET /api/workspace/learning-loop` → 200，`personal-os.learning-loop-state.v1`，14.13ms；隔离切片验证 `POST /learning-loop/goals`、`/proposals/:id/decision`、`/receipts/:id/accept`。 |
| Frontend entry | `GET /` 包含 `Learning` 固定领域入口；`/api/modules` 含 `learning-hub`；`GET /modules/learning-hub/view.js` → 200，含 `lh-learning-progress` 三栏挂载。 |
| UI interaction | 左任务列表、中央真实目标输入/影响分析卡/任务执行与分段块、右进度/产物/回执；`GET /modules/learning-hub/learning-loop.js` → 200（5.55ms）含目标表单；静态模板仅在 Guide 的 Read-only 区。 |
| State consistency | 隔离切片批准后：1 个 learning task、2 个学习块、1 个 preparation artifact、1 个 receipt；UOS `store/tasks.json` 与 `schedule_loop_blocks.json` 均出现相同 learning task/block。 |
| Authorization | 学习提案进入 `AwaitingApproval`（实测 risk=MEDIUM）；人工批准前 UOS/学习投影无任务；`learning_canvas_change`/`learning_material_changed` 默认关且单元测试验证门禁，手动目标不受触发器开关限制。 |
| Execution proof | task=`task_a8ed8632fa24`（STAT1000J）、changeset=`cs_learning_32ba304a1015d85a`、receipt=`rcpt_learning_906da63d9286dc24`；`Verified` 经显式 accept 后为 `Accepted`，未自动升格。 |
| Failure handling | 无 UOS 上下文时显式 `context_unavailable` 仍进入审批而非假装成功；过期/失败 receipt 接受返回 409；rollback 后 tasks/blocks=0，旧 receipt/artifact 保留并标 `Stale`。 |
| E2E verification | `c47-vertical-slice.json` 的 `learning.pass=true`，覆盖手动目标 → 提案 → 批准 → UOS 投影 → artifact/receipt → accept → rollback/Stale。 |
