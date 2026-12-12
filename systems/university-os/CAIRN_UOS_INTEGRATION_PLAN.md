# CAIRN × University OS 集成方案（Phase 10A §一）

> 时间：2026-10-12 ｜ 依据：**实际读过两边代码**（Cairn `v1.2.0` / 提交 `92727a6`；University OS 当前工作区）
> 目标：让 Cairn 成为"用户看 University OS 理解"的统一显示层，**同时两边代码、职责、数据权威边界都不变**。
> 本文件只讲方案；实现、契约与验收分别见 `CAIRN_UOS_DATA_CONTRACT.md` 与 `CAIRN_UOS_INTEGRATION_REPORT.md`。

---

## 0 · 一句话结论

**Cairn 已经有两个现成的、官方支持的扩展点，正好够用，不需要改它任何现有文件：**

1. **模块系统** —— `modules/<id>/module.json` + `view.js`：`kind: "view"` 自动进导航，`kind: "gadget"` + `mount_into: "today"` 挂到今天页；
2. **用户能力（user capability）** —— `<数据目录>/capabilities/*.mjs` + 现成的 `POST /api/capabilities/invoke`：这是"让某个前端动作在服务端跑起来"的正规出口。

所以集成 = **加两个模块目录 + 一个能力文件**，加上 University OS 一侧新增一个**只读的、带版本的** `integration` 输出面。

---

## 1 · Cairn 现有 UI 的入口与扩展方式

### 1.1 模块系统（唯一需要用的机制）

| 事实 | 证据（代码位置） |
| --- | --- |
| 一个模块 = `modules/<id>/`：`module.json`（描述符）+ `view.js`（导出 `mount(el, ctx)`） | `docs/WRITING_A_MODULE.md`、`contracts/module.v1.schema.json` |
| 平台启动时扫描并校验，坏模块只显示一行错误、**不拖垮应用** | `lib/modules.mjs::scanModules / validateModule` |
| 模块列表经 `GET /api/modules` 给前端；单模块资源走 `/modules/<id>/...`，且有防目录穿越 | `lib/routes/modules.mjs`、`lib/modules.mjs::moduleAssetPath` |
| `kind: "view"` → **自动进导航**，页面容器是 `#view-<id>`，切过去才 import | `public/app.js` L472 / L3092 / L3169 |
| `kind: "gadget"` + `mount_into: "today"` → 挂到**今天页** | `public/app.js` L634-640、L3169 |
| 今天页现有 gadget：`priority-feed`（order 1）、`daily-brief`（order 2） | `modules/priority-feed/module.json`、`modules/daily-brief/module.json` |
| 前端上下文 `ctx`：`api / esc / toast / refresh / DB / state / nav` | `public/app.js::moduleCtx()` L3212 |
| 用户可以在「设置 → 功能」里**关掉某个模块**，关掉后其它功能照常 | `public/app.js` L3152（模块勾选状态） |

### 1.2 服务端扩展点：用户能力

| 事实 | 证据 |
| --- | --- |
| 手写能力 = `<数据目录>/capabilities/<id>.mjs`，导出 `meta` + `run(input, ctx)` | `docs/WRITING_A_CAPABILITY.md`、`lib/capabilities/user.mjs::scanUserCapabilities` |
| 数据目录 = 仓库内 `data/`（老装机原地，`data/` 在 `.gitignore` 里） | `lib/paths.mjs::resolveDataDir`、`.gitignore` |
| 调用入口（现成）：`POST /api/capabilities/invoke {id, input}` | `lib/routes/capabilities.mjs` |
| 能力 id 必须是点分小写（`^[a-z][a-zA-Z0-9]*(\.[a-z][a-zA-Z0-9]*)+$`） | `lib/capabilities/index.mjs::ID_RE` |
| 权限词表里有 `exec:shell`（"执行本机命令"，标记为 warn） | `lib/permissions.mjs::PERMISSION_GLOSSARY` |
| 界面 / CLI 能看到手动能力：`能力搭建 → 🛠 开发 · 能力`、`node bin/cairn.mjs cap list` | `docs/WRITING_A_CAPABILITY.md` |

