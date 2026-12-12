"""基础工作流：morning / evening / weekly / planning / review / decision / opportunity。

它们全是**同一套数据的七种问法**，不各自维护自己的真相：
    读 Current State / Context / Memory / Goals / Tasks / Opportunities
    → 分析 → 产出结论 + 下一步
每个工作流都会写一条审计，产物落 `personal/outbox/`。
"""

WORKFLOWS = ["morning", "evening", "weekly", "plan", "review", "decision", "opportunity"]

from . import decision, evening, morning, opportunity, plan, review, weekly  # noqa: E402

__all__ = ["WORKFLOWS", "morning", "evening", "weekly", "plan", "review", "decision", "opportunity"]

