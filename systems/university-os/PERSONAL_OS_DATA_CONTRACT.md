# PERSONAL_OS_DATA_CONTRACT —— 三方 + Agent 的字段级权威契约

> 版本 **v1**（2026-10-12）｜ 依据：**实际读过三个项目的代码**（Cairn `v1.2.0` `92727a6`、
> University OS 当前工作区、Pigeon `<PERSONAL_OS_ROOT>\pigeon` 当前配置）
> 配套文档：[PERSONAL_OS_WORKFLOW_BLUEPRINT.md](PERSONAL_OS_WORKFLOW_BLUEPRINT.md)（架构与计划）
> 既有契约（不重复，只引用）：Cairn `contracts/*.schema.json`（15 个）、UOS `CAIRN_UOS_DATA_CONTRACT.md`、Pigeon `contracts/*.schema.json`（8 个）

---

## 0 · 三条总规则（所有字段都适用）

1. **一件事只有一个权威**。任何字段若出现两个"可写方"，就是设计错误；本契约里每个字段都只标一个权威。
2. **Agent 的输出永远不是事实**，是**提案/估计/摘要**；它写进系统时必须带 `source=agent` + 非 `CONFIRMED` 的置信度。
3. **跨项目关联靠稳定外部 ID，不靠"再存一份"**。谁的数据谁维护；另一边只存**引用**。

---

## 1 · 权威来源总表

| 领域 / 字段 | 权威来源 | 谁能写 | 谁能读 | 冲突规则 |
| --- | --- | --- | --- | --- |
| **任务**（title / status / due_at / priority / tags / project 归属） | **Cairn**（它的 SQLite `tasks` 表） | 只有 Cairn（UI / 它自己的 API） | 全部（UOS 只读、Pigeon 只读、Agent 只读） | 以 Cairn 为准；UOS 若不同意 → 写"评估"，**不改 Cairn** |
| 任务完成**评估**（DONE/PARTIAL/BLOCKED/UNKNOWN）+ 依据 | **University OS** | 只有 UOS（由证据 + 完成判据推出） | 全部 | 与 Cairn 状态不一致时**两个都显示**，并注明"评估不改变状态" |
| **日历 / 日程**（事件、上课、作息块） | **Cairn**（`events` + ICS 导出 + iCloud 同步） | 只有 Cairn（及其同步目标） | 全部 | 以 Cairn 为准 |
| **习惯 / 专注记录**（habits / habit_logs / focus） | **Cairn** | Cairn | 全部 | —— |
| **通知**（系统提醒、已触发/已重复） | **Cairn**（`notifications` 表 + `markFired`） | Cairn（**以及 Pigeon 的 `notify.kind=cairn` 通道**，走 Cairn 的 API） | 全部 | 同一通知只记一次；重复周期由 Cairn 判定 |
| **个人 Context / Memory**（身份、偏好、目标、约束、事实、决定） | **University OS**（`personal/store/context.json`、`memory.json`） | UOS（且 `confirmed` 必须由**人**写；Agent 只能 propose） | 全部 | 冲突进入 `CONFLICTED` 并存，**不静默覆盖** |
| **长期目标 / 项目 / 机会** | **University OS** | UOS（人确认） | 全部 | 同上 |
| **完成判据**（completion_criteria） | **University OS** | UOS（人或经批准的 Agent 提议） | 全部 | —— |
| **证据 / 事件日志 / 审计** | **University OS** | 只有对应适配器与 UOS 自身（append-only） | 全部 | 事件不可改、不可删；冲突进 `CONFLICTED` |
| **Agent 会话**（做了什么、看了什么、产生什么证据） | **University OS** | UOS | 全部 | —— |
| **审批 / 权限**（pending → approved → used/denied） | **University OS**（绑定动作指纹） | 只有**人**（`perm approve` / UI 确认） | 全部 | 一次一用；不匹配即拒 |
| **邮件**（原始正文、附件、Message-ID、执行结果） | **Pigeon**（`pigeon.state.sqlite3` + 邮箱本身） | Pigeon | UOS **只读**（按需同步信封/附件元数据） | 以邮箱与 Pigeon 记录为准 |
| **远程执行结果** | **Pigeon**（msgid → 结果） | Pigeon | UOS 只读（转成证据） | —— |
| **睡眠** | **⚠️ 目前没有权威来源**（见 §5） | —— | —— | 任何"睡眠推断"必须标 `INFERRED`，不得当事实 |
| **文件 / Git / 授权媒体（本地库）** | **各自的源头**（文件系统、Git 仓库、注册目录） | 源头自己 | UOS 只读（Evidence / Resource） | 以源头为准 |

---

## 2 · 跨项目标识（stable references）

**问题**：三边的 id 规则不同；Cairn 的 `/api/mcp/tasks` 不返回 id，但 **`/api/state` 带真 id**
（2026-10-12 复核：198/198 条都有 uuid；原稿写的"没有稳定 id"**已被这条实测推翻**，
Phase 10A 实测）。要"跨项目关联而不复制"，必须统一引用格式。

### 2.1 统一外部引用格式（本契约新增）

