# Experience Shell 前端控件与状态规范

本规范适用于 Cairn 的领域工作区（Research / Learning / Schedule / Collab 及后续
Video / Code / Doc）。它与 `apps/cairn/public/workspace-sdk.js` 和
`systems/university-os/schemas/workspace-*.json` 一起构成 Contract-first 约束。

## 1. 统一三栏主从结构

领域工作区优先采用：

- 左侧：领域导航 + 当前领域 Task 列表（状态标签、切换、新建 Task）；
- 中央：当前选中 Task 的执行过程（Step + Executor、输入/输出、Diff、内联审批）；
- 右侧进度小栏：完成进度、关键检查项、关联产物与 ExecutionReceipt 状态。

不把静态说明、阅读指南或只读投影与实时业务状态混在同一层级。

## 2. 状态徽章（严格区分）

状态徽章只使用以下规范语义：

`Queued` · `Running` · `Waiting` · `Blocked` · `Failed` · `Succeeded` · `Verified` ·
`Accepted` · `Stale`

- `Applied` 只代表变更已写入台账，渲染为 `Succeeded`；不等于 `Verified`，也不等于
  用户已 `Accepted`。
- `AwaitingApproval` → `Waiting`；`Rejected` / `Paused` → `Blocked`（并显示原因）；
  `RolledBack` / revision 不匹配 / 过期回执 → `Stale`。
- `Verified` 仅在确定性校验或独立检查通过后显示；`Accepted` 仅由用户显式接受后显示。

## 3. 控件数据边界标注

每个操作控件或数据面板必须可归类为：

- **Real & Verified**：调用真实后端状态机，成功反馈只在后端回执确认后出现；
- **Real but Untested**：已接真实 API、尚未纳入本切片端到端验收（不得标成已验证）；
- **Read-only**：只读投影/静态方法论模板，不提供可写入按钮，且显示只读徽章；
- **Unavailable**：依赖缺失、超时或错误时禁用并展示明确原因，不允许静默空白。

生产界面不得把 `Mock / Demo` 混入真实业务路径。静态学习方法论模板须独立分区并标注
“Read-only 模板 · 不代表当前学习状态”。

## 4. 审批与执行

- 所有跨实体提案统一渲染为 Impact Proposal Card：影响实体、前后值、风险、理由、
  evidence_refs、Diff 预览，以及批准 / 编辑后批准 / 驳回；
- 有副作用的操作必须显示影响范围与版本前提（`base_revision`）；stale 提案不可静默覆盖；
- 执行成功、校验通过、用户接受是三种独立状态，分别写入 ExecutionReceipt 的
  `execution_status` / `verification_status` / `accepted_status`。

## 5. 依赖故障

Runtime Health 诊断条须展示 Cairn、Agent Relay、UOS 数据目录、桥接、Ledger、触发器
与模块注册表的连通状态；缺失或超时显示 `Unavailable / Stale / Degraded`，不得以空白
页面代替错误状态。

## 6. 领域入口与占位边界

- 固定领域栏提供 `Home / Research / Learning / Video / Code / Doc / Workflows` 直接入口。
  Research 与 Learning 使用真实任务状态；Video / Code / Doc 在本轮只提供任务与进度骨架，
  明确显示 `Unavailable · TaskHandler 尚未接入`，不得放置看似可执行的假按钮。
- `Workflow Inspector` 按 `Step + Executor` 展示，节点名称来自运行数据而不是前端写死；
  旧六节点 `nodes` 继续兼容，新运行同时写通用 `steps[]`。
- Learning 任务执行区只展示已批准账本中的任务、segmented blocks、Critic 结果、
  preparation artifact 与 ExecutionReceipt；静态 knowledge tree/route/weekly 模板只出现在
  Guide 的 `Read-only 模板` 区域。
- Today 的 Learning 闭环条是 `/api/workspace/learning-loop` 的 mtime 缓存读模型。它不读取
  `codex-planner.db`，也不以 Canvas 通知或 agent 提案替代用户批准。
