# PERSONAL_OS_WORKFLOW_BLUEPRINT —— 三个项目 + 外部 Agent 的统一工作流蓝图

> 版本 **v1**（2026-10-12）｜ 本阶段**只做审计与方案收敛**：没改任何项目代码，没动任何真实个人数据。
> 审计依据：**读过三个项目的代码与配置**（Cairn `v1.2.0` `92727a6`、University OS 当前工作区、Pigeon `<PERSONAL_OS_ROOT>\pigeon`）——
> 每条"已实现"都能指到文件与行；没有一条是"计划当既有"。
> 配套文档：[PERSONAL_OS_DATA_CONTRACT.md](PERSONAL_OS_DATA_CONTRACT.md)（字段级权威）、
> `CAIRN_UOS_*.md`（Phase 10A 显示层集成）

---

## 0 · 一句话

**三边已经有足够多的零件：Cairn 有调度器与通知，UOS 有证据与评估，Pigeon 有邮件与无人值守执行。
缺的不是能力，而是"一根把它们串起来的轴"** —— 那就是本蓝图要定义的 **Workflow Runner**：
一个**只在 Cairn 侧存在的定时器**，按固定契约调用 UOS / Pigeon，并把每次运行写成可审计的一条记录。

---

## 1 · 最终架构图

```
                    ┌──────────────────────── Agent（Codex 外壳 + 模型）────────────────────┐
                    │  推理 / 规划 / 评分 / 摘要 / 草稿 —— **不是**任何事实的权威          │
                    │  两种形态：① 交互式（人在场）  ② 无人值守（Pigeon 的 codex exec）   │
                    └───────────────┬───────────────────────────────┬───────────────────────┘
                                    │ (只读工具面 + 提案)            │ (无人值守：邮件触发)
   ┌────────────────────────────────┴───────────────┐   ┌───────────┴──────────────────────┐
   │  University OS（个人上下文与账本）             │   │  Pigeon（通信与远程执行）        │
   │  Context/Memory/Goals/Projects/Opportunities   │   │  邮件 IMAP↔SMTP、白名单、去重    │
   │  Evidence/Events/Completion/Sessions/Audit     │   │  作业调度（每周论文精选已运行）  │
   │  Permission（动作指纹、一次一用）              │   │  预算护栏、附件、回信、远程执行  │
   │  只读显示面（Phase 10A：7 个视图）             │   │  notify → Cairn（kind=cairn）    │
   └───────────────┬────────────────────────────────┘   └───────────┬──────────────────────┘
                   │ 只读 CLI / MCP（白名单）                       │ 受控执行（RED 需人确认）
   ┌───────────────┴────────────────────────────────────────────────┴──────────────────────┐
   │  Cairn（信息汇总 + 任务日历 + 现有 UI + **唯一调度器**）                              │
   │  tick 作业表（每分钟）: digest(07:00/21:00) · ddl · preclass · autopush · backup …    │
   │  job_runs 表（ok/failed/时长/摘要）· 免打扰与专注静音 · 通知（本机 + Bark + 邮件）    │
   │  模块体系：view / gadget / connector / processor（**job 档未接线**，见 §2.8）        │
   └──────────────────────────────────────────────────────────────────────────────────────┘
                                    ▲
                      新增（本蓝图）：Workflow Runner —— 一条作业，按契约调用 UOS/Pigeon
```

**方向纪律**：Cairn 是**唯一的定时器与唯一的通知出口**；UOS 是**唯一的账本与评估方**；
Pigeon 是**唯一的对外通道与无人值守执行方**；Agent 只产出**提案与草稿**。

---

## 2 · 已有 vs 缺失（逐项审计，五档分类）

图例：✅ **已实现且已实际运行** ｜ 🟡 **已实现但尚未实机验证** ｜ 🟠 **部分实现** ｜ ❌ **完全缺失** ｜ ⛔ **被其他能力阻塞**

