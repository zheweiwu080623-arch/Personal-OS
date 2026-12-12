# EVIDENCE_ARCHITECTURE —— 证据层（Phase 16）

> 目标（构建指令原话）：**让 University OS 能够从现实世界的不同信息源获得证据，并据此更新 Current State。**
>
> 不做什么：不加"智能功能"。这一层只解决一件事 —— **现实里发生了什么，怎么变成系统可以据以判断的东西。**

```
Source Adapter（注册过的来源）
      ↓ discover → pull → normalize → emit_evidence
Evidence（一条"我观察到什么"：来源 / 时间 / 主题 / 事件 / 置信度 / 出处）
      ↓
Event Log（只追加的事实历史）
      ↓
Evidence Evaluation（证据 + 完成判据）
      ↓
State Update（DONE / PARTIAL / BLOCKED / UNKNOWN → 才决定要不要动状态）
```

## 1 · 为什么不直接写状态

构建指令 §1 与 §4 各说了一半，合起来是这一层的立身之本：

* **不要假设"用户说完成 = 完成"**，也**不要假设"文件被改过 = 完成"**；
* `README modified` 只能产生一条证据 ——**证据 ≠ 完成**。

所以本层被切成三段，任何一段单独都不能改状态：

| 段 | 只有它能做的事 | 它不能做的事 |
| --- | --- | --- |
| 适配器 / 同步 | 产出证据、去重、标冲突、记事件 | 不能碰任务状态 |
| 评估器（completion） | 用判据判断"够不够算完成" | 不能自己造证据 |
| 应用（`task evaluate --apply`） | 把人/机器的结论写回状态并留痕 | 不会自动发生 |

## 2 · Evidence 模型

字段与构建指令 §2 一一对应：

| 字段 | 含义 | 说明 |
| --- | --- | --- |
| `id` | 证据 id | `ev_xxx` |
| `source` | 来源 id | 注册过的，例如 `git:cairn` / `fs:project-readme` |
| `source_type` | 来源类型 | 十种之一（见下） |
| `timestamp` | **来源侧**的时间 | 不是"我们拉到它的时间"，两件事分开存 |
| `subject` | 这条证据关于什么 | 任务 id / 文件路径 / 提交主题 … |
| `event` | 发生了什么 | 见 §5 的事件表 |
| `data` | 原始细节 | 适配器自己填（sha / 路径 / 大小 / message-id …） |
| `confidence` | 置信度 | 五档，留空则按策略推导（见 §3） |
| `status` | 证据状态 | `ACTIVE` / `SUPERSEDED` / `STALE` / `REJECTED` |
| `related_task` / `related_project` / `related_goal` | 挂到哪个任务/项目/目标 | **必须显式登记**，系统不猜 |
| `provenance` | 出处 | 适配器名、token、scope、是否 synthetic、收集时间 |

另外存了三个便于运营的字段：`created_at`（进入系统的时间）、`seen_count`、`observations`（去重时追加）。

### 来源类型（十个）

`USER` `AGENT` `FILESYSTEM` `GIT` `GITHUB` `EMAIL` `CALENDAR` `BROWSER` `DEVICE` `EXTERNAL_API`

**实现状态**：前七个 + DEVICE 都有真实适配器；`BROWSER` 只保留类型位（本阶段**不读**浏览器历史）；
`EXTERNAL_API` 目前由 synthetic 适配器承担（通用 HTTP/RSS 接入未做，见 FUTURE_IMPROVEMENTS）。

## 3 · 置信度：谁说的，决定它有多可信

构建指令 §3 给的四个例子直接落成了代码里的策略表（`evidence/model.py::default_confidence`）：

| 情况 | 来源 | 事件 | 默认置信度 |
| --- | --- | --- | --- |
| 用户明确说任务完成 | `USER` | `user_confirmed_done` | **CONFIRMED** |
| GitHub 上有 release | `GITHUB` | `release_published` | **HIGH** |
| 需要的文件存在 | `FILESYSTEM` | `file_exists` | **MEDIUM** |
| agent 认为任务大概做了 | `AGENT` | 任意 | **LOW** |

补充规则（都是为了"别让机器给自己发奖状"）：