> 关键：**用户能力是按文件扫描的，不需要改内核**；`invoke` 对读类能力直接返回 `{ok, output}`。

### 1.3 今天不要碰的东西

* **不碰** `public/app.js`、`server.mjs`、`lib/**`、`contracts/**`——现有 UI 与信息源接入逻辑一行不改；
* Cairn 工作区当前**有未提交改动**（`CHANGELOG.md`、`server.mjs`、`tests/run-portable.mjs`、
  未跟踪的 `lib/schedule-audit*.mjs`）：那是用户在做的事，本次集成**只新增文件**，不与之交叉。

---

## 2 · University OS 当前实际提供的数据接口

| 面 | 现状 | 适合被 Cairn 用什么方式读 |
| --- | --- | --- |
| 标准工具面 `uos.*`（**21 个**） | `python run.py api <tool> --payload '<json>'`，JSON 进 JSON 出；每个工具都有机器可读 schema 与权限档 | ✅ 稳定，但**参数是任意的** → 不能把"任意工具名 + 任意 payload"从前端透传 |
| 子进程协议 | `run.py api --batch`（stdin/stdout 一行一个 JSON） | ✅ 适合长连接，本次不用（每次查询独立） |
| MCP | `run.py mcp serve`（stdio，JSON-RPC，官方 SDK 联调通过） | ⭕ 面向 Agent 运行时，不是给浏览器用的 |
| 读侧 CLI | `status / freshness / timeline / evidence / session / source / perm / project / opp / resource / task evaluate|why / state verify / cost` | ✅ 人读友好，机器可读需 `--json` |
| 写侧 CLI | `task add/done`、`criteria set`、`sync run`、`perm approve`、`propose *` | ⛔ 本阶段**不暴露给 UI**（§六：默认只读） |
| 权限 / 审计 | 权限三档 + 动作指纹 + 审计只追加 | 只**读**（待审批列表、审计尾巴），不写 |

**结论**：UOS 现在**缺一个"给显示层用的、固定形状的只读输出面"**。现有 CLI 的输出是为终端/人设计的，
字段形状随实现变化；直接让 Cairn 解析它们，等于把 Cairn 钉在 UOS 的内部实现上。

---

## 3 · 哪些能直接读、哪些要补

| UI 需要 | 现在能不能拿 | 怎么拿 | 要不要补 |
| --- | --- | --- | --- |
| 今天最值得关注的 ≤3 项 + 理由 | ⭕ 需要拼 | `state.get` + `opportunity.list` + `task.*` + 证据 | **补**：`today_summary`（固定形状 + 理由字段） |
| 重要截止日 / 相关任务 | ✅ 能 | 本地任务 + `uos.cairn.tasks`（外部任务只读快照） | **补**：合并成"聚合视图"并标来源 |
| 当前项目 / 科研准备的主要风险 | ✅ 能 | `project.get` / `opportunity.list` / `state.get.risks` | **补**：`projects_overview` |
| 每个建议的来源、更新时间、置信边界 | ✅ 能 | 工具信封里已有 `as_of / freshness / unknowns` | **补**：统一成 `provenance` 块 |
| 未知信息（UNKNOWN） | ✅ 能 | `unknowns` / `conflicts` | **补**：聚合到 summary |
| 长期目标 / 近期重点 / 风险 | ✅ 能 | `state.get` | **补**：`status_snapshot` |
| 项目 + 机会 + 与 Cairn 任务的来源关联 | ⭕ 需要拼 | `project.get` + `opportunity.list` + `uos.cairn.tasks` | **补**：按"外部任务 id / 标题哈希"做只读关联 |
| 证据 / 事件 / 完成判据（可追溯） | ✅ 能 | `evidence.search` / `evidence.why` / `task.why` / `timeline` | **补**：`evidence_list` + `evidence_detail` |
| 数据源新鲜度 / 最近同步 / 会话 / 失败工作流 / 待审批 / 未决问题 | ⭕ 分散 | `sync.check` / `session.get` / `freshness` / `perm pending` | **补**：`health_snapshot` |

