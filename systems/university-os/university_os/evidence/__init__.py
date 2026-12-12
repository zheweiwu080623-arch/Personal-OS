"""Evidence & Synchronization Layer（Phase 16）。

这一层解决的问题只有一个：

    **"现实世界发生了什么"如何变成"系统可以据以更新状态的东西"。**

它刻意**不**做的事：不做智能推断、不给任务自动打勾、不读没有注册过的来源。

数据流（单向，可回溯）：

    Source Adapter           注册过的来源（文件系统 / Git / 邮件 / 日历 / 设备 / 用户 …）
        ↓  discover → pull → normalize → emit_evidence
    Evidence                 一条"发生了什么"的记录（带来源、时间、置信度、出处）
        ↓
    Event Log                只追加的事实历史（永不修改）
        ↓
    Evidence Evaluation      证据 + 完成判据 → DONE / PARTIAL / BLOCKED / UNKNOWN
        ↓
    State Update             更新 Current State（证据不满足判据就绝不改状态）

三条硬规矩（写进代码，不靠自觉）：
  1. **证据 ≠ 完成**：任何证据都不会自动把任务标成 DONE，必须过 Completion Criteria；
  2. **只有注册过的来源能进入系统**（explicit source registration）；
  3. **事件历史只追加**，状态坏了就从事件重算，而不是手改。
"""

from .model import (  # noqa: F401
    CONFIDENCE_LEVELS,
    EVIDENCE_STATUS,
    SOURCE_TYPES,
    Evidence,
    confidence_at_least,
    default_confidence,
    event_family,
)

__all__ = [
    "Evidence",
    "SOURCE_TYPES",
    "CONFIDENCE_LEVELS",
    "EVIDENCE_STATUS",
    "default_confidence",
    "confidence_at_least",
    "event_family",
]

