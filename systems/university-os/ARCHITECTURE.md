# ARCHITECTURE —— Phase 0 侦察与设计依据

> 本文件是"动手写代码之前"的结论。所有判断都有落点（路径 / 接口 / 实测），不是印象。
> 侦察时间：2026-10-12 凌晨（北京时间），全程**只读**，未修改 Cairn / Pigeon 任何一行。

---

## 1 · 当前 workspace 有什么

| 位置 | 是什么 | 状态 |
| --- | --- | --- |
| `<PERSONAL_OS_ROOT>\cairn` | Cairn 本体（Node，`package.json` name=cairn，appVersion **Vol.2.6**，git tag v1.2.0） | 运行中 |
| `<PERSONAL_OS_ROOT>\pigeon` | Pigeon 本体（Python 单文件 + `pigeon/` 包） | 运行中 |
| `<USER_HOME>\Documents\Codex\LONG_TERM_MEMORY.md` | 用户长期记忆（单一事实来源，约 1.1 MB） | 只读参考 |
| `<USER_HOME>\Documents\Codex\tools`、`平板同步`、`归档`、`work` | 工作区级脚本：定时任务回传、平板 ADB 同步、归档 | 可复用 |
| 本目录 `outputs\university-os` | **本次新建**的 Personal University OS V1 | 新增 |

> 注意：`Documents\Codex\...` 下还有几十个历史会话目录（同一批项目的旧快照）。
> 真正的"活体"是 `Desktop\Cairn` 与 `<PERSONAL_OS_ROOT>\pigeon` —— 判断依据：git 提交时间 + 正在运行的进程指向它们。

---

## 2 · Cairn 现在能提供什么（实测）

服务：`node server.mjs`，listen `127.0.0.1:3210`（另有 `3211` 给平板），pid 36788，uptime 7+ 小时。

| 能力 | 证据 |
| --- | --- |
| 健康 / 计数 | `GET /api/health` → `{"ok":true, counts:{tasks:192, notifications:390, pending:4}}` |
| 今日视图（日程 + 今天到期） | `GET /api/mcp/today` → `events[]` / `due_today[]` / `semester_week:5` |
| 任务清单 / 优先级 | `GET /api/mcp/tasks`、`GET /api/mcp/priority` |
| **能力登记表（给 agent 用的工具表）** | `GET /api/capabilities/model-tools` → **18 条**能力，如 `canvas.course.check`、`http.get`、`llm.ask`、`notify.app`（写操作会标注"只回计划"） |
| 能力调用 | `POST /api/capabilities/invoke`（写类能力**只返回计划**，真执行由人确认） |
| 模块 / 处理器 | `modules/*/module.json`，`kind: processor` 的 `run(input, ctx) → actions[]`；CLI `node bin/cairn.mjs mod …` |
| MCP 服务端 | `lib/mcp-server.mjs`（stdio JSON-RPC），5 个只读工具 + 能力表当工具 |
| 契约层 | `contracts/*.schema.json`（`source-item.v1` / `signal.v1` / `action.v1` / `module.v1` / `capability.v1` …）+ fixtures |
| 连接器 | `lib/connectors/*`：Canvas / 邮箱 / arXiv / 日历（iCloud CalDAV）等 |
| 计价时段 | `lib/peak.mjs`：高峰 = 工作日 09:00–12:00、14:00–18:00（UTC+8），可配置 |
| 权限词汇表 | `lib/permissions.mjs`：`notify:app` / `net:outbound` / `exec:shell` / `llm:ask` … 带 info/warn 分级 |

**Cairn 的定位（与用户已写下的口径一致）**：它不是 agent，是 *application platform / personal information infrastructure* —— 数据源 → 统一结构 → 规则/模块 → 状态 → Action/UI/Notification。

## 3 · Pigeon 现在能提供什么（实测）

进程：`pythonw.exe pigeon.py --loop`（pid 16184）。命令行为 `python -m pigeon status|budget|doctor [--json|--markdown|--email]`。

| 能力 | 证据 |
| --- | --- |
| 跨设备通信 | 邮件桥：中转邮箱 `user@example.invalid`，白名单、`--once / --loop` |
| 离线自检 | `--selftest`（不联网、不用真实邮箱） |
| 状态 / 预算 | `pigeon/scripts → python -m pigeon status --json` 实测返回 `viewmodel.v1` 视图 |
| **计价与预算模型** | `pigeon/core/price.py` + `core/budget.py`：`PRICE_OFFPEAK={cache_hit:0.02, cache_miss:1.0, output:4.0}`，高峰翻倍，工作日 09–12 / 14–18 为高峰 —— 与用户提供的价格表**完全一致** |
| 会话续接 / 绑定 | `--threads`、`--bind-thread` |
| 与 Cairn 的接触面 | 发信（smtp）、取数（三级降级）、app-status 托盘 |

