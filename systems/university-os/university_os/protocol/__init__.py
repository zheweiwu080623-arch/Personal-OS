"""Agent ↔ University OS Protocol（Phase 17）。

这一层不做新功能，只做一件结构性的事：**把 University OS 以协议的方式暴露给 Agent。**

分工写死在这里：

    Agent（Agent Runtime + LLM）         University OS
    ----------------------------         ----------------------------
    Understand  理解请求                  Context / State / Memory
    Reason      推理                      Goals / Projects / Tasks
    Plan        规划                      Opportunities / Evidence
    Decide      决策                      Events / Sources
    Ask         提问（要更多上下文）        Permissions / Audit
    Execute     执行（经权限层）
    Reflect     反思（把结果变成证据）

三条来自构建指令的硬规矩：
  1. **Agent 不能直接改任务状态**（§9）：要走 Action → Evidence → Criteria → Evaluator；
  2. **Agent 不能自己写 CONFIRMED 个人事实 / 永久偏好 / 重大目标 / 重要约束 / 最终决定**（§6）：
     只能**提议**，等人确认；
  3. **Agent 不能直接写记忆**（§7）：只能产出 `MEMORY_CANDIDATE`，由人提交。

模块地图：
    freshness.py        状态/来源新鲜度 + 同步策略（SYNC_NEVER / IF_STALE / REQUIRED / AFTER_ACTION）
    boundary.py         读写边界、提议（proposal）、记忆候选策略
    sessions.py         Agent Session（"刚才到底做了什么"）
    context_packet.py   uos.agent_context() —— Agent 与 OS 之间的桥
    tools.py            15 个标准工具（uos.*）
    pipeline.py         自适应请求流水线（15 步，按需跳步）
    timeline.py         "X 最近发生了什么？"——只由证据 + 会话拼出来的时间线
"""

from . import (boundary, context_packet, freshness, pipeline, sessions, timeline,  # noqa: F401
               tools)

__all__ = ["freshness", "boundary", "sessions", "context_packet", "tools", "pipeline",
           "timeline"]

