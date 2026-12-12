# 编排报告：本周回顾一下，我该把注意力放在哪

- 识别意图：**weekly**
- 选中的上下文：8 条（不是全量）
- 缺失信息：无
- 推荐：先满足约束「每周四下午有实验课，不能安排别的事」，再谈推进 —— 否则计划会在现实里直接失效。

## 选项
- 按现有状态推进主线（保持连续性）
- 压缩范围，先拿到一个可验证的小结果
- 暂缓，先消除约束/缺口

## 执行轨迹（15 步）
```
✓ [ 1] Understand request：意图=weekly（命中 ['本周', '周回顾']，置信度 0.7）
✓ [ 2] Determine required context：需要：current_state、goals、projects、tasks、opportunities、constraints
✓ [ 3] Retrieve relevant context：从 7 条 context + 2 条记忆里选了 8 条（预算 12）—— 不是全量发送
✓ [ 4] Check current state：目标 2 · 项目 2 · 待办 3 · 风险 0
✓ [ 5] Identify missing information：没有关键缺口
✓ [ 6] External info required?：是 —— 需要 Cairn 的日程/任务
✓ [ 7] Tools required?：不需要外部工具
✓ [ 8] Analyze：选中上下文 8 条（目标 2 / 约束 2）；待办 3 条
✓ [ 9] Generate options：3 个选项：按现有状态推进主线（保持连续性）；压缩范围，先拿到一个可验证的小结果；暂缓，先消除约束/缺口
✓ [10] Decide / recommend：先满足约束「每周四下午有实验课，不能安排别的事」，再谈推进 —— 否则计划会在现实里直接失效。
✓ [11] Request permission：默认只产出建议（GREEN）；写操作要显式 --execute 且过权限层
✓ [12] Execute：未执行写操作（未传 --execute）
✓ [13] Record result：审计 id=aud_aeb2b951512c
✓ [14] Update State：状态无变化
✓ [15] Update Memory：没有值得长期保存的新信息 —— 不写（避免记忆污染）
```
