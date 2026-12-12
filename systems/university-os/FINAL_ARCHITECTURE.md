# FINAL_ARCHITECTURE —— 做完之后的系统

## 0 · 一句话

**一个能独立启动、能把"我是谁 / 我要什么 / 我现在在哪 / 下一步做什么"分开存放、并且在没有个人数据时也诚实工作的个人系统骨架**，
通过约定的适配器借用 Cairn 的信息能力与 Pigeon 的跨设备能力，但不把两者的实现细节吃进自己身体里。

```
                ┌───────────────────────────────┐
                │  Personal University OS  V1    │
                │  （本仓库 university_os/）      │
                └───────────────┬───────────────┘
   personal/  ◀── 个人数据 ─────│
   代码 ⇄ 数据 严格分离          │
                ┌───────────────┴───────────────┐
                │  Orchestrator（15 步 + 选上下文）│
                └───────────────┬───────────────┘
        ┌───────────┬───────────┼───────────┬───────────┐
     Context     Memory      State      Planning   Opportunity
   (8 类型×5 状态) (三层)   (推导)     (G/P/T)    (可解释评分)
        └───────────┴───────────┴───────────┴───────────┘
                ┌───────────────┴───────────────┐
                │ Capability Layer               │
                │ Tool Registry + Permission +   │
                │ Audit（唯一出口）              │
                └───────────────┬───────────────┘
                ┌───────────────┴───────────────┐
                │ Adapters                       │
                │ Cairn（只读 HTTP）｜Pigeon（CLI）│
                └───────────────┬───────────────┘
                ┌───────────────┴───────────────┐
                │ Cairn 本体 ｜ Pigeon 本体       │
                │ （零修改、各自独立运行）        │
                └───────────────────────────────┘
```

---

## 1 · 模块职责表

| 模块 | 负责 | 明确不负责 |
| --- | --- | --- |
| `context.py` | 一条信息"是什么性质、谁说的、多可信、还新鲜吗"；冲突不覆盖 | 不做业务判断，不决定优先级 |
| `memory.py` | 三层记忆的增删改查 / 检索 / 归档 / 导出 / 删除；冲突标记 | 不保存全部对话；不做向量检索 |
| `state.py` | 把"此刻的处境"**推导**出来（目标/项目/待办/机会/风险/约束/进展/变化） | 不写死任何个人事实；不是长期记忆 |
| `planning.py` | Goal→Project→Task、Outcome→progress、项目更新→episodic 记忆 | 不自动替用户建任务 |
| `opportunities.py` | 机会模型 + 可解释评分 + "值不值得 / 现在该不该动 / 要付出什么" | 不把评分说成客观事实 |
| `permissions.py` | GREEN/YELLOW/RED 定级 + 待批准队列 + **一次一用** | 不"学习"授权，不记住同意 |
| `audit.py` | append-only 日志：谁、凭什么上下文、做了什么、结果如何 | 不篡改历史（只追加） |
| `registry.py` | 工具的统一出口：权限 → 执行 → 审计；敏感字段打码 | 不暴露内部实现给上层 |
| `cost.py` | 用真实 token 用量算 DeepSeek 花费（非高峰/高峰同口径） | 不估、不编、不替用户省钱到失真 |
| `llm.py` | **可选**的 LLM 接入点（默认关闭） | 不成为系统能否运行的开关 |
| `domains/*` | 五个领域的同一份数据的五个切面 | 不各存一份真相 |
| `workflows/*` | 七个工作流，产出结论 + 下一步，落盘 + 审计 | 不擅自写记忆 / 不擅自执行 |
| `orchestrator.py` | 15 步流程、意图识别、Context Selection、成本闸门 | 不把全部个人上下文丢出去 |
| `tools/cairn.py`、`tools/pigeon.py` | 把外部形状翻译成内部统一的几个动作 | 不碰对方内部实现 |
| `resources/*` | 统一 `ResourceProvider` 抽象 + 注册表：资源发现、详情、账号状态、下载**选项**（永不自动下载） | 不存凭据、不自己登录、不代取文件、不判版权 |
| `adapters/agent/*` | 把 `uos.*` 工具变成外部 Agent 能发现的形状（清单 + 入参 schema + 权限档），并提供 stdio 的 MCP 服务端 | 不拥有任何 Personal State、不重写业务逻辑（只转发 registry） |