### 2.1 统一 Workflow Runner（§三 的骨架）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 定时器（每分钟 tick + 作业表） | ✅ | Cairn `server.mjs` L838–880：作业 = `{name, due(), run()}` |
| 运行记录（ok/failed/时长/摘要） | ✅ | Cairn `lib/job-runs.mjs` + `job_runs` 表 + `GET /api/job-runs`；保留 90 天/2000 条 |
| 幂等 | ✅（Cairn 侧） | 例：`autopush` 内部 10 分钟节流；`preclass` 60 秒节流；DDL"每档只响一次" |
| 免打扰/静音（含"重要例外"） | ✅ | `notifTick` + `notifyGate({quiet, focusRows})` |
| 超时 / 重试 / 断网恢复 | 🟠 | Cairn：`course-sync` 有"重试下载"、`backup` 到点才跑；**统一超时与退避策略没有**（UOS `workflow_run` 契约是新的） |
| 交互式 vs 无人值守的区分 | ❌ | 没有这个概念；`codex exec` 只在 Pigeon 里被调用 |
| 统一 job 记录（含 `tools_called` / `actions_proposed` / `approval_state`） | ❌ | Cairn `job_runs` 只有 ok/时长/摘要；UOS 没有 run 记录（只有 session 与 audit） |
| 跨项目 job 编排（一条作业按顺序调 UOS → Pigeon → Cairn） | ❌ | 今天不存在；`digest` 只在自己进程内做 |

### 2.2 睡眠感知与自适应排期（功能 1）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 睡眠数据源 | ❌ **没有** | Cairn 只有 `habits`/`habit_logs`/`focus`/免打扰偏好；Pigeon 配置无相关键；UOS 只有一条"每天睡够 7 小时"的**约束**（不是观测） |
| 作息块（早读/娱乐）在日历里 | ✅ | Cairn `lib/ics.mjs`：`categories: '作息'`，且"作息块遇假期照常保留" |
| 按作息调整计划 | 🟠 | Cairn 有 `daily`（18:00 开工）、`ddl` 分档；**没有"根据昨晚睡了多久改今天的安排"** |

→ **结论：功能 1 的"感知"部分是 ⛔ 被数据源阻塞**；"自适应排期"必须先解决数据入口（见契约 §5.1 的三条路）。

### 2.3 晨报：昨日实际表现 + 今日计划调整（功能 2）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 早报（07:00 邮件 + 今日页） | ✅ | Cairn `digest` 作业 → `sendDueDigests` → `digestRoutes.makeBrief(kind)`；今日页 gadget：`priority-feed`(order1) / `daily-brief`(order2) |
| UOS 侧"晨间"工作流（确定性） | ✅ | `python run.py morning`（七个工作流之一），输出"今日最重要的几件事 + 风险 + 缺口" |
| UOS → 今日页 | ✅（Phase 10A） | `modules/uos-today` 摘要卡片（≤3 条 + 理由 + 来源） |
| "昨日**实际表现**"（完成/未完成/为什么） | 🟠 | UOS `evening` 有日回顾；但**没有跨日对比**（昨天的计划 vs 实际） |
| "今日**计划调整**"（改排期） | ❌ | 没有"把调整写回 Cairn 日历/任务"的路径（写操作还没接） |

### 2.4 晚报：通知 + 科研机会 + 可编辑回复草稿（功能 3）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 晚报（21:00） | ✅ | 同 `digest`（kind=evening） |
| 重要通知汇总 | ✅ | Cairn `notifications` 表 + `notifTick`；免打扰期间"攒着，结束补弹" |
| 科研机会发现 | 🟠 | UOS 有 `opportunity` 工作流 + 4 条机会记录；Pigeon 有每周论文精选；**没有"把机会汇进晚报"** |
| **可编辑回复草稿** | ❌ | 三边都没有草稿概念（Pigeon 只做"执行并回信"，没有"给人改的草稿"） |

### 2.5 专注时段后的进度检测 + 剩余紧急任务（功能 4）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 专注记录（番茄/专注） | ✅ | Cairn `store.listFocus()`、`habits` 视图、`notifyGate` 用 focus 判断静音 |
| 专注结束的**事件**能被程序拿到 | 🟠 | 有 focus 数据，但没有"专注刚结束"的作业/回调 |
| 进度检测（做了什么 / 还剩什么紧急） | ❌ | 没有 |