> 编码坑（已绕开）：Pigeon 输出含中文，重定向到管道时默认 cp1252 会抛
> `UnicodeEncodeError`。适配器固定 `PYTHONIOENCODING=utf-8` 解决。

---

## 4 · 七个 Phase-0 问题，逐个回答

**① 哪些能力可以直接复用？**
Cairn 的**只读** HTTP 接口（`/api/health`、`/api/mcp/*`、`/api/capabilities/model-tools`）与 Pigeon 的**命令行**（`status/budget/doctor`）。两者都是稳定、无副作用、已有的对外面 —— 不需要新写任何东西在它们内部。

**② 哪些接口需要 adapter？**
全部。①里那些接口的形状（Cairn 的 `mcp.today.v1`、Pigeon 的 `viewmodel.v1`）是**它们的**契约，不该直接渗进 University OS 的代码。于是有了 `university_os/tools/cairn.py` 与 `pigeon.py`：把外部形状翻译成"今天有什么 / 任务 / 状态 / 预算"，上层只认这个。

**③ 哪些部分绝对不应该修改？**

* Cairn：`server.mjs`、`lib/**`、`contracts/**`、`modules/**`、`data/codex-planner.db`（数据库 = 用户真实数据）；
* Pigeon：`pigeon.py`、`pigeon/**`、`pigeon.config.json`、`pigeon.state.sqlite3`、`outbox/`；
* 两者共有的约束：不要为了接线去改它们的**行为**。本次全程**零修改**（可直接核对 git status）。

**④ 当前已有代码里什么可以作为基础设施？**
Cairn 的**"能力（capability）"概念**与**权限词汇表**、Pigeon 的**计价时段模型**。前者直接影响了本系统的 Tool Registry 与 Permission Layer 的形状；后者被 `university_os/cost.py` 复用为同一套口径（不重复定义价格）。

**⑤ 当前系统有哪些安全风险？**

| 风险 | 现状 | 本系统的做法 |
| --- | --- | --- |
| Cairn 的写类能力（发通知 / 推手机 / 写文件 / 出包） | 服务端已保证"只回计划" | 依然把对应动作定为 YELLOW，并再走一层本系统的权限闸门 |
| Pigeon 能真的发邮件 / 执行远程指令 | 一旦触发就是对外动作 | 在 Tool Registry 里直接定 RED，且 `send` 只返回 `send_plan()`，**不实现真发** |
| 凭据 | 分散在各自的配置/环境变量 | 本系统**不存任何凭据**；审计写入前对 `token/secret/password/授权码` 等键打码 |
| 本机个人路径写进代码 | 容易发生 | 已用测试固化：`university_os/**` 里不允许出现 `<PERSONAL_OS_ROOT>\pigeon` / `C:\Users` / 账号名 |
| 工具失败被静默 | 常见 | Registry 捕获异常并写审计 `tool-failed`，同时向调用方返回 `ok:false` + 错误 |

**⑥ 哪些必须过 Permission Layer？**
付款 / 删除重要数据 / 正式提交 / 公开发布 / 发送高风险信息 / 一切不可逆操作 → RED（逐次人工确认，批准一次一用）；写自己的数据、发本机通知 → YELLOW；只读 → GREEN。

**⑦ 本机（与平板）还有哪些东西能借力？**（用户要求：cairn 与 pigeon 之外也看看）