## 2 · 一次请求的实际旅程（以 `ask "本周回顾一下"` 为例）

```
1  Understand request        → 意图 weekly（命中「本周 / 周回顾」）
2  Determine required ctx    → current_state / goals / projects / tasks / opportunities / constraints
3  Retrieve relevant ctx     → 打分 + 截断（预算 12 条；空系统时=0 条，如实说明）
4  Check current state       → 目标 n · 项目 n · 待办 n · 风险 n
5  Identify missing info     → 缺目标 / 缺约束 / 学期未设定 / 有冲突待裁决
6  External info?            → 晨间/周回顾需要 Cairn 的日程
7  Tools required?           → 只挑**已登记**的工具（适配器缺失时不假装有）
8  Analyze                   → 选中几条上下文、几条约束
9  Generate options          → 2–3 个真实分支（推进 / 收窄 / 暂缓）
10 Decide / recommend        → 有约束先满足约束；有目标挂到目标；都没有就说"信息不足"
11 Request permission        → 默认只产出建议；写操作才要 --execute
   成本闸门                   → 若实测花费 > 上限 → 直接 halt 并报告，不执行任何写操作
12 Execute                   → 只走 Registry（因此必然过权限 + 审计）
13 Record result             → 审计 id 返回给人
14 Update State              → 只在真的变了时报告"变了哪几个字段"
15 Update Memory             → 默认不写；显式 --write-memory 也标 inferred
```

## 3 · 数据长什么样（一条真实记录）

```json
{
  "id": "ctx_9f3c1a2b4d5e",
  "type": "CONSTRAINT",
  "content": "每天睡眠少于 7 小时会明显掉状态",
  "key": "con.sleep",
  "domain": "life",
  "source": "user",
  "confidence": 0.95,
  "status": "CONFIRMED",
  "tags": [],
  "links": [],
  "history": [{"at": "...", "by": "user", "action": "add"}],
  "created_at": "2026-10-12T01:00:00+00:00",
  "updated_at": "2026-10-12T01:00:00+00:00"
}
```

五个字段是"可信度宪法"：`source`（谁说的）、`confidence`（多确定）、`status`（现在算数吗）、
`created_at/updated_at`（什么时候的）。**agent 推出来的东西拿不到 `CONFIRMED`** —— 这条由代码强制
（`SOURCE_TRUST` + 状态校正），不靠提示词自觉。

## 4 · 与 Cairn / Pigeon 的接线现状

| 面 | 现状 | 说明 |
| --- | --- | --- |
| `cairn.health` | ✅ 已接 | `GET /api/health` |
| `cairn.today` | ✅ 已接 | `GET /api/mcp/today`（晨间工作流直接用） |
| `cairn.tasks` / `cairn.priority` / `cairn.capabilities` | ✅ 已接（只读） | 18 条能力表可被上层读取 |
| Cairn 写类能力（notify / push / file / 出包） | ⛔ 未接 | 它们在本系统里是 YELLOW；且 Cairn 本身也只回计划。要真做需用户确认 |
| `pigeon.status` / `pigeon.budget` | ✅ 已接 | 走 `python -m pigeon … --json`（强制 UTF-8） |
| `pigeon.send` | 🟡 只出计划 | 登记为 **RED**，实现是 `send_plan()`：**不会真的发信**。真发要接 `pigeon.py` 本体，属下一步决定 |
| 平板（ADB 同步 / Cairn mobile） | ⛔ 未接 | 作为已知输入源记录，V1 不做前端 |