### 2.6 自设任务的监督、完成判定与计划修正（功能 5）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 任务本体 | ✅ | Cairn `tasks` 表（实测 155 条未完成） |
| 完成判据 + 评估（不靠"用户说完成"） | ✅ | UOS `COMPLETION_MODEL.md` + `task evaluate` / `task why` + `evaluator` |
| 证据层（文件/Git/邮件/日历/设备） | ✅ | UOS 10 个来源、472 条证据（Phase 5 实测） |
| 定时"监督"（每天自动评估 + 提示） | ❌ | 没有定时器会去跑评估；要人手动 `task evaluate` |
| 计划修正（逾期 → 改期/降级） | ❌ | 没有写回 Cairn 的路径 |

### 2.7 每周兴趣推荐 / 资料库整理 / 授权资源归档（功能 6）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 每周论文精选（**已经在跑**） | ✅ | Pigeon 作业 `每周论文精选`（SUN 16:00，`source.type=planner` + `query.source=arxiv`，`min_items=1`，`max_stale_hours=24`）；已归档 4 期：`digests/20260914|0920|0927|1011-每周论文精选.md` |
| 兴趣画像 | 🟠 | Cairn `filter-profile`（分析偏好）+ `learning-hub`；UOS 有 `interests` 上下文与机会评分 |
| 资料库整理 | 🟠 | UOS 本地媒体库索引（671 文件/60.5GB，Phase 7）+ `attach` 附件归位插件；**没有"每周整理一次"的作业** |
| 授权资源归档 | 🟠 | 葡萄（PT）通道只读、需浏览器递页面；Apple Music **没有接** |

### 2.8 其它与调度相关的关键事实（会决定怎么做）

| 事实 | 状态 | 影响 |
| --- | --- | --- |
| Cairn 模块 `kind: job` 在契约里有，但**没有加载器**（全仓无 `entry.server` 接线，也没有任何 job 模块） | ❌ 未接线 | 要加定时作业，今天只能改 `server.mjs` 的作业表 —— 这是**第一件要收敛的事**（§10 Phase 1） |
| Pigeon 有**自己的**作业调度（`job_due`/`run_due_jobs`，`job_last:<name>` 防重跑） | ✅ | 与 Cairn tick **功能重叠** → 必须划清：Cairn 管"本机桌面作业"，Pigeon 管"邮件投递类作业" |
| Pigeon 可被 CLI 单次触发 | ✅ | `--once`（收信一轮）、`--run-job`（跑指定作业）、`--dry-run`、`--status`、`--budget` |
| Pigeon 的无人值守执行 = `codex exec` | ✅ | `agent.new_args = codex exec --skip-git-repo-check -C {workdir} -s workspace-write --json -o {lastfile} -`，`timeout_sec=1800` |
| Pigeon 有预算护栏 | ✅ | `budget`: per_task/daily/weekly + 高峰×2 价格表（与 UOS `cost.py`、Cairn `lib/peak.mjs` **同口径、三份实现**） |
| Pigeon 能写 Cairn 通知 | ✅ | `notify.lines[].kind = cairn` |
| UOS 有自己的成本闸门（三态） | ✅ | Phase 9 `cost.gate()`（ok/over_limit/unavailable，核验不了就保守拒绝执行） |
| UOS 没有定时器（设计如此） | ✅ | `cli.py` 无 cron/schedule 字样；工作流全部按需调用 |

---

## 3 · 四个组件的职责表

| 组件 | 是 | 不是 | 权威数据 | 对外接口 |
| --- | --- | --- | --- | --- |
| **Cairn** | 信息汇总、任务/日历/通知的真实来源、**唯一调度器**、UI | 不是账本、不做评估、不存 Agent 会话 | 任务、日程、通知、习惯、专注、信息流 | HTTP API（`/api/*`）、`/api/mcp/*`、模块体系、`bin/cairn.mjs` |
| **University OS** | 个人上下文与账本、证据与评估、权限与审计 | **不是 Agent**、不做定时、不直接对外发消息 | Context/Memory/Goal/Project/Opportunity/Evidence/Event/Session/Audit/审批 | `run.py api|integration|<workflow>`、MCP stdio（21 个 `uos.*`） |
| **Pigeon** | 以邮件为通道的通信与远程执行、邮件侧作业 | 不保存个人状态、不做评估 | 邮件与执行结果 | `pigeon.py --once|--loop|--run-job|--status|--budget|--dry-run` |
| **Agent** | 分析、规划、评分、摘要、草稿（**提案**） | 不是事实来源；不能自己确认、不能绕过权限 | 无 | 只读工具面 + `propose`（写必须经人确认） |