| 东西 | 能帮上什么 | 本系统怎么用它 |
| --- | --- | --- |
| **Codex 应用本体** | 每轮模型调用都会把用量写进 `~/.codex/sessions/**/rollout-*.jsonl`（`token_usage_record`） | `university_os/cost.py` 直接读它 —— 于是"花了多少钱"是**实测**的，不是估的 |
| **Cairn 的 MCP 服务端** | 任何支持 MCP 的 agent 都能"问 Cairn 事情" | 未来接入点（V1 未用，见 FUTURE_IMPROVEMENTS） |
| **Cairn 移动端 / 3211 端口** | 平板通过局域网访问 Cairn | 未接线（V1 不做前端）；平板侧数据流走下面的 ADB 同步 |
| **平板同步（ADB）** `Documents\Codex\平板同步` | 华为 MatePad ↔ 电脑双向同步：FA26 课程资料下发、StarNote 手写笔记与「办公本读写笔记」回传；`3-同步一次.cmd` 顺带把 3211 反向映射到平板 | 已识别为"外部输入源"，纳入设计但它不属于本系统代码；导入 Personal Context 时可把回传笔记作为 episodic 来源 |
| **Pigeon 邮件桥** | 手机/平板发邮件 → 本机 agent 执行 → 回信 | 作为跨设备层登记；发送动作 RED |
| **LONG_TERM_MEMORY.md** | 已存在的长期记忆 | 仅作**弱背景**，不作为运行前提；真实注入走 `PERSONAL_CONTEXT_IMPORT.md` |
| 其它桌面应用（Anki / 飞书 / 微信 / 企业微信 / 腾讯会议 / Notion / Bluebook / GitHub Desktop / LM Studio / 坚果云…） | 各自是**外部工具** | V1 一律不接（避免为假想需求加插件）；登记在清单里，等某条真实工作流需要时再各写一个 adapter |

> 判断依据：上面每一行要么有实测输出（Cairn/Pigeon/Codex/sessions），要么有配置文件可查（`平板同步/sync.config.json`）。
> 没有证据表明它们能直接服务本系统的，**不写进架构**。

---

## 5 · 据此确定的设计（写代码前的最后一版）

```
university_os/
  config.py      路径纪律：代码 / 个人数据分离；外部依赖一律"可缺失"
  store.py       最小存储：JSON 原子写 + JSONL 追加（不用数据库/ORM）
  context.py     统一 Context Model（8 类型 × 5 状态 × confidence/source/timestamp）
  memory.py      三层记忆 + 确定性检索 + 冲突不覆盖 + 可导出/可删除
  state.py       Current State（从 context/planning/memory **推导**，不手写）
  planning.py    Goal → Project → Task + Outcome 回写 progress
  opportunities.py  机会模型 + 可解释评分（数字明确标注为估计）
  permissions.py GREEN/YELLOW/RED + 一次一用的批准队列
  audit.py       append-only 审计（可回答"Agent 刚才为什么这么做"）
  registry.py    Tool Registry（统一入口：权限 → 执行 → 审计；带打码）
  cost.py        DeepSeek token 花费实测（读 Codex 会话日志，与 Pigeon 同口径）
  llm.py         可选 LLM 接入点（默认不配置 = 确定性路径）
  domains/       5 个领域视图（academics / research / projects / opportunities / life）
  workflows/     7 个工作流（morning / evening / weekly / plan / review / decision / opportunity）
  orchestrator.py 15 步流程 + Context Selection
  cli.py         命令行入口
  selftest.py    synthetic-user 的 14 项验收（可执行说明书）
  resources/     资源层：ResourceProvider 抽象 + 注册表 + 本地桥 + providers/（本地区 / 葡萄）
  adapters/agent/ Agent 适配器：工具清单（含 schema/权限档）+ stdio 的 MCP 服务端 + 端到端演练
personal/        全部个人数据（含 audit / outbox / integrations.json）
tests/           275 项单元测试（全离线；41 基础 + 后续各阶段，按阶段拆分见 TEST_REPORT.md）
```

### 关键的三个"不"

1. **不引入**：向量库、知识图谱、多 agent 框架、Redis、Kafka、K8s、复杂前端、微调。
   检索用"英文按词 + 中文按双字组"的确定性打分；一次检索的成本是 O(n) 字符串操作。
2. **不修改** Cairn / Pigeon：接线全在 adapter 里；离线时系统照常工作并**如实说明**降级。
3. **不硬编码** 任何个人事实：连 Pigeon 的安装路径都挪进了 `personal/integrations.json`，
   并用一条测试（`test_no_personal_path_in_system_code`）防止它回到代码里。

---

## 6 · 已知边界（写在这里，免得以后被当成 bug）

* Cairn 的 `pending`（待批准）有 4 条、`notifications` 390 条 —— 那是**Cairn 自己的**待办，本系统不代它处理，也不抄一份。
* Pigeon 的发信能力**故意不实现**（只出计划）—— 见 BUILD_DECISIONS #9。
* 平板上的 App（StarNote / 读写笔记等）当前只能通过 ADB 拉文件；没有直连 API。
* `cost.py` 读的是"本机最新的会话文件"。多会话并行时，它测的是**最新那个**（V1 取舍，见 FUTURE_IMPROVEMENTS M4）。