> "补"的都不是新能力，而是**把已有只读信息折成固定形状**：一个 `integration` 只读面 + 版本化契约。

---

## 4 · 推荐的最小 Adapter / API 方案

### 4.1 数据流（全部本地、全部只读）

```
浏览器（Cairn 前端，两个新模块）
   │  ctx.api('POST', '/api/capabilities/invoke', { id:'uos.read', input:{ view:'today_summary' } })
   ▼
Cairn 服务端（现成路由，不改）
   │  capabilities.invoke → 用户能力文件
   ▼
data/capabilities/uos.read.mjs   ← **适配器**（本次新增的唯一服务端文件）
   │  spawn(固定 python 可执行文件, ['run.py','integration','today_summary','--json'], { timeout, windowsHide })
   ▼
University OS：run.py integration <view> --json     ← **只读、固定子命令、版本化契约**
```

### 4.2 为什么选"受限的子进程 + 专用只读 CLI"

* **不用**"前端直接读 UOS 的个人数据文件"——违反 §二.1；
* **不用**"前端传任意工具名/payload"——违反 §二.2；
* **不引入新服务/新端口**——stdin/stdout 子进程天然本地、无鉴权面、无 CORS 面；
* 子命令是**白名单**：`python run.py integration <view>` 里的 `<view>` 只认固定几个值，
  参数里**不接受任何路径、命令、工具名**；
* 与现有 `run.py api` 的差别：`integration` 的输出是**给人看的世界**做过的折中结果，
  形状由契约固定，UI 不会因为内部实现变化而碎。

### 4.3 适配器必须做到的事（§二 逐条）

| 要求 | 做法 |
| --- | --- |
| 白名单 | `VIEWS = {today_summary, status_snapshot, projects_overview, evidence_list, evidence_detail, sessions_summary, health_snapshot}`；不在表里 → 直接报错，不 spawn |
| 固定可执行文件 + 参数数组 | `spawn(exe, [runPy, 'integration', view, '--json'], {shell:false})`；**从不拼接 shell 字符串** |
| 超时 | `timeout`（默认 8s，可由能力 meta/环境变量收紧），超时 → 杀掉进程并回明确错误 |
| 错误处理 | 非零退出 / 非法 JSON / schema 不符 → 返回 `{ok:false, error, hint}`，**不抛给 UI 一个 500** |
| schema validation | 校验 `schema` 字段与必需字段；不符就标 `invalid`，并把原始输出片段带上（便于排查） |
| 来源标记 | 每条结果都盖 `source:'University OS'`、`fetched_at`、`command`（**只记子命令名，不记完整路径**）、`os_available` |
| OS 不可用 | 返回 `{ok:false, os_available:false, error:'…'}` → UI 显示"不可用"而不是"没有数据" |
| 不暴露敏感 | 只取白名单字段；**原始邮箱正文、凭据、token、passkey 一律不经过这条路径**（UOS 侧也不产出） |
| 不复制整个 Personal Context | 每个 view 都有上限（例如 summary 最多 3 条建议、evidence 最多 50 条） |

### 4.4 两个新模块（都在 Cairn 现有机制内）

| 模块 | kind | 位置 | 作用 |
| --- | --- | --- | --- |
| `uos-today` | `gadget`，`mount_into: "today"` | 今天页（与 priority-feed / daily-brief 并列，order 3） | 今日摘要：≤3 项 + 截止 + 风险 + 理由 + 来源/时间/置信 + UNKNOWN |
| `university-os` | `view`，order 19 | 导航里独立一页 | Overview / Projects & Opportunities / Evidence & Timeline / Data & Agent Health |