---

## 4 · 数据权威来源

**见 [PERSONAL_OS_DATA_CONTRACT.md](PERSONAL_OS_DATA_CONTRACT.md)**（字段级总表 + 跨项目引用格式 + 写入边界）。
这里只重复三条最容易踩的：

1. **任务状态在 Cairn**，UOS 只能给"评估"；两者不一致时**两个都显示**。
2. **Agent 的输出永远是提案**：进 UOS 走 `propose → confirm`，进 Cairn 走 UI 或权限层。
3. **跨项目靠引用不靠复制**：`ext:cairn:task:<hash>`（暂时用标题哈希）、`ext:pigeon:mail:<Message-ID>`、`uos task_…`。

---

## 5 · Workflow 契约（§四 的十二个字段）

### 5.1 公共契约（七个 workflow 都遵守，下面不再重复）

| 字段 | 统一规定 |
| --- | --- |
| **Trigger** | 由 Cairn 作业表触发（`schedule`）或人工（`manual`）；**不允许** UOS/Pigeon 各自再建定时器 |
| **Required inputs** | `run_id`（幂等键）、`as_of`、`data_dir`（UOS 个人数据目录）、`timeout_sec` |
| **Context selection** | **只取需要的**：UOS `integration` / `agent_context`；上限：摘要 ≤3 条建议、证据 ≤50 条 |
| **Agent tasks** | 一律"分析/排序/起草"，**不产出事实**；无模型时降级为确定性规则（UOS 七个工作流已如此） |
| **Output schema** | 报告 = Markdown（人读）+ `uos.workflow_run.v1`（机器读，见数据契约 §3） |
| **Evidence** | 每次运行**至少**写一条 AgentAction 证据（谁、何时、跑了什么、结果） |
| **Approval level** | 读+汇总 = GREEN（自动）；任何写 = YELLOW/RED（见 §8） |
| **State updates** | 只写 UOS 自己的 Session / Evidence / Event / Audit；**不写** Cairn 的任务与日历（除非走 §8 授权通道） |
| **Notification channel** | **只有 Cairn**（本机通知 + Bark + 既有邮件 digest）；UOS 产出经 Cairn 露出 |
| **Failure behavior** | 失败 → 写 `status=failed` + 原因，不静默；来源不可用 → 明确"未知"；等审批 → `blocked` 且**不重试** |
| **Evaluation criteria** | ① 每次运行都有 `workflow_run` 记录；② 每个结论都能追到 source/basis；③ 幂等；④ 无数据时输出 UNKNOWN 而非编造 |

### 5.2 七个 workflow

