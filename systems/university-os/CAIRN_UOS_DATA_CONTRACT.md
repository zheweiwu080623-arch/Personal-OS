# CAIRN × University OS 数据契约（Phase 10A §二 / §五）

> 版本：**v1**（2026-10-12）｜ 状态：已实现、已测、Cairn 服务端**联调通过**
> 契约的产出方：University OS（`run.py integration <view> --json`）
> 契约的消费方：Cairn 侧适配器 `data/capabilities/uos.read.mjs` → 两个 UI 模块

---

## 1 · 传输与调用形状

```
Cairn 前端
  POST /api/capabilities/invoke            （Cairn 现成路由，未改动）
       { "id": "uos.read", "input": { "view": "<白名单视图>" , …过滤器 } }
  → data/capabilities/uos.read.mjs         （适配器：白名单 + 固定 argv + 超时 + 校验）
  → spawn(python, ["-X","utf8","run.py","--data-dir",<dir>,"integration",<view>,"--json"])
  → University OS：只读视图
  ← { ok, view, source, fetched_at, os_available, duration_ms, data, freshness, unknowns, conflicts, notes }
```

### 1.1 允许的视图（**白名单**，两者都只认这些）

| view | 用途 | 允许的过滤器 |
| --- | --- | --- |
| `today_summary` | 今天最值得关注的 ≤3 项 + 截止 + 风险 | 无 |
| `status_snapshot` | 长期目标 / 项目 / 风险 / 缺口 | 无 |
| `projects_overview` | 项目与机会（含与外部任务的只读关联） | 无 |
| `evidence_list` | 证据列表 + 完成判据评估 | `task` / `subject` / `limit` |
| `evidence_detail` | 一条证据、或一个任务的"为什么" | `id`（证据）**或** `task`（任务） |
| `sessions_summary` | 最近的 Agent 会话 | `limit` |
| `health_snapshot` | 来源新鲜度 / 待批准 / 会话 / 未决冲突 | 无 |
| `views`（CLI 专用） | 列出白名单本身 | 无 |

**参数形状是白名单的一部分**（适配器在 spawn **之前**就校验，不合法直接拒绝、不起进程）：

* `id` → `^ev_[A-Za-z0-9]{4,32}$`；`task` → `^task_[A-Za-z0-9]{4,32}$`；
* `subject` → 截断到 120 字符；`limit` → 1..200 的整数；
* **任何其它键一律拒绝**（包括 `path` / `cmd` / `tool` / `url`）。

---

## 2 · 通用信封（每个视图都一样）

```jsonc
{
  "schema": "uos.integration.<view>.v1",   // 版本化契约名（消费方必须核对）
  "view": "<view>",
  "source": "University OS",               // 契约要求这个字面量
  "generated_at": "<ISO-8601 UTC>",
  "os_available": true,
  "data": { … },                           // 见下面各视图
  "freshness": { "state": "fresh|stale|…", "last_rebuilt": "…",
                 "stale_sources": [], "unavailable_sources": [],
                 "sources": [{ "source": "…", "freshness": "…", "phrase": "…" }] },
  "unknowns": ["…"],                       // **明确不知道的事**（不是装饰）
  "conflicts": [{ "kind": "context|memory|evidence", "id": "…", "text": "…" }],
  "notes": ["…"]                           // 给读者的话：口径、边界、免责
}
```

### 2.1 适配器在信封之外**再加**的字段

| 字段 | 含义 |
| --- | --- |
| `fetched_at` | 适配器拿到这份数据的时间（UI 显示的"更新时间"用它） |
| `duration_ms` | 这次子进程花了多久（用来发现"变慢了"） |
| `command` | **只记视图名**（不记完整路径，避免把本机路径带进 UI） |
| `os_available` | `false` = University OS 不可用（UI 要显示"不可用"，**不是"没有数据"**） |
| `error` / `hint` | 人话原因 + 怎么修（例如"还没配置好 → 跑 install-cairn"） |
| `problems[]` | schema 校验失败时的具体问题清单（不猜、不兜底） |

### 2.2 失败语义（三种，谁都不能混）

| 情形 | 表现 | UI 该说什么 |
| --- | --- | --- |
| OS 正常，但这一项确实查不到 | `ok:true` + `data.x` 为空 + `unknowns` 有条目 | "未知"（不是"没有"） |
| OS 侧拒绝（参数/对象不存在） | `schema=uos.integration.error.v1` + `error` | 显示原因（这是调用方的问题） |
| OS 进程起不来 / 超时 / 输出不合法 | `ok:false` + `os_available:false` + `error` | **"University OS 不可用"** + 重试 |

---

## 3 · 各视图的 `data`

### 3.1 `uos.integration.today_summary.v1`

