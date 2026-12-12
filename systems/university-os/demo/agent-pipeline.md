# 一次自适应流水线（14 步，含被跳过的步骤）

# Agent 流水线：早上好，今天该干什么
- Session：sess_ba57bddef995
- 意图：morning
- 推荐：已有 1 条相关证据与 6 条上下文，可以据此给出有依据的建议。

## 选项
- 推进主线
- 先消除缺口

## 步骤
```
✓ [ 1] CLASSIFY INTENT：意图=morning（命中 ['早上', '今天该']，置信度 0.7）
✓ [ 2] CHECK CURRENT STATE：目标 2 · 项目 1 · 待办 1 · 风险 0
✓ [ 3] CHECK CONTEXT REQUIREMENTS：需要：state、goals、constraints、tasks
✓ [ 4] CHECK SOURCE FRESHNESS：state=stale；旧/从没拉过：git:demo；不可用/离线：无
✓ [ 5] SYNC ONLY NECESSARY SOURCES：SYNC_IF_STALE → 同步 git:demo：ok（新增 1 条证据）
✓ [ 6] RETRIEVE CONTEXT：从 5 条 context + 1 条记忆里选了 6 条（预算 12）
✓ [ 7] RETRIEVE RELEVANT EVIDENCE：命中 1 条证据
✓ [ 8] AGENT REASONING：选中 6 条上下文 / 1 条证据；缺口 0 项；冲突 0 项
✓ [ 9] PLAN / RECOMMENDATION：已有 1 条相关证据与 6 条上下文，可以据此给出有依据的建议。
· [10] PERMISSION CHECK：没有要执行的动作
· [11] EXECUTION：未执行：没有要执行的动作
· [12] CAPTURE RESULT AS EVIDENCE：没有执行动作 → 没有可捕获的结果（预期行为）
· [13] UPDATE STATE：状态无变化（没有东西真的变了）
· [14] OPTIONALLY WRITE MEMORY：没有值得长期保存的内容 —— 不产出候选（避免记忆污染）
```