| # | workflow | Trigger | 权威输入（谁的数据） | Agent 任务 | 输出 | 审批 | 通知 | 写回 | 失败行为 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `sleep_adaptive_planning` | 每天 06:45 | 睡眠记录（**暂无来源**）、Cairn 日历/任务、UOS 约束 | 排期建议（不自动改日历） | 建议排期 + **睡眠未知声明** | GREEN；改日历 = YELLOW | Cairn 今日页 + 07:00 早报 | 无 | 无睡眠数据 → 常规作息 + 明确 UNKNOWN |
| 2 | `morning_review` | 每天 07:00（Cairn digest 时点） | Cairn 今日日程/到期任务 + UOS 状态/目标/机会/证据 | 昨日 vs 今日对比、挑 3 件最值得做的、说明理由 | 早报（邮件 + 今日页卡片） | GREEN | Cairn 邮件 digest + 今日页 | 无 | Cairn 离线 → 用 UOS 数据出"降级早报"并标注 |
| 3 | `evening_opportunity_review` | 每天 21:00 | Cairn 通知/今日变化 + UOS 机会与证据 + Pigeon 新邮件摘要 | 汇总通知、挑机会、**起草回复** | 晚报 + 草稿（供人改） | GREEN（只出草稿）；**发送 = RED** | Cairn 邮件 digest | 无 | 邮件源不可用 → 明确"邮件未纳入" |
| 4 | `focus_session_review` | **事件型**：每 30 分钟查一次"刚结束的 focus" | Cairn focus/habit_logs + UOS 任务与判据 | 这段做了什么、还差什么、下一件最紧急的 | 一条短提示（≤3 行） | GREEN | Cairn 本机通知（受免打扰约束） | 无 | 判断不出进度 → **不打扰** |
| 5 | `task_supervision` | 每天 12:00 与 20:00 | Cairn 任务（逾期/临近）+ UOS 判据与证据 | 评估活跃任务（DONE/PARTIAL/BLOCKED/UNKNOWN）、指出卡点 | 监督清单 + 建议（改期/拆分/放弃） | 只读评估 GREEN；改 Cairn 任务 = YELLOW | Cairn 本机通知（只发有变化的） | 默认无 | 无判据的任务 → UNKNOWN + 提示补判据 |
| 6 | `weekly_interest_recommendation` | 周日 16:00（**Pigeon 作业已在跑**） | Pigeon 作业源（planner/arxiv）+ Cairn 兴趣画像 + UOS 兴趣上下文 | 挑候选、说明"为什么是这些" | 每周精选（邮件 + 归档） | GREEN | Pigeon 邮件（已有）+ Cairn 归档 | 无 | 候选 < `min_items` → 不发空信（作业已如此） |
| 7 | `weekly_academic_research_review` | 周日 20:00 | Cairn 课程/学习区 + UOS 科研领域视图 + 证据 + 机会 | 本周学业/科研进展、偏离、下周调整 | 周报（Markdown + 页面） | GREEN | Cairn 邮件 + 页面 | 无 | 证据不足 → 明确列出缺口 |

### 5.3 调用顺序（一条作业内部的固定流水线）

```
1  取数        UOS integration 视图（只读） + Cairn /api/state（只读，走现成 API）
2  看新鲜度    过期/不可用 → 记录并在报告里写明（不猜）
3  选上下文    UOS agent_context（最小必要集，带 unknowns/conflicts）
4  分析        Agent（可选）或确定性规则；产出**提案**，不产出事实
5  落账        UOS：Session + Evidence(AgentAction) + workflow_run
6  出报告      UOS outbox（Markdown）→ 交给 Cairn 显示/发送
7  通知        Cairn notify / Pigeon 邮件（受免打扰与审批约束）
8  等确认      任何写操作（改任务/日历/发信）→ 权限层；UI 里由人点
```

> **顺序不可颠倒**：先落账再通知。否则"通知发出去了、账上没有"——这正是要避免的。

---

## 6 · 定时策略（§三：不重复造定时器）

### 6.1 唯一调度器 = Cairn 的 tick

| 事实 | 说明 |
| --- | --- |
| 位置 | `server.mjs` 作业表（L838–880），每分钟 tick |
| 现有作业 | `schedule-audit` / `semantic` / `digest`(07:00,21:00) / `autopush` / `preclass` / `icloud` / `course-sync` / `backup` / `ddl` / `lab-deadlines` / `daily`(18:00) |
| 记录 | 每次真跑写 `job_runs`（ok/failed/时长/摘要），`GET /api/job-runs` 可查，保留 90 天 |
| 节流先例 | 作业自带 `due()`：`autopush` 10 分钟、`preclass` 60 秒、DDL 每档一次 |
| 免打扰 | `notifyGate`：安静时段/专注时不打扰（重要例外可破例）—— 新 workflow 的通知要复用 |

### 6.2 与 Pigeon 作业的分工

| 谁 | 管什么 | 为什么 |
| --- | --- | --- |
| **Cairn tick** | 本机桌面类作业：晨报/晚报汇总、任务监督、专注复盘、周报 | 常驻、离数据最近、有通知与免打扰 |
| **Pigeon jobs** | 邮件投递类作业（已是"每周论文精选"） | 本来就有作业调度 + SMTP 投递 + 归档 |
| **UOS** | **不做定时**（保持现状） | 它是账本；定时是外壳的事 |

跨边界两种接法：① Cairn 作业 → `python run.py <workflow>`（拿报告，UOS 自己落账）；
② 需要发邮件时 → Cairn 作业调 `python pigeon.py --run-job <作业名>`（**不自建 SMTP**）。

### 6.3 幂等 / 重试 / 超时 / 断网（统一规定）