```jsonc
{
  "date": "2026-10-12", "semester": "…",
  "focus": [{                       // ≤3 条，**按"该先看谁"排序**，不是待办清单
    "title": "…", "why": "Cairn 里已逾期 4 天",   // ← 理由必须可读
    "kind": "task_due|opportunity_deadline",
    "source": "Cairn|University OS",              // ← 谁说的
    "source_type": "EXTERNAL_TASK|LOCAL_TASK|OPPORTUNITY",
    "external_id": "cairn:<hash>|task_…|opp_…",
    "due_at": "…", "days_left": -4,
    "confidence": "MEDIUM",
    "basis": ["…"],                 // ← 依据（可追溯）
    "read_only": true
  }],
  "deadlines": [{ "title": "…", "due_at": "…", "days_left": 3,
                  "bucket": "overdue|today|soon", "source": "Cairn|University OS",
                  "external_id": "…", "status": "todo" }],     // ≤8
  "risks": [{ "title": "…", "detail": "…", "severity": "…", "source": "University OS" }],  // ≤3
  "task_sources": {
    "local":    { "label": "University OS 本地任务", "count": 0 },
    "external": { "label": "Cairn 任务（只读）", "available": true,
                  "count": 155, "queried_at": "…", "freshness": "live", "reason": null }
  },
  "conflicts": [ … ]
}
```

### 3.2 `uos.integration.status_snapshot.v1`

`long_term_goals[]`（title/id/source）· `active_projects[]`（title/id/domain）·
`constraints[]`（text）· `risks[]`（title/detail）·
`counts`（goals/projects/open_tasks/opportunities/evidence/sessions）· `last_state_build` · `semester`

### 3.3 `uos.integration.projects_overview.v1`

* `projects[]`：`id/title/domain/status/goal_id/tasks{open,done}/last_update/last_update_at`
* `opportunities[]`：`id/title/status/deadline/net_estimate/formula/basis`（**net 是估计**）
* `task_sources`：同 3.1（本地 / 外部**分开**）
* `external_task_index`：`{ "cairn:<hash>": "标题摘要" }` —— 只用于"只读关联"，不复制任务

### 3.4 `uos.integration.evidence_list.v1`

`count` · `shown`（≤50）· `items[]`：
`id/source/source_type/event/subject/timestamp/confidence/status/related_task/related_project/detail/trace{tool,id}`
· `evaluations[]`：`task_id/task_title/verdict/why/evidence_count/sources`
· `filter`：`{task, subject}`

> `subject` / `detail` 都截断（≤140 / ≤160 字符）；**不含邮件正文等原始内容**。

### 3.5 `uos.integration.evidence_detail.v1`

* 给 `id` 时：`evidence`（同上单条）+ `same_subject[]`（同主题的其它观察，≤10）+ `trace`
* 给 `task` 时：`task_id/task_title/verdict/why/criteria[]/evidence[]/sources[]/trace{tool,task_id}`

### 3.6 `uos.integration.sessions_summary.v1`

`count` · `shown`（≤20）· `items[]`：
`id/agent/request/intent/status/started_at/finished_at/tools_used/context_used/evidence_created/unresolved[]/result/trace`
· `latest`

> 记的是**可核查的事实**；不含模型的私有推理过程。

### 3.7 `uos.integration.health_snapshot.v1`

`sources[]`（id/source_type/enabled/status/available/device/detail/freshness/phrase/last_pull）·
`events` · `evidence` · `freshness` · `pending_permissions[]`（id/level/tool/action/created_at/target）·
`recent_sessions[]` · `failed_sessions[]` · `open_sessions[]` · `unresolved_conflicts[]`

---

## 4 · 字段级权威来源（§五 的落地）

| 字段 / 数据 | 权威来源 | 冲突时怎么办 |
| --- | --- | --- |
| Cairn 的任务、日程、信息流、通知 | **Cairn** | 以 Cairn 为准；UOS **不写回** |
| `task_sources.external.*`（Cairn 任务快照） | **Cairn**（UOS 只是只读转述） | 显示 Cairn 的值 + `queried_at` |
| `focus` / `risks` / `unknowns` / `evidence*` / `sessions*` / 机会评估 | **University OS** | 以 UOS 为准；标注为"评估"或"UOS 的看法" |
| 任务完成评估（DONE / PARTIAL / BLOCKED / UNKNOWN） | **University OS**（证据 + 判据推出的**判断**） | 只显示，**绝不**改成 Cairn 的任务状态 |
| 同一任务出现在两边 | 两边各有权威 | 每条带 `source` + id；**不合并成一条，也不显示成两条独立记录**（各自标来源） |
| 来源不可用 / 同步失败 | —— | 显示 **UNKNOWN / 不可用 + 原因**，**不得**当成"不存在" |

### 4.1 三条不可协商的规则

1. **不静默双写**：本契约里没有任何写路径；UI 里也没有"顺手建一份"的按钮。
2. **来源必须可见**：任何一行数据都能回答"这是谁说的、什么时候说的"。
3. **评估 ≠ 事实**：UOS 的结论永远标成"评估"，并给出依据条数。

---

## 5 · 契约的变更规则

* `schema` 里的 `v1` 是**破坏性变更的分界线**：字段增删/语义变化 → 升版本（`v2`），
  并在 `CAIRN_UOS_INTEGRATION_REPORT.md` 里写清迁移；
* 适配器**核对 schema 字面量**，不符就报 `ok:false`（宁可报错，也不让 UI 读到"形状已经变了的数据"）；
* 加**可选**字段（消费方可以忽略）不算破坏性变更，但仍要在报告里记一笔。