> 两边都"没在跑"时：`status` 会显示离线，工作流照常产出（并在输出里写明少了一块输入）。
> 这是**设计目标**，不是容错补丁。

## 5 · Resource Layer（"我有权限访问的资源里有什么"）

这一层的作用是把**资源**也当成一类可查的东西，而 Agent 只需要知道 5 个动作：
`search_resources` / `get_resource` / `get_metadata` / `get_account_status` / `get_download_options`。

```
Agent ──→ Resource Layer ──┬── SJTUGrapeProvider ──→ 本地桥 ←── 你的浏览器（已有登录态）
                           ├── LocalLibraryProvider ──→ 注册过的本地目录（离线）
                           └── （Apple Music / 其它机构，只留位置，未接）
```

三条硬不变量（都有测试固定住）：

1. **不持有凭据**：Provider 构造函数收到 `password` / `token` / `cookie` 直接报错；
   葡萄的登录态只在**你的浏览器**里，页面正文由桥转交，系统不接触凭据。
2. **不自动下载**：`get_download_options()` 永远返回 `auto_download=false`，
   只给"在浏览器打开"与"取 .torrent（由你的浏览器发起）"两个**选项** + 门槛清单
   （新手测试 / 客户端白名单 / 必须关 DHT / 并发下载槽位 / 分享率风险）。
3. **不假装有**：没有新鲜抓取时如实抛"去打开哪个页面"，而不是编一条结果；
   `authorization_status` / `copyright_status` 默认都是 `unknown`，只有"授权明确 + 开放许可"才免确认。

**为什么葡萄走"浏览器 + 本地桥"而不是 API 或密码**：研究结论是**没有官方 API**
（`/ajax.php`、`/api.php` 均 404，无 JSON endpoint），登录页也没有 CSRF token，
所以"借用你自己的登录态"既最稳、也最干净。完整依据（含 `[OFFICIAL]/[OBSERVED]/[INFERRED]/[UNKNOWN]`
逐条标注）见 [docs/resource-layer/sjtu-grape-research.md](docs/resource-layer/sjtu-grape-research.md)。

## 6 · Agent 适配器（外部 Agent 怎么进来）

```
外部 Agent（Codex / 其它外壳 + DeepSeek / 其它模型）
        │  ① CLI：python run.py api …
        │  ② 子进程协议：python run.py api --batch（stdin/stdout 一行一个 JSON）
        └─ ③ MCP：python run.py mcp serve（stdio，换行分隔的 JSON-RPC 2.0）
                    │
              adapters/agent/  ← 只做协议转换：清单 / schema 校验 / 会话登记 / 结果包装
                    │
protocol/tools.py ← 唯一实现：21 个 uos.* 工具
                    │
              权限层（green 直接跑 / yellow 要批准 / red 不执行）+ 审计 + 会话
```

三条路走**同一个 registry**，所以行为一致（有测试比对过 MCP 与 CLI 的输出）。
适配器额外兜底一条：工具若被标成 `red`，适配器**不执行**（连试都不试）——
目前 `uos.*` 里没有 red 工具，这条是对将来的防护，用注入测试固定住。

清单是**生成**的（`protocol.tools` 是唯一真相），不另写一份工具定义 —— 否则两边迟早漂移。
已验证：官方 MCP SDK 能握手、读清单（含 schema/annotations）、调用工具、并正确拒绝坏参数。
**未验证**：真实 LLM 参与推理（系统不依赖 LLM）。

## 7 · 可验证的"完成条件"

`python run.py selftest`（14/14）+ `python tests/run_tests.py`（275/275）+ `python run.py status`（空数据也能跑）。
逐项对照见 TEST_REPORT.md 的完成条件表；资源层的实测见 [RESOURCE_LAYER_TEST_REPORT.md](RESOURCE_LAYER_TEST_REPORT.md)。