| 要求 | 做法 |
| --- | --- |
| 幂等 | `idempotency_key = <workflow>@<scheduled_at>`；同键已存在 → `skipped(duplicate)` |
| 去重 | 通知层再兜一次（Cairn `markFired`；Pigeon `Message-ID`） |
| 超时 | `timeout_sec` 默认 900；子进程杀掉后记 `status=timeout`，**不重试**（避免叠加） |
| 重试 | 只对 `network/timeout/tool-failed` 最多 2 次，退避 1/5 分钟；`blocked` 不重试 |
| 断网恢复 | 记录"这一轮缺哪个来源"；恢复后**不补发**历史通知，只留在账上 |
| 审计 | 每个 run：Cairn `job_runs` 一行 + UOS `workflow_run` 一条 + UOS AgentAction 证据一条（同一 `run_id`） |

---

## 7 · Agent Runtime 限制（§三 的硬要求）

### 7.1 两种 Agent 形态（必须分清）

| | 交互式（人在场） | 无人值守 |
| --- | --- | --- |
| 形态 | Codex 桌面/CLI，用户看着 | Pigeon 的 `codex exec`（邮件触发） |
| 沙箱 | 用户当前会话 | `-s workspace-write`、`-C {workdir}`、`timeout_sec=1800` |
| 白名单 | 用户自己 | Pigeon `allow_senders` + 主题分流线 |
| 预算 | 用户自己看 | Pigeon `budget`（per_task/daily/weekly + 高峰×2），超限拒收（`#强制` 可覆盖） |
| 记录 | Codex 会话 | Pigeon `pigeon.state.sqlite3` + 回信 |

### 7.2 定时**推理**的现状：**待配置，不是已支持**

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 定时 **确定性**工作流（无模型） | ✅ 今天就能跑 | `python run.py morning/evening/weekly/…` 不需要任何模型 |
| 定时**推理**（模型参与） | ⛔ **未支持** | UOS `llm.py` 默认关闭、`UNIVERSITY_OS_LLM_CMD` 未配置；没有任何"自动启用外部模型 API"的代码 |
| 用 `codex exec` 做无人值守推理 | 🟡 机制已有、**未用于定时** | 今天只在 Pigeon 的**邮件**触发下运行；挂到定时作业上是**新决定**（要定预算、沙箱与可跑的 workflow） |

**规定（写死）**：

1. 本蓝图七个 workflow **默认全部走确定性路径**，模型是可选增强；
2. 任何"定时推理"必须先由用户显式配置，并在 `workflow_run.agent_runtime` 里如实写明用了什么；
3. **不得**在无用户配置与授权的情况下自动启用新的外部模型 API；
4. 没有模型时，报告要明说"这次是规则生成的，没有模型参与"。

---

## 8 · 权限矩阵（§五）

| 动作 | 等级 | 谁批准 | 现有机制 | 本蓝图新增？ |
| --- | --- | --- | --- | --- |
| 读 Cairn API / 读 UOS / 读 Pigeon 状态 | GREEN | 自动 | Cairn 只读接口；UOS `integration` 只读面；Pigeon `--status` | 否 |
| 生成摘要 / 报告 / 草稿 | GREEN | 自动 | UOS outbox；Phase 10A 卡片 | 是（编排） |
| 写 UOS 的 Evidence / Event / Session / Audit | GREEN | 自动 | UOS append-only | 是（新增 `workflow_run`） |
| 写 UOS 的 Context / Memory / Goal / 判据 | YELLOW | **人** | `propose → confirm` | 否 |
| 改 Cairn 任务（状态/日期/优先级） | YELLOW | **人** | 需要新增"写回"通道（今天没有） | **是（Phase B3）** |
| 写 Cairn 日历（专注块/排期） | YELLOW（**限定范围**） | 人 + 配置好的日历/时段白名单 | 需要新增 | **是（Phase B3）** |
| 改 Apple Music 等私人媒体 | YELLOW/RED | 人 | 无 | 否（本阶段不做） |
| 发邮件 / 对外发布 | RED | **逐次人确认** | UOS 权限层（RED 一次一用）；Pigeon 白名单**不等于**用户确认 | 否 |
| Pigeon 远程执行 | RED | 逐次人确认 | `protocol/remote.py` + 权限层 | 否 |
| 删除 / 付费 / 下载授权不明内容 | RED | 逐次人确认 | UOS 权限层 | 否 |

