# Phase C2/C3 · Multi-Agent 协作工作台、多课题研究与自驱触发器

本文件记录 `feat/phase-c-multiagent-framework` 上的本轮增量。它仍属于
**MINI_COLLABORATION_LOOP** 的实验性前端与编排增强，**不是**通用 CWP
（Collaboration Kernel）或密封 F1 运行时实现。

## 已交付能力

- **顶层协作工作台**：`apps/cairn/modules/collab-hub` 从 Today gadget 升格为
  `kind: "view"` 主导航模块（加入 `ALWAYS_ON_MODULES` 并置前），提供六节点
  Workflow Visualizer：`Intake/Trigger → Decomposer → Domain Solver →
  Critic → Validator → HITL Gate`，节点上可直接批准 / 编辑 diff 后批准 /
  驳回。
- **Today 顶部协作条**：新增 `apps/cairn/modules/collab-today` 紧凑 gadget
  （`slot: "today-top"`），位于 Attention Band 紧下方、其余主内容上方，展示
  实时状态、直投、待审批卡片与最近运行；与工作台共享无 DOM 依赖的
  `modules/collab-hub/shared.js`。
- **Trace v2 持久化**：`schedule_agents/trace.py` 升级为
  `personal-os.collab.run-trace.v2`，启动时读回历史、按 `run_id` 去重、滚动保留
  最近 N 条（`SCHEDULE_LOOP_TRACE_MAX`，默认 50），并记录六个节点、分节点耗时、
  Critic 意见、Diff 预览与人工决策状态；兼容旧 v1 轨迹。
- **多 Research Topic**：University OS 仍是研究状态的唯一写入者。
  `research_workspace.json` 新增项目 `tags`、`create_research_topic` 复合动作
  （project + 初始研究问题 + 元数据级种子文献，种子文献为 `METADATA_RETRIEVED`，
  不冒充已检查全文）、`home.projects` 与只读 `research_literature_inbox`。
  `research-hub` 左侧栏新增课题列表与“+ 新建 Research Topic”表单，可切换多个
  独立课题；14 步启动清单保留为可选的单课题引导。
- **并行实验（TEST_ONLY）**：`research_retrieval` 的 `test-fixtures` 支持白名单
  `--budget`（2048/4096/8192/16384）与 `--folds`（3/5/10），默认参数不变。
  Cairn 写入 `<UOS_DATA>/research_experiments/jobs/` 作业文件；Agent Relay 的
  `ExperimentWorker` 以每课题独立运行目录并发执行（默认上限 2、可配置到 4），
  超时 / 取消 / 重启孤儿会显式失败而非假装成功，终态经 UOS
  `record_parallel_experiment_result` 幂等登记。真实 benchmark 仍保持
  `WAITING_FOR_APPROVAL` 与精确审批 token，UI 不提供自动启动入口。对比表只展示
  确定性合成夹具指标（`TEST_ONLY_SYNTHETIC_FIXTURE`），不构成实验证据，关键结论
  必须人工确认。
- **自驱触发器（Autonomous Triggers）**：`collab-config.v1` 新增 `triggers`：
  定时巡检与新增事件默认关闭；`event.canvas_ddl` 为 `null` 时自动跟随
  `SCHEDULE_LOOP_BRIDGE=on`，配置面板显式关闭后立即关闭。Cairn 仅发送事件
  （Canvas/DDL 桥接元数据、新建 Research Topic、导入新文献）；Agent Relay 的
  `triggers.py` 是唯一开关闸门与定时状态机（`trigger_state.json`，重启保留、
  损坏 fail-closed、每日上限与每 tick 上限），定时巡检（`schedule_patrol`）与
  文献整理（`literature_triage`）产出带确定性 id 的 intake 行，经同一
  Dispatcher → Validator → `apply_or_hold` 链路：LOW 按既有策略自动应用并记
  Event Ledger，MEDIUM/HIGH 进入人工审批收件箱。新增只读接口
  `GET /api/schedule-loop/triggers`。

## 边界与数据权属

- 不写入 Cairn 的 `codex-planner.db`；Cairn 只读投影、只写决策/任务收件箱与
  loop 自有作业请求。
- University OS 保持研究与日程派生投影的单一事实来源；Agent Relay 的并行实验
  终态通过 UOS Research API 登记，不直接改 UOS JSON 文件。
- 所有自动生成的排程/研究提案都经过确定性校验器与风险分级策略，绝不静默覆盖
  人类锁定块；外部 API Key 只通过本地密钥槽位引用，不在配置/日志/文档中出现。
- 运行实例通过环境变量显式统一 UOS 数据目录：
  `UNIVERSITY_OS_DATA` / `UOS_DATA_DIR` / `SCHEDULE_LOOP_WRITEBACK_DIR` 指向同一
  个真实 `university-os/personal` 目录；Cairn 继续用 `UOS_RUN_PY` 指向 monorepo
  的 University OS 代码入口。
- `scripts/manage-schedule-loop.py` 的默认写回/投影目录也按同一优先级解析
  （环境变量 → 运行工作区 `university-os/personal` → monorepo 回退），`status`
  与常驻 runner 读取同一份台账与投影。
- `apps/cairn/server.mjs` 保持在 2100 行闸门内（累计仅增加 0 行：仅将已有
  `/api/collab-config` 判断扩展为前缀匹配）。

## 测试与验证口径

- 组件计数（C4 Experience Shell / Slice 2 收口后）：Cairn `150/150`
  test-file invocations、University OS `834/834`、Agent Relay `152/152`。
- 新增测试：`test_trace_persistence.py`、`test_research_experiments.py`、
  `test_triggers.py`、`tests/test_research_parallel.py` 与 UOS research topics
  用例、`schedule-loop.test.mjs` 的共享模型 / 触发器 / 并行作业用例。
- 根级闸门：`node scripts/verify-repo.mjs --all`（17 个步骤，通常与 pre-push
  guard 合称 18 项），历史隐私扫描需要 `PERSONAL_OS_HISTORY_REF=HEAD` 以只扫
  公开分支可达历史。
