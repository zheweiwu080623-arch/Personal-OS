"""Agent Adapter —— 外部 Agent 稳定调用 University OS 的入口（Phase 8）。

三块，各管一件事：

* `manifest`   —— 机器可读的工具清单（名字 / 说明 / 入参 JSON Schema / 权限档），
                  **从既有 tool registry 生成**，不另写一份工具定义；
* `mcp_server` —— 最小 MCP 兼容服务端（stdio + 换行分隔的 JSON-RPC 2.0），
                  `tools/call` 只转发给 `protocol.tools.call`；
* `smoke`      —— 端到端演练：请求 → 上下文 → 同步 → 推理 → 工具调用 → 证据 →
                  状态评估 → 会话 → 回答。

它不实现任何新能力：CLI（`python run.py api ...`）与 MCP 走的是同一个 registry。
"""
from . import manifest, mcp_server, smoke

__all__ = ["manifest", "mcp_server", "smoke"]