**红线**（沿用既有实现，不放松）：Agent 不得伪造用户确认、不得伪造外部来源（Phase 9 已由代码拒收）、
不得绕过 Permission Gate、不得把推断写成 `CONFIRMED`（Phase 4/9 已强制）。

---

## 9 · 真实数据入口与未知项

完整表见数据契约 §5。会**卡住 workflow** 的三件事：

1. **睡眠没有来源** → workflow 1 只能诚实降级（手动记录或推断，推断标 `INFERRED`）。
2. **Cairn 任务没有稳定 id** → 跨项目关联暂用标题哈希，改标题会断链（契约 §2 有迁移方案）。
3. **邮箱在 UOS 侧仍是 `unavailable`** → 晚报里的邮件类证据拿不到（Pigeon 有数据，但 UOS 读不到）。

---

## 10 · 分阶段实现计划（每阶段可独立验收）

> 原则：**先把"轴"立起来，再一个一个挂 workflow**；每阶段都不碰真实个人数据（临时目录 + 合成数据）。

### Phase B1 — 立轴：Workflow Runner + 统一 run 记录（最小可用）

* **做什么**：UOS 新增 `workflow_run` 记录（`uos.workflow_run.v1`，append-only）+ 幂等键；
  Cairn 作业表加**一条**作业 `workflow-runner`，先只跑 `morning_review`（确定性路径）。
  若不想动 `server.mjs`，先做"只读预演 + 手工触发"的过渡版。
* **不做什么**：不接模型、不写回 Cairn、不发新邮件。
* **测试**：幂等（同键重跑 → skipped）、失败留痕、超时被杀、三处记录对齐同一 `run_id`。
* **验收**：连续两天早上各产生一条 run 记录与一份报告；`job_runs` 里看得到；重复触发不发两封。

### Phase B2 — 挂上三个"只读型"workflow

* `morning_review` / `evening_opportunity_review` / `task_supervision`（全只读 + 通知）
* **测试**：Cairn 离线时明确降级；UOS 不可用时只影响该段（复用 Phase 10A 的降级路径）；免打扰遵守。
* **验收**：一周内早晚各一封；`task_supervision` 能指出"哪些任务没有判据 → 只能 UNKNOWN"。

### Phase B3 — 接"写回"通道（唯一有权限风险的一段）

* **受限**写回：Cairn 任务改期/标签（YELLOW，UI 确认）+ 日历专注块（限定日历与时段白名单）
* **测试**：未批准的写一定不发生；批准一次一用（复用 Phase 9 动作指纹）；越界时段被拒。
* **验收**：UI 里点一次"接受建议"→ Cairn 真的变了；不点则一个字节都不变。

### Phase B4 — 睡眠（先手动，后推断）

* 第一步：用 Cairn **现成的 habits 表**加一个 `睡眠` 习惯（不加新表），workflow 1 读它；
* 第二步（可选）：加"活动时间推断"，标 `INFERRED`，只用于排期建议。
* **测试**：无记录 → UNKNOWN；有记录 → 建议随睡眠变化；推断值绝不进 `CONFIRMED`。
* **验收**：连续三天有睡眠记录时，建议排期与作息块一致。

### Phase B5 — 汇总与收敛

* `weekly_academic_research_review` + 与 Pigeon 每周论文精选打通（避免两个"每周"各说各话）；
* 三边**成本口径**收敛（现在同口径、三份实现）：至少做到"同一天三边读数一致"。
* **验收**：周报能回答"这周做了什么、哪里偏了、下周改什么"，并引用证据条数。

---

## 11 · 推荐下一项工作（只推荐一个）

### 进度（2026-10-12 晚更新）

**用户指定的优先级（2026-10-12，优先于文档顺序）**：
`2.1 > 2.5/2.6 > 2.3/2.4 > 2.8 > 2.2`
（即：先立轴 → 专注复盘与任务监督 → 晨报晚报 → 调度相关的收尾 → 睡眠放最后）

