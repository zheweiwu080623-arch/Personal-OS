# AGENT_CONTEXT_PACKET —— `uos.agent_context()` 规格

> 构建指令 §13：Context Packet 是 **Agent 与 University OS 之间的桥**。
> 它回答的是："为了处理这个请求，Agent **最少**需要知道什么？"

## 1 · 为什么不是"把全部 Personal Context 发给模型"

因为那样既贵又危险：贵在 token，危险在于把无关的个人信息一起送进推理，
会让结论看起来"有依据"其实是被噪音带偏。

所以 Packet 是**选出来的一小包**，并且**明确写出自己缺什么**（`unknowns`）与**哪里有矛盾**（`conflicts`）。

## 2 · 结构（固定 11 个键 + 4 个辅助键）

```json
{
  "schema": "uos.agent_context.v1",
  "request": "科研、学业和项目该怎么排优先级",
  "intent": "plan",
  "state": { "semester": "...", "active_goals": [...], "pending_tasks": [...], "...": "..." },
  "goals":       [ { "id": "ctx_x", "title": "本学期把算法基础打扎实", "source": "user" } ],
  "constraints": [ { "id": "ctx_y", "content": "周四下午有实验课", "source": "user", "confidence": 0.95 } ],
  "projects":    [ { "id": "proj_x", "title": "个人网站", "domain": "projects", "status": "active" } ],
  "tasks":       [ { "id": "task_x", "title": "...", "due_at": "2026-10-20", "criteria_count": 2 } ],
  "relevant_memory":   [ { "id": "mem_x", "content": "...", "tier": "semantic", "score": 0.71 } ],
  "relevant_evidence": [ { "id": "ev_x", "source": "git:cairn", "event": "commit_created",
                           "confidence": "HIGH", "related_task": "task_x" } ],
  "freshness": { "state": "stale", "last_rebuilt": "...", "stale_sources": ["git:cairn"],
                 "source_freshness": [ { "source": "git:cairn", "freshness": "stale",
                                         "phrase": "synced 2 days ago" } ] },
  "unknowns":  [ "没有任何 active 目标 —— 规划与决策缺参照系" ],
  "conflicts": [ { "kind": "context", "id": "ctx_z", "content": "在修四门课" } ],

  "context": { "…": "按 §3 的 query spec 选出来的条目（含打分）" },
  "sync":     { "policy": "SYNC_IF_STALE", "synced": ["git:cairn"], "reason": "...", "result": {...} },
  "permission": { "read": true, "propose": "allowed",
                  "confirm_required": ["fact","preference","goal","constraint","decision","memory"] },
  "as_of": "2026-10-12T04:20:00+00:00"
}
```

辅助键（`context` / `sync` / `permission` / `as_of`）是给 Agent 做决策用的，不改变上面 11 个键的含义。

## 3 · Context Selection（§3）：四个旋钮

```json
{ "domains": ["academics", "research"], "types": ["GOAL", "CONSTRAINT", "FACT"],
  "freshness": "recent", "limit": 12 }
```

| 旋钮 | 取值 | 作用 |
| --- | --- | --- |
| `domains` | `academics` / `research` / `projects` / `opportunities` / `life` / `general` | 只看某几个领域（避免信息孤岛之外的噪音） |
| `types` | `FACT` `PREFERENCE` `GOAL` `CONSTRAINT` `PLAN` `OBSERVATION` `INTERPRETATION` `DECISION` | 只要某几类上下文 |
| `freshness` | `any` / `recent`（30 天内）/ `confirmed`（只要已确认） | 过滤时间与可信度 |
| `limit` | 整数（默认 12） | **硬预算**，绝不全量 |

打分规则（确定性、可解释）：类型权重（GOAL/CONSTRAINT 加权）+ 已确认加权 + 关键词重合度 + 冲突项轻微加权。

## 4 · 三种调用方式

```bash
# 1) CLI（人看：Markdown）
python run.py context "科研和学业怎么排优先级" --limit 8 --domain research --domain academics

# 2) CLI（机器用：JSON）
python run.py --json context "科研和学业怎么排优先级" --no-sync

# 3) Python / 其它运行时
from university_os.protocol import context_packet
packet = context_packet.build(svc, "科研和学业怎么排优先级", domains=["research"],
                              limit=8, sync_policy="SYNC_IF_STALE")

# 4) 工具面里也能拿到同一包（先 sync.check 再决定要不要 run）
python run.py api uos.sync.check
```

## 5 · 同步与新鲜度写在同一包里

Packet 不会偷偷同步：它按 §5 的策略**只同步必要的来源**，并把决定与结果一起写进 `sync`：

```json
"sync": { "policy": "SYNC_IF_STALE",
          "reason": "这些来源旧了或从没拉过，需要更新",
          "synced": ["git:cairn"], "skipped": ["user-input"],
          "result": { "overall": "ok", "totals": {"added": 8, "duplicates": 0} } }
```

`freshness` 段落直接回答"我手上的信息有多旧"：

```
State:    stale
  last rebuilt: 2026-10-12T04:17:21+00:00  (synced just now)
  git:cairn [GIT]: fresh — synced 10 min ago
  calendar [CALENDAR]: STALE — synced 2 days ago
  device:tablet [DEVICE]: offline — never
```

## 6 · `unknowns` 与 `conflicts`：Packet 的诚实部分

`unknowns` 会出现这些内容（都不是错误，是**事实**）：

* 没有任何 active 目标 / 没有约束信息；
* N 个任务没有完成判据（它们永远只能得到 UNKNOWN）；
* 来源是旧的但（按策略）没有同步；
* 学期未设定（等 Personal Context 注入）；
* 本次同步了哪些来源、其余用的还是现有数据。

`conflicts` 汇总三个来源：Context 冲突、Memory 冲突、Evidence 冲突。
**有冲突时不要给"确定"的结论** —— 这是给 Agent 的明确信号。

## 7 · 渲染（给人看的那一版）

`python run.py context "..."` 输出 Markdown：新鲜度 → 目标 → 约束 → 相关任务 →
相关记忆 → 相关证据 → **不知道的事** → **冲突**。

JSON 才是接口；Markdown 只是让"我到底知道什么"一眼可见。

