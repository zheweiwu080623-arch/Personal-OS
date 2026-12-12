# AGENT_SESSION_MODEL —— Agent 会话模型

> 构建指令 §14：会话要能回答
> **"Agent 刚才到底做了什么？"**（而不是"我记得它好像做了点什么"）

## 1 · 一次会话记什么

| 字段 | 含义 |
| --- | --- |
| `id` | `sess_xxx` |
| `agent` | 哪个运行时（`codex` / 其它） |
| `request` | 原始请求 |
| `intent` | 识别出的意图（`unknown` 也算） |
| `started_at` / `finished_at` / `status` | 生命周期：`open` → `done` / `failed` / `aborted`（未结束的会话会明确标成 `open`） |
| `context_used` | `{ids, count, budget}` —— **用了哪几条**上下文（不是全量） |
| `sources_synced` | 本次同步了哪些来源 |
| `tools_used` | 调用了哪些 `uos.*` 工具 + 成功与否 + 一句摘要 |
| `actions` | 实际执行了哪些动作（含产生的证据 id） |
| `evidence_created` | 本次产生的证据 id |
| `decisions` | 给出的结论/推荐 |
| `memory_candidates` | 产出的记忆候选 id（**未写入记忆**） |
| `unresolved` | 这次**没解决**的问题（缺的信息、待裁决的冲突）—— 回放时看得到"当时还缺什么" |
| `state_changed` | 状态真的变了哪几个字段 |
| `result` | 最终对用户说的话 |
| `steps` | 14 步流水线的每一步（含**被跳过的**和理由） |

存储：`personal/store/agent_sessions.json`（属于个人数据，跟着 `personal/` 一起导出/删除）。

## 2 · 生命周期

```
start(request)  →  status=open
   ├─ record_sync / record_context / record_tool / record_action
   ├─ record_evidence / record_decision / record_memory_candidates / record_step
   ├─ record_unresolved（缺口 + 待裁冲突）
finish(result)  →  status=done / failed / aborted（附 state_changed）
```

## 2.1 · 怎么调（Phase 9 起有两条路，标准工具是主路）

**标准 MCP 工具**（会出现在 `tools/list` 里，普通客户端就能发现）：

```
uos.session.start   {request?, agent?, intent?}          → {session_id, session}
uos.session.finish  {session_id, result?, status?}        → 结束并给出摘要
uos.session.get     {session_id}                          → 回放（含 summary 与 unresolved）
```

**扩展方法**（旧客户端兼容，保留但不再是唯一路径）：`uos/session/start|finish|get`。

**调用怎么归到会话**：显式 `session` 参数 → 本进程的**活动会话**（`uos.session.start` 之后自动生效）
→ 都没有时**如实标 `none`**，并在结果里说明"这条记录不属于任何会话"。
MCP 结果的 `_meta.uos.session_source` 会写明依据：`explicit` / `active` / `created` / `none`。

> 只记**可核查的事实**（工具、上下文、证据、动作、决定）。模型的私有逐步思维过程**不记**，也不导出。

命令：

```bash
python run.py agent "早上好，看一眼今天该做什么"     # 跑一次并自动建会话
python run.py session list                          # 最近有哪些会话
python run.py session tail -n 5                     # 最近 5 次的一句话视图
python run.py session show <session_id>             # 完整回放
```

## 3 · 回放长什么样

```
# Agent Session sess_440bb0a0ca64
- Agent：codex    状态：done
- 请求：早上好，看一眼今天该做什么
- 意图：morning

## 用到的上下文（5 条，预算 12）
  ctx_a1, ctx_b2, ctx_c3, mem_d4, mem_e5

## 同步过的来源
  git:cairn

## 用过的工具（1）
  - ✅ uos.evidence.search  命中 2 条证据

## 动作（1）
  - created_file → note.md（success）  证据 ev_9f2

## 产生的证据（1）
  ev_9f2

## 决定（1）
  - 今天先处理逾期的算法作业（已有 3 条证据支撑）

## 记忆候选（0）
  （无 —— 没有值得长期保存的东西）

## 结果
  今天先处理逾期的算法作业…

## 流水线步骤
  ✓ [ 1] CLASSIFY INTENT：意图=morning
  ✓ [ 2] CHECK CURRENT STATE：目标 2 · 项目 2 · 待办 3 · 风险 1
  ✓ [ 3] CHECK CONTEXT REQUIREMENTS：需要：state、goals、constraints、tasks
  ✓ [ 4] CHECK SOURCE FRESHNESS：state=stale；旧/从没拉过：git:cairn
  ✓ [ 5] SYNC ONLY NECESSARY SOURCES：SYNC_IF_STALE → 同步 git:cairn：ok（新增 2 条证据）
  ✓ [ 6] RETRIEVE CONTEXT：从 6 条 context + 2 条记忆里选了 5 条（预算 12）
  ✓ [ 7] RETRIEVE RELEVANT EVIDENCE：命中 2 条证据
  ✓ [ 8] AGENT REASONING：选中 5 条上下文 / 2 条证据；缺口 1 项；冲突 0 项
  ✓ [ 9] PLAN / RECOMMENDATION：今天先处理逾期的算法作业…
  · [10] PERMISSION CHECK：只产出建议 —— 不执行写操作
  · [11] EXECUTION：未执行：没有传 execute
  · [12] CAPTURE RESULT AS EVIDENCE：没有执行动作 → 没有可捕获的结果（预期行为）
  · [13] UPDATE STATE：状态无变化（没有东西真的变了）
  · [14] OPTIONALLY WRITE MEMORY：没有值得长期保存的内容 —— 不产出候选
```

注意 `·` 那一串：**被跳过的步骤也要留痕**，否则"为什么这次没同步"就查不到了。

## 4 · 与审计的关系

| | Audit（`personal/audit/audit.jsonl`） | Agent Session（`agent_sessions.json`） |
| --- | --- | --- |
| 粒度 | 每一次工具/动作 | 一次请求的全过程 |
| 视角 | "系统做了什么" | "这一次请求，Agent 看了什么、做了什么、留了什么证据" |
| 用途 | 事后追责、复盘 | 向人解释"刚才发生了什么" |

两者都在；会话是审计**面向 Agent 的视图**（更好读，且带上下文与新鲜度）。

## 5 · 边界与清理

* 会话**不是记忆**：它不会进 `mem.*`，也不会被 Agent 当成长期事实；
* 会话里的 `memory_candidates` 只是候选 id —— 是否写入由人决定；
* 删除个人数据时，会话跟着 `personal/` 一起被清掉（`purge --yes --all`）。