```
ext:<system>:<kind>:<local_id>
```

| system | kind | local_id | 现状 |
| --- | --- | --- | --- |
| `cairn` | `task` | **数据库真 id**（uuid，取自 `/api/state`） | ✅ 稳定（2026-10-12 复核：198/198 条都有 id；只有接口不给 id 时才退回标题哈希） |
| `cairn` | `event` | Cairn 事件 id | ✅ 稳定 |
| `cairn` | `notification` | Cairn 通知 id | ✅ 稳定 |
| `uos` | `task` / `project` / `opp` / `goal` | `task_…` / `proj_…` / `opp_…` / `ctx_…` | ✅ 稳定 |
| `uos` | `evidence` / `event` / `session` | `ev_…` / `evt_…` / `sess_…` | ✅ 稳定 |
| `pigeon` | `mail` | `Message-ID` | ✅ 稳定（Pigeon 已按它去重） |
| `pigeon` | `job` | 作业名（配置里的 `jobs[].name`） | ✅ 稳定 |
| `pigeon` | `digest` | 归档文件名（`digests/YYYYMMDD-*.md`） | ✅ 稳定 |

**规则**：

1. UOS 侧引用 Cairn 任务时用 `ext:cairn:task:<uuid>`（真 id），并同时存 `title_snapshot` + `observed_at`
   （便于复核"当时这条指的是谁"）；**只有接口没给 id 时才退回标题哈希**，并在 `id_basis` 里写明；
2. **不允许**为了"好关联"而在 UOS 里再建一份 Cairn 任务；
3. 将来 Cairn 若给任务 id（或我们给它加一个 `ext_id` 列），把 `cairn:task` 的 `local_id` 换成真 id，
   旧引用保留在 `legacy_refs` 里。

---

## 3 · Workflow 运行记录契约（§三 的统一 job 字段）

统一 Runner 每跑一次，写一条 `uos.workflow_run.v1`（落在 UOS：`personal/store/workflow_runs.json`
或 `personal/outbox/runs/`，**append-only**）：

```jsonc
{
  "schema": "uos.workflow_run.v1",
  "job_id": "wfrun_<ulid>",              // 唯一；幂等键 = hash(workflow_name + scheduled_at)
  "workflow_name": "morning_review",     // 见 blueprint §5 的七个名字
  "trigger": "schedule|manual|event|mail",
  "scheduled_at": "2026-10-13T07:00:00+08:00",
  "started_at": "…", "finished_at": "…", "duration_ms": 1234,
  "input_snapshot": { … },               // 这次用的输入（有上限，不含敏感原文）
  "sources_checked": [{ "source": "git:cairn", "status": "ok|stale|unavailable", "as_of": "…" }],
  "data_freshness": { "state": "fresh|stale", "stale_sources": [], "unavailable_sources": [] },
  "agent_runtime": { "kind": "deterministic|codex-exec|llm-cmd", "name": "…", "model": null },
  "tools_called": ["uos.state.get", "…"],
  "actions_proposed": [{ "kind": "notify|calendar_block|task_update", "target": "…", "approval": "green|yellow|red" }],
  "evidence_created": ["ev_…"],
  "report_path": "personal/outbox/morning-20261013.md",
  "status": "done|failed|skipped|partial|blocked",
  "error": null, "retry_count": 0,
  "approval_state": "none|pending|approved|denied",
  "idempotency_key": "morning_review@2026-10-13T07:00+08:00"
}
```

**幂等**：`idempotency_key` 相同 → 第二次直接 `skipped(duplicate)`，不重复发通知、不重复写证据。
**超时**：`timeout_sec` 默认 900；超时 → `status=timeout`（记在 `error`）并释放锁。
**重试**：只对 `network|timeout|tool-failed` 重试，最多 2 次，退避 1/5 分钟；`blocked`（等审批）**不重试**。

### 3.1 · Day 3 runtime control extension

The workflow ledger remains append-only in
`store/workflow_runs.jsonl`.  The long-running workflow control plane adds:

- `store/workflow_runtime.json`: active claim, lease/process identity,
  consecutive failure count, `CLOSED|OPEN`, next retry time, recovery
  generation and the last projected receipt reference;
- `store/workflow_attempt_receipts.jsonl`: one immutable
  `uos.workflow_attempt_receipt.v1` row per attempt;
- `store/workflow_logs/`: bounded, redacted logs referenced by receipt, never
  exposed as an unrestricted UI path.

The world-observation workflow is single-flight by stable workflow reference.
A restart marks an unverifiable active process `INTERRUPTED` and
`TERMINATION_UNCONFIRMED`; it never replays it automatically.  Three
consecutive retryable failures open the circuit.  Manual recovery is a new
generation with a recorded principal, reason and prior circuit state; old
receipts remain available.

---

## 4 · 写入边界（谁能改什么）