* `GIT` 的 `commit_created` → HIGH；`CALENDAR` 的事件 → HIGH；`DEVICE` 的心跳 → HIGH；
* `EMAIL` 只读到的信封字段 → MEDIUM；
* **`AGENT` 的任何自述固定 LOW** —— 即使它写 `confidence: CONFIRMED` 也会被适配器压回 LOW；
* 一组证据的**结论置信度取最弱环节**（`weakest()`）：四步判据里有一个只到 MEDIUM，Cairn 的结论就不会写成 HIGH。

## 4 · 证据与任务怎么挂上（显式，不猜）

这是最容易做错的一步。本层的规则是：**"这条证据属于这个任务"必须由人写下来**，否则它只是一条观察。

三种写法（任选）：

1. 适配器产出的原始事实自带 `task` 字段（`synthetic` 与 `user-input` 常用）；
2. 来源的 scope 里写映射 `"tasks": {"<subject>": "<task_id>"}`（文件路径 / 提交主题 → 任务）；
3. 登记时整体指定 `"task": "<task_id>"`。

没有登记的关联 = 不是证据。测试 `test_evidence_must_be_explicitly_linked_to_the_task` 固定了这条行为。

## 5 · 事件表（当前支持，可扩展）

每个事件带一个"方向"（`+1` 支持完成 / `-1` 反对 / `0` 中性），冲突判定就靠它：

| 方向 | 事件 |
| --- | --- |
| +1 | `task_completed` `user_confirmed_done` `commit_created` `release_published` `file_exists` `tests_passed` `sections_present` `pull_request_merged` |
| −1 | `task_reopened` `user_says_not_done` `tests_failed` `file_missing` `commit_reverted` `release_deleted` |
| 0（中性） | `file_modified` `working_tree_dirty` `email_received` `calendar_event` `agent_action` `device_seen` `device_offline` `source_unavailable` `permission_denied` `note` |

**中性事件是最容易出事的地方**：`file_modified` / `working_tree_dirty` 这类事实"看到了"，但**不构成完成依据** ——
除非判据里明确点名它。这条由 `completion._match` 与 `test_file_modified_alone_is_not_completion` 共同保证。

## 6 · 代码地图

| 文件 | 职责 |
| --- | --- |
| `evidence/model.py` | Evidence 数据类、来源类型、置信度策略、事件方向、去重键 |
| `evidence/store.py` | 证据存放：去重 / 取代 / 冲突 / 保留期 / 查询 / 导出 |
| `evidence/events.py` | Event Log（只追加）+ replay |
| `evidence/registry.py` | Source Registry + 隐私边界（scope / permission / retention） |
| `evidence/devices.py` | Device Registry（设备只是来源） |
| `evidence/completion.py` | 判据（Criterion）+ 评估器（TaskEvaluator）+ "为什么"的渲染 |
| `evidence/sync.py` | 同步引擎：pull→normalize→去重→冲突→存证据→更新状态 |
| `evidence/bootstrap.py` | 默认只登记"自有来源"（窄到不能再窄） |
| `evidence/adapters/*.py` | 9 个适配器：filesystem / git / github / email / calendar / agent-action / user-input / device / synthetic |

## 7 · 与既有层的关系

* **Context / Memory**：不受影响。证据是"现实世界的观察"，Context 是"关于我的判断" —— 两者不互相冒充。
* **Current State**：新增了证据段落（证据总量、冲突数、没有判据的任务、设备状态、最近事件）。
  这些字段**不参与**"状态是否变化"的判定（`STATE_FIELDS` 未变），否则每拉一次证据都会把状态标成"变了"。
* **Permissions / Audit**：同步与评估都登记为 GREEN 工具（只读来源 + 写自己的数据），并且全部进审计。
* **Orchestrator**：新增 `evidence` 意图 —— 问"为什么算完成""完成了吗"会走证据评估，而不是翻数据库里的状态字段。

## 8 · 明确不做（本阶段）

不自动上传电脑文件、不读浏览器历史、不读聊天记录、不同步整个硬盘、不读私人邮件正文、
不要无限设备权限、不做自动扩权。**只有注册过的来源能进来**，注册必须写明范围。

