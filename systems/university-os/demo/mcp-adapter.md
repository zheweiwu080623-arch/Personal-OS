# demo/mcp-adapter —— Agent 适配器（Phase 8）的真实输出

> 2026-10-12 实跑。前两节跑在**临时数据目录**上（演练自带一份 synthetic fixture），
> 第三节是**官方 MCP SDK** 当客户端的联调记录（临时 venv，没进项目依赖）。

---

## 1 · 外部 Agent 能发现什么

```bash
python run.py mcp manifest
```

```
# Agent Adapter 工具清单：21 个（权限档来自 tool registry，不是另写一份）
- **uos.agent_context**　[green]　Agent 进门的唯一入口：一次拿到处理这个请求所需的**最小**上下文（state/goals/constraints/projects/tasks/memory/evidence/freshness/unknowns/conflicts）｜权限：green —— 可直接调用（只读，或只写本系统自己的数据）
    入参：request, domains, types, freshness, limit, allow_sync　（* = 必填）
- **uos.task.evaluate**　[green]　用证据 + 完成判据评估一个任务（DONE/PARTIAL/BLOCKED/UNKNOWN）｜权限：green —— 可直接调用（只读，或只写本系统自己的数据）
    入参：task_id*　（* = 必填）
- **uos.task.update**　[yellow]　改任务的可编辑字段（标题/截止/优先级/标签）——**不能改 status**｜权限：yellow —— 需要人工放行：带 approval_id 才执行，否则返回 blocked
    入参：task_id*, fields*, approval_id　（* = 必填）
…（其余 14 个略；完整清单一句话就能再打一遍）
```

## 2 · 端到端演练（一条命令跑通整条链路）

```bash
python run.py mcp smoke
```

```
# Agent Adapter 端到端演练：✅ 通过
- 链路：请求 → 上下文 → 同步 → 推理 → 工具调用 → 证据 → 状态评估 → 会话 → 回答

| 环节 | 结果 | 说明 |
| --- | --- | --- |
| initialize | ✅ | 握手成功，协议 2025-06-18，服务端 university-os |
| tools/list | ✅ | 发现 21 个工具（含 uos.agent_context 这个进门入口） |
| session/start（标准工具） | ✅ | 会话已开（走 tools/call，不依赖扩展方法） |
| agent_context | ✅ | 拿到上下文：2 条（预算 8）、目标 1、缺口 2 |
| sync | ✅ | 同步完成：新增 1 条证据（策略 SYNC_REQUIRED） |
| evidence/search | ✅ | 按任务查到 1 条证据 |
| task/why | ✅ | 任务结论 = DONE（判据：commit_exists；证据 1 条） |
| memory/propose | ✅ | 产出记忆候选（未写入记忆） |
| permission/yellow | ✅ | 未批准的 yellow 调用被拦下（没有改动任何字段） |
| permission/forbidden | ✅ | 直写 status 被拒：不能直接改 status（§9）… |
| pipeline/reasoning | ✅ | 推理完成（14 步）；动作产生了 1 条证据 |
| session/persisted | ✅ | 会话已落盘：工具 10 次、上下文 2 条、动作 1 个、证据 1 条、记忆候选 2 个、未解决 1 项 |
| session/扩展方法仍可用 | ✅ | 旧客户端的 uos/session/* 还在（只是不再是唯一路径） |

## 最终回答
已有 1 条相关证据与 2 条上下文，可以据此给出有依据的建议。

任务结论：**DONE**（来自证据 + 判据，不是谁说了算）
```

（会话 id 与任务 id 每次跑都不一样 —— 数据落在临时目录里，跑完就删。）

## 3 · 官方 MCP SDK 当客户端连上来（关键验证）

```python
# 临时 venv 里的一次性脚本（没有给项目加任何依赖）
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

params = StdioServerParameters(command=PY, args=["-X", "utf8", RUN, "mcp", "serve"])
async with stdio_client(params) as (read, write):
    async with ClientSession(read, write) as session:
        init = await session.initialize()
        tools = await session.list_tools()
        res = await session.call_tool("uos.agent_context", {"request": "…", "limit": 4})
```

```
initialize: university-os 1.0.0 | protocol 2025-06-18
instructions: 你是外部 Agent，University OS 是你的外部个人上下文工具（它本身不是 Agent）…
tools: 17 | has agent_context: True
agent_context schema keys: ['allow_sync', 'domains', 'freshness', 'limit', 'request', 'types']
agent_context annotations: read_only_hint=True destructive_hint=False idempotent_hint=True open_world_hint=False
call_tool is_error: False
tool: uos.agent_context | ok: True | context: 0 | unknowns: 3
bad call rejected: MCPError 入参不合法：缺少必填参数：task_id
unknown tool rejected: MCPError 没有这个工具：uos.nope
```

（`context: 0` / `unknowns: 3` 是因为连的是一个**空数据目录** —— 它没有假装知道什么。）

---

> 想自己复现：`python run.py mcp manifest` · `python run.py mcp smoke` ·
> `python run.py mcp serve`（挂到 MCP 客户端里）。
> 详见 [AGENT_ADAPTER_REPORT.md](../AGENT_ADAPTER_REPORT.md)。