| 动作 | 允许自动？ | 需要什么 | 落到哪 |
| --- | --- | --- | --- |
| 读 / 汇总 / 生成报告 / 生成草稿 | ✅ 自动 | 无 | UOS outbox（不写 Cairn） |
| 写 UOS 的 Evidence / Event / Session | ✅ 自动 | 适配器或 Agent 动作 | 只追加 |
| **写 UOS 的 Context / Memory / Goal / 判据** | ❌ | 人确认（`propose … confirm`） | UOS |
| **改 Cairn 任务状态 / 新建任务** | ❌ 默认 | 人在 UI 里做，或走 UOS 权限层 + 明确配置的 scope | Cairn |
| 写 Cairn 日历（block 时间） | ⚠️ 仅**已配置的**范围内 | 明确的日历/时间段白名单 + 可撤销 | Cairn |
| 改 Apple Music 歌单等私人媒体 | ⚠️ 仅明确配置后 | 单独授权（本阶段不做） | 那个服务 |
| 发邮件 / 对外发布 / Pigeon 远程执行 | ❌ 自动 | 权限层 RED：逐次人工确认 | Pigeon |
| 删除 / 付费 / 下载授权不明的内容 | ❌ | 权限层 RED | —— |

**禁止清单**（写进 UOS 的既有约束，不变）：Agent 不得伪造用户确认、不得伪造外部来源
（Phase 9：保留来源与事实类事件一律拒收）、不得绕过 Permission Gate、不得把推断写成 `CONFIRMED`。

---

## 5 · 真实数据入口与未知项

| 需要的数据 | 从哪来 | 现状（实测） |
| --- | --- | --- |
| 任务 / 日程 / 通知 / 习惯 / 专注 | Cairn SQLite（`store.mjs`）+ `/api/state`、`/api/mcp/*` | ✅ 有，161 条任务量级（含未完成 155，见 Phase 10A 实测） |
| 邮件（原始） | Pigeon（IMAP 轮询 + `pigeon.state.sqlite3`） | ✅ 有；UOS 侧邮箱来源仍是 `unavailable`（只等一个导出目录/接口） |
| 本地文件 / Git / 授权媒体 | 各源头 | ✅ 有（UOS Source Registry，10 个来源） |
| Agent 会话 / 证据 / 审计 / 审批 | UOS | ✅ 有 |
| 论文 / arXiv 候选 | Cairn connector（`data/connector-cache`、`for-agents`） + Pigeon 作业 `source.type=planner` | ✅ 有；Pigeon 每周作业已产出 4 期（见 blueprint §2.6） |
| **睡眠** | —— | ❌ **没有来源**。Cairn 只有 habits/focus/免打扰偏好；Pigeon 无相关字段；UOS 只有一条"每天睡够 7 小时"的**约束**（context），不是观测 |
| Canvas / 课程平台 | Cairn connector（`net:canvas`） | ✅ 有（connect-wizard / capabilities） |
| 手机 / 平板状态 | Cairn 移动端 + Bark 通道；UOS 设备注册表 | ⭕ 部分（Cairn 侧可用，UOS 侧设备队列没人写） |
| 模型花费（三边口径） | Cairn/Pigeon/UOS **各自**有价格表与预算逻辑 | ⚠️ 口径相同但**三份实现**：Cairn `lib/peak.mjs`、Pigeon `budget`、UOS `cost.py`（见 blueprint §10 的收敛项） |

### 5.1 睡眠的三条可选入口（按"诚实度"排序）

1. **人手动记**（最诚实）：Cairn 有 `habits` / `habit_logs` 表 → 加一个 `睡眠` 习惯，每天一条。
   立刻可用，零新数据源，且是真事实。
2. **活动推断**（标 `INFERRED`）：从"最晚一次活动时间"（Cairn focus 记录 / 移动端访问 / Git 提交）
   推"大概几点睡"。可用于**调整计划**，**不得**当作健康事实，也不得写进 Context 的 `CONFIRMED`。
3. **外部设备**（需要授权）：手环/手表/手机健康数据导出 → 需要明确授权与格式约定，本阶段**不做**。

> 契约层面：**只要 `sleep` 没有来源，`sleep_adaptive_planning` 就必须以 UNKNOWN 开场**，
> 输出"今天按常规作息排，睡眠数据未知"这种**诚实降级**，而不是编一个睡眠时长。

---

## 6 · 降级与"不知道"的语义（三边统一）

| 情形 | 契约要求 | 现有支撑 |
| --- | --- | --- |
| 来源不可用 / 离线 | 显式 `unavailable` + 原因；**不等于"没有"** | Cairn `connector-errors`；UOS `freshness`（never/stale/offline/permission_denied/error）；Pigeon `--doctor` |
| 数据过期 | 显式 `stale` + `as_of`；报告中注明 | UOS `data_freshness`；Cairn connector `max_stale_hours`（Pigeon 作业里已用） |
| 冲突 | **并存 + 标记**，等人裁决 | UOS `CONFLICTED`；Pigeon 按 Message-ID 去重；Cairn 无对应概念 → 落在 UOS |
| 推断 | 标 `INFERRED` / `estimate`，并给依据 | UOS（Phase 4/9 已强制） |
| 未验证的能力 | 写"未验证/待配置"，**不写"已完成"** | 本契约 §5 与 blueprint §2 的清单 |