两个模块都**只读**：`data.writes` 为空数组，`permissions` 只声明 `exec:shell`（因为要走本地子进程读数据），
并在 `module.json` 里写清 `privacy` 一句话。

---

## 5 · 两套数据的权威来源与冲突规则（字段级）

| 数据 | 权威来源 | UI 显示规则 |
| --- | --- | --- |
| Cairn 自己收集的信息（Canvas / 邮箱 / 课程 / 信息流） | **Cairn**（及其源头系统） | 只显示 Cairn 的值；UOS 不参与 |
| Cairn 的任务与日程（含状态、截止、优先级） | **Cairn** | 原样显示；UOS 的评估**另起一列**，不覆盖 |
| UOS 的 Personal Context / Memory / Evidence / Event / Agent Session / Audit / Permission / Opportunity 判断 | **University OS** | 只显示 UOS 的值；Cairn 不写回 |
| UOS 对某个 Cairn 任务的"完成评估"（DONE/PARTIAL/BLOCKED/UNKNOWN） | **UOS**，且**只是可追溯的判断** | 显示为"UOS 评估：…（依据 n 条证据）"，**绝不改 Cairn 的任务状态** |
| 任务聚合列表 | 两边都有自己的权威 | 每条都带 `source`（`Cairn` / `University OS`）+ 外部 id + 更新时间；**同一任务不显示成两条独立记录** |
| 同步失败 / 来源不可用 | —— | 显示 **UNKNOWN / 不可用**，**不得**当作"任务不存在" |

三条硬规则（写进契约文档）：

1. **不静默双写**：本次集成没有任何写路径，UI 里也不能"顺手"建两份任务；
2. **来源必须可见**：任何一行数据都能回答"这是谁说的、什么时候说的"；
3. **评估 ≠ 事实**：UOS 的结论永远标注为"评估"，并给出依据条数。

---

## 6 · 怎么保证不影响现有 Cairn 功能

| 风险 | 处理 |
| --- | --- |
| 改坏主 UI | **一行不改** `public/app.js` / `server.mjs` / `lib/**`；只新增 `modules/` 两个目录 |
| 拖慢启动 | 新增模块是"切过去才 import"；gadget 在 `mountGadgets('today')` 时异步加载，失败只显示一行错误 |
| UOS 没在跑 | 适配器把"OS 不可用"变成结构化结果 → 卡片显示"University OS 不可用（原因）+ 重试"，**今天页其它块照常** |
| 用户不想要 | 模块可在「设置 → 功能」里关掉；关掉后今天页与导航回到原样 |
| 只有本机可用 | 能力文件放在**数据目录**（`.gitignore` 已排除 `data/`），不会跟着仓库乱跑；安装/卸载都是"一个文件" |
| 安全面 | 白名单 + 固定 argv + 无 shell + 超时 + 只读 + 不传路径；前端拿不到任何"任意执行"能力 |
| 测试 | 跑 Cairn 原有 portable 测试（改动前后各一次，做对照）+ UOS 全量测试 |

---

## 7 · 实施顺序与验收

1. **UOS 侧**：新增只读 `integration` 面（7 个 view）+ 契约 + 测试；
2. **适配器**：`uos.read` 能力（一个文件）+ 安装器（`run.py integration install-cairn`，幂等、不覆盖别人的文件）；
3. **Cairn 侧**：两个模块（今天页摘要块 + 独立页面）；
4. **测试**：Cairn portable 测试（前后对照）、新增 `tests/uos-adapter.test.mjs`、UOS 全量测试；
5. **验收**：按 `CAIRN_UOS_INTEGRATION_REPORT.md` 里那组最小步骤，在真实 Cairn 上点一遍。

**回滚**：删掉两个 `modules/*` 目录 + `data/capabilities/uos.read.mjs` 即回到集成前的状态（UOS 侧新增的只读命令不影响任何既有行为）。
