# AGENT_CONTRACT —— Agent ↔ University OS 的契约

> Phase 17 的核心：**University OS 把 Personal Context / State / Evidence 作为工具暴露给 Agent；
> Agent 负责推理，但不拥有这套数据。**
>
> 这一层不加新功能，只规定"谁能写什么、怎么写、写完算不算数"。
>
> **Phase 8 之后怎么连**：三条入口共用同一个 registry ——
> ① `python run.py api <tool> --payload '<json>'`；② `run.py api --batch`（子进程协议）；
> ③ `python run.py mcp serve`（stdio 的 MCP 服务端，外部 Agent 可自行发现 21 个工具、
> 入参 schema 与权限档）。清单是**生成**的，不另写一份定义；
> 适配器不做业务判断，也不实现任何新能力 → 见 [AGENT_ADAPTER_REPORT.md](AGENT_ADAPTER_REPORT.md)。

**Phase 9 之后新增的三条硬边界**（细节见 [PHASE9_RELIABILITY_REPORT.md](PHASE9_RELIABILITY_REPORT.md)）：

1. **批准绑定动作**：一次批准只对"工具 + 目标 + 规范化参数"都一致的那**一个**动作有效，
   用掉即作废；换个参数、换个任务都会被拒。
2. **来源由调用上下文决定**：`uos.event.append` 不能把事件记到 `user` / `git` / `email` / `device` 名下，
   也不能提交 `user_confirmed_done`、`commit_created` 这类**事实类**事件 ——
   那必须来自对应适配器或用户本人。
3. **成本三态闸门**：`ok` / `over_limit` / `unavailable`；核验不了预算时**保守拒绝执行动作**
   （建议照给，但要说明成本未知）。闸门拦的是本系统发起的动作，**拦不住外部模型已经在跑的调用**。

## 1 · 分工

```
Agent Runtime + LLM                    University OS
-------------------                    -----------------------
Understand  理解请求                    Context      我说的/记录的
Reason      推理                        State        此刻的处境（推导）
Plan        规划                        Memory       长期记忆
Decide      决策                        Goals/Projects/Tasks
Ask         提问（要更多上下文）          Opportunities
Execute     执行（要过权限层）            Evidence     现实世界的观察
Reflect     反思（把结果变成证据）         Events       只追加的事实历史
                                        Sources      注册过的来源
                                        Permissions  三档闸门
                                        Audit        可回溯
```

一句话：**Agent 有脑子，University OS 有底账。** 脑子可以换（换模型、换运行时），
底账不能跟着脑子跑 —— 这是"个人信息由用户控制"的具体形态。

## 2 · 请求流水线（15 步，**自适应**）

```
USER REQUEST
  1  CLASSIFY INTENT
  2  CHECK CURRENT STATE
  3  CHECK CONTEXT REQUIREMENTS
  4  CHECK SOURCE FRESHNESS
  5  SYNC ONLY NECESSARY SOURCES
  6  RETRIEVE CONTEXT
  7  RETRIEVE RELEVANT EVIDENCE
  8  AGENT REASONING
  9  PLAN / RECOMMENDATION
 10  PERMISSION CHECK
 11  EXECUTION
 12  CAPTURE RESULT AS EVIDENCE
 13  UPDATE STATE
 14  OPTIONALLY WRITE MEMORY
```

### "不需要每次都走完全部步骤"

每一步都先判断"现在有必要吗"，没必要就**显式跳过**，并把理由写进 trace（会话里能查）：

| 情况 | 会跳过的步骤 | 例子 |
| --- | --- | --- |
| 意图不需要外部事实 | 5（不碰任何来源） | "解释一下什么是证据层" |
| 数据都还新鲜 | 5（不重复拉） | 10 分钟前刚同步过 |
| 没有要执行的动作 | 10 / 11（不执行） | 只是问一个问题 |
| 没有执行动作 | 12（没有可捕获的结果） | 上面那种 |
| 没有东西真的变了 | 13（状态无变化） | 只读查询 |
| 没有值得长期保存的内容 | 14（不产出记忆候选） | 日常寒暄 |

命令：`python run.py agent "<请求>"`；机器接口：`uos.agent_context()`（见 AGENT_CONTEXT_PACKET.md）。

## 3 · 读写边界（§6）—— 三类，泾渭分明

| 类别 | 内容 | 落点 |
| --- | --- | --- |
| **可以读** | Context / State / Tasks / Projects / Opportunities / Evidence / Events | 只读工具，GREEN |
| **可以提议** | Event / Evidence / provisional observation / task progress / agent execution result | 写成 provisional / inferred，**绝不冒充事实** |
| **必须等人** | CONFIRMED personal fact / permanent preference / major goal / important constraint / final decision / memory | 落成 **proposal**，等人确认；确认后才算"用户说的" |

实现：`protocol/boundary.py::classify_write()`；不认识的写入一律按最保守处理。

```bash
python run.py propose fact "我决定主修方向是 AI 系统" --key decision.direction   # → 待确认
python run.py propose observation "他可能更偏工程方向"                          # → 允许，标记 INFERRED
python run.py propose list                                                    # 看有哪些待确认
python run.py propose confirm <id>                                            # 人点头 → 才落地
python run.py propose reject <id> --reason "不是这个学期的重点"
```

提议确认后，来源记成 **user**（因为是人确认的），状态 `CONFIRMED`。
被拒绝的提议**什么都不写**。