| 项 | 状态 |
| --- | --- |
| Prompt 0：审计 + 两份架构文档 | ✅ 已完成（本文件 + `PERSONAL_OS_DATA_CONTRACT.md`） |
| **Phase B1：立轴（Workflow Runner + run 记录 + 幂等/超时/失败留痕）** | ✅ **已完成** → [WORKFLOW_RUNNER_REPORT.md](WORKFLOW_RUNNER_REPORT.md) |
| 研究线 ④ 的第一半：规划质量回溯 | ✅ 已完成（桌面 `规划质量回溯_20261012.md`） |
| **Prompt 1：睡眠第一版（手动/文件 + 只建议不改日历）** | ✅ **已完成** → [SLEEP_ADAPTIVE_PLANNING_REPORT.md](SLEEP_ADAPTIVE_PLANNING_REPORT.md) |
| **§2.5 专注时段复盘 + §2.6 任务监督** | ✅ **已完成** → [FOCUS_TASK_SUPERVISION_REPORT.md](FOCUS_TASK_SUPERVISION_REPORT.md)（专注侧机制就绪、等 Cairn 产生数据） |
| **§2.3 晨报（昨日实际 + 今日调整）** | ✅ **已完成**（2026-10-13）→ [MORNING_EVENING_REPORT.md](MORNING_EVENING_REPORT.md)：跨日对比（完成/没做/**真·顺延次数**）+ 带理由的调整建议（**只建议，不写回 Cairn**，A14） |
| **§2.4 晚报（通知 + 机会 + 回复草稿）** | ✅ **已完成**（2026-10-13）→ 同上：机会汇进晚报（规则算分、排除已放弃）+ **可编辑回复草稿**（`draft`，**没有"已发送"这个状态**）+ 通知内容已备（投递待 A15）；`evening_opportunity_review`（Prompt 4）也随之落地 |
| Prompt 2：晨报 / 晚报（把 UOS 状态与证据接进 Cairn 的通知） | 🟡 运行器已能跑 `morning_review` / `evening_review`；**通知通道尚未接**（等 A14/A15） |
| Prompt 4：机会收件箱 + 可编辑回复草稿 | ⬜ 未开始（草稿机制三边都没有，属新增件） |
| **Prompt 5：每周兴趣推荐 + 资料库整理（§2.7）** | 🟢 **全链路已完成**（2026-10-13）→ [WEEKLY_INTEREST_REPORT.md](WEEKLY_INTEREST_REPORT.md) + [AUTOMATION_REPORT.md](AUTOMATION_REPORT.md)：兴趣标签、统一资料库、去重 + 每周上限、**官方目录搜索把标签变成真实曲目**、MusicKit 建/更新歌单、三个下载通道、**常设授权**（人给一次、有上限、可撤销）。要真的自动跑只需你给三把钥匙：凭据 / 常设授权 / `network on`（A22/A23） |

**下一步（按参考文档的顺序，不需要你回话）**：Prompt 2 的通知通道 → Prompt 3 → Prompt 4 → Prompt 5。

**做 Phase B1 的"立轴"**：在 University OS 里加 `workflow_run` 记录契约（+ 幂等键），
并让 **`morning_review` 走通一次完整链路**（Cairn tick 触发 → UOS 跑 → 落账 → Cairn 显示/通知）。

理由：

1. **它是所有 workflow 的共同底座**：没有 run 记录与幂等，后面每加一个都会重复踩同样的坑
   （重复通知、失败无痕、超时无人知）。
2. **现在就能跑**：`morning_review` 需要的数据全都有（Cairn 今日日程 + UOS 状态/目标/机会/证据 + Phase 10A 卡片），
   只缺"触发 + 记账"这两件小事。
3. **不碰红线**：只读 + 只写 UOS 自己的账 + 复用 Cairn 现有通知；没有写回、没有模型、没有新数据源。
4. **立即可见的产出**：第二天早上就多一份"昨天实际 vs 今天计划"，而不是又一个模块。

**开始前需要你拍板的两件小事**（其余不必问）：

* 允许我在 Cairn 的 `server.mjs` 作业表里**加一条作业**（约 5 行）吗？还是先做"不改 Cairn"的过渡版？
* `morning_review` 的通知走**已有邮件 digest**（07:00，已经在发）还是**今日页卡片**（Phase 10A 已能显示）？先做一个。
