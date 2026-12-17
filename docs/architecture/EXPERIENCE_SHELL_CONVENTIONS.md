# Experience Shell 前端控件与状态规范

本规范适用于 Cairn 的领域工作区（Research / Learning / Schedule / Collab 及后续
Video / Code / Doc）。它与 `apps/cairn/public/workspace-sdk.js` 和
`systems/university-os/schemas/workspace-*.json` 一起构成 Contract-first 约束。

## 0 · Project Task Workbench v2（2026-12-16）

`/workbench.html` 是新的共享 Project / Task 入口；下方原有的领域三栏规范保留为
Phase C 历史与兼容层，新页面以本节和
`personal-os.workspace-context.v2` / `workflow-run.v2` 为准。

- Task 是操作锚点；可用 `task_ref` 精确关联合法 Run 才进入右侧，历史缺少
  `task_ref` 的 Run 只在 Project Activity 标为 `Unlinked`。
- 新契约把四条轴分开，禁止压成一个进度徽章：
  `TaskStatus = planned | ready | in_progress | blocked | waiting_review | done | cancelled`；
  `RunStatus = queued | running | waiting_approval | succeeded | failed | cancelled | blocked`；
  `VerificationStatus = unverified | partial | verified | rejected | stale`；
  `AcceptanceStatus = pending | accepted | rejected`。
- `WorkspaceContextStore` 只保存焦点、过滤与返回路径；`ApiClient` 和按领域拆分的
  Repository 只取事实/发命令，不能改当前选中对象。
- 路由用 typed `ProjectRef(kind+id)` 与 `TaskRef(task+id)`。域名过滤或 Research/Learning
  lens 切换不清空 Ref；用户明确选另一 Task 时才清理旧 Run/Artifact 焦点。
- 三栏是 `TaskListPane` / `TaskCanvas` / `WorkflowSidePanel`。Intent 与 ChangeSet
  只在 Inbox；Formal Task List 不接受它们。无关联 Run 时显示明确空状态，不展示
  Project 检查项、失败实验或推算百分比。
- `ModuleHost` 为每次挂载创建独立 `AbortController`，卸载时 abort、调用 unmount 并执行
  cleanup；同 key 再挂载先清理旧实例，晚到的旧请求不能复活。
- 写路径只进入 owner intake / Relay inbox。用户显式创建 Task 经 Validator 入账；Agent
  自动生成的 Task 先为 Intent/Proposal，经 HITL 后入账。Receipt 的 `Verified` 不等于
  `Accepted`，回滚后旧 Artifact/Receipt 保留为 `Stale`。
- Research 内容只认显式 `target_ref` 或 owner `task_id`；Learning 只认同 `task_id` 的
  segmented blocks / preparation Artifact / Receipt。静态指南只读隔离，不是 Evidence。

### 一级入口：先任务，后功能资源

2026-12-16 的确认范围只覆盖 `Research / Learning / Video / Code / Doc / Workflows`
六个一级入口；`Home / 今日 / Calendar / Notifications` 和任务详情页继续使用原渲染器。

- 左侧领域栏仍是 `Home / Calendar / Research / Learning / Video / Code / Doc / Workflows`。
  Research、Learning 等表示任务领域，不再先显示统计卡、课程目录、文献库或素材库。
- 六个入口首屏按任务标题、上下文、截止时间、优先级、状态展示全宽任务行；第一行用当前
  最需要推进的任务强调，已完成任务默认收起，可显式展开；搜索和新建任务可用。
- Cairn 本地 operational task 与受控 Workflow Task 可以同时出现，但保留各自来源标签。
  有明确 `[科研] / [英语] / [视频] / [代码] / [文档] / [系统]` 类别的任务归入相应领域；
  没有领域证据的任务不猜测归入某个模块。
- 点击 operational task 暂时打开现有 Cairn 任务编辑器；点击 formal Workflow Task 暂时
  跳到现有任务工作区。真实软件嵌入、动态阶段和 Workflow 流程图属于后续任务详情工作，
  不在这轮一级入口里伪造。

### 第二层：点击任务进入工作面，而不是编辑元数据

任务行现在进入 `/task-detail-view.js` 挂载的 Task Workspace。顶部显示任务身份、当前真实
状态以及返回领域任务列表的出口；中央是领域工作面，右侧是 Agent Workflow。

- Cairn operational task 可以直接在当前工作面保存工作笔记、开始工作、完成或重新打开，
  走既有 `/api/tasks/:id` owner 写入；不再把“点击任务”默认解释为打开元数据编辑弹窗。
- Research / Learning / Video / Code / Doc / Workflows 各自有不同中央工作面。尚未接入
  Premiere Pro、VS Code 或 Word bridge 时，界面明确标注“外部编辑器未连接”，只给出
  真实任务上下文与工作笔记，不伪造外部应用状态、剪辑片段或代码仓库。
- formal Workflow Task 从 `/api/workspace/tasks/:id/workspace` 读取 owner 聚合。
  Research/Learning adapter 的内容继续由精确绑定填入；Task、Verification、Acceptance
  三轴分开显示，命令仍交给既有 owner inbox。
- 右侧流程图只使用 exact `task_ref` 关联 Run 的真实 `steps` / `executor` / `status` /
  `attempts` 数据。Human 节点、Agent 节点、Ability 节点用不同角色色；点击节点显示该
  记录的角色和执行状态。
- 总体阶段与细节阶段由当前 Run 的活跃/失败/最后有效节点派生，不在前端写死循环阶段。
  没有 exact Run 的 operational task 显示“尚未建立 Agent Workflow”，不用 TaskStatus
  填一张假流程图。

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