## 4 · 记忆写入策略（§7）

Agent 不能直接写记忆，只能产出 **`MEMORY_CANDIDATE`**：

```
Conversation
   ↓  Potential memory
   ↓  Importance check        重要性（是否具体、是否涉及偏好/决定/数字）
   ↓  Future relevance check  将来会不会用到（是否与目标/项目/记忆相关）
   ↓  Conflict check          与已有记忆是否同 key 但内容不同
   ↓  Memory candidate        → 等人提交
```

判定阈值（**启发式，写在代码里，可被推翻**）：

| 结果 | 条件 |
| --- | --- |
| `worthy` | 重要性 ≥ 0.5 且 未来相关性 ≥ 0.4 |
| `borderline` | 只满足其中一项 |
| `weak` | 两项都 < 0.4 |
| `needs_confirmation` | 与已有记忆冲突（**必须人裁决**） |

```bash
python run.py propose memory "以后每周日晚上复盘一次，这是个习惯"
python run.py propose confirm <id>       # 提交 → 写入并标 CONFIRMED
```

## 5 · Agent Action → Evidence（§8）

Agent 每执行一次动作，都要留下证据（而不是"口头汇报完成"）：

```
Agent → Tool → Result  ⇒  AgentAction Evidence
```

```json
{
  "source_type": "AGENT",
  "event": "agent_action",
  "subject": "Pigeon README",
  "data": {"action": "created_file", "target": "Pigeon README", "result": "success",
           "agent": "codex", "session": "sess_xxx"},
  "confidence": "LOW"
}
```

**置信度固定 LOW** —— 这是 agent 自述，不是事实。
它能不能让任务算完成，仍然由任务的 completion criteria 决定（见 COMPLETION_MODEL.md）。

## 6 · Agent 不能直接改任务状态（§9）

```
✗ agent:  task.status = done
✓ Agent Action → Evidence → Completion Criteria → Evaluator → DONE
```

* `uos.task.update` **只允许**改 `title / due_at / priority / tags / notes / project_id`；
* 传 `status` / `status_source` / `status_evidence` / `completion_criteria` 会**直接被拒绝**，并告知正确路径；
* `uos.task.update` 是 **YELLOW**：需要人批准（`approval_id`），一次批准只用一次；
* 没有 completion criteria 的任务，无论多少证据都只能得到 **UNKNOWN**。

## 7 · 同步策略（§5）

| 策略 | 什么时候用 | 行为 |
| --- | --- | --- |
| `SYNC_NEVER` | 不需要外部事实 | 一个来源都不碰 |
| `SYNC_IF_STALE` | **默认** | 只同步"旧了 / 从没拉过"的来源 |
| `SYNC_REQUIRED` | "看看 Pigeon 有没有新任务"这类 | 必须同步 |
| `SYNC_AFTER_ACTION` | 动作做完 | 把相关来源再拉一次确认结果 |

判定基于**每个来源自己的 `last_pull`**，不是"状态文件什么时候写的"。

## 8 · Agent 能调用的工具面（§11）

15 个标准工具，名字固定以 `uos.` 开头（Phase 5 又加了一个 `uos.timeline`）：

```
uos.context.query   uos.state.get      uos.memory.search   uos.task.list
uos.task.evaluate   uos.task.why       uos.project.get     uos.opportunity.list
uos.evidence.search uos.evidence.why   uos.sync.check      uos.sync.run
uos.event.append    uos.memory.propose uos.task.update
uos.timeline          # Phase 5 新增：只由证据 + 会话拼出来的时间线（回答"X 最近发生了什么"）
```

三种调用方式（CLI 只是其中一种；任何 Agent 运行时都能用后两种）：

```bash
python run.py api --list                                  # 列出工具与入参（机器可读）
python run.py api uos.state.get                           # 一次调用
python run.py api uos.task.list --payload '{"status":"open"}'
echo '{"tool":"uos.state.get","input":{}}' | python run.py api --batch    # 子进程协议
```

每次调用都会**进审计**（`agent` 字段写成 `protocol:<agent>`）。

## 9 · 工具输出（§12）

固定形状 —— **JSON 是机器接口**，Markdown 只是给人看的渲染：

```json
{
  "ok": true,
  "schema": "uos.tool_result.v1",
  "tool": "uos.task.evaluate",
  "as_of": "2026-10-12T04:20:00+00:00",
  "data": { "...": "工具自己的结果" },
  "freshness": {"state": "stale", "stale_sources": ["git:cairn"], "sources": [...]},
  "unknowns": ["3 个任务没有完成判据"],
  "conflicts": ["ev_123"],
  "notes": ["结论由证据 + 判据得出；本调用不会改动任务状态"]
}
```

## 10 · 契约的边界（Agent **不许**做的事）

| 不许 | 为什么 |
| --- | --- |
| 直接改 `task.status` | 状态必须由证据 + 判据得出（§9） |
| 自己写 CONFIRMED 事实 / 偏好 / 目标 / 约束 / 决定 | 那是"我"，不是"它"（§6） |
| 直接写记忆 | 只能产出候选（§7） |
| 把推断说成事实 | 推断只能是 `INFERRED` / `LOW` |
| 自己扩权 / 自己批准自己 | 批准只能由人给，且一次一用 |
| 读没注册过的来源 | explicit source registration |
| 改写事件历史 | 事件只追加 |
| 用 Markdown 当接口 | 机器接口是 JSON；文本只给人 |

