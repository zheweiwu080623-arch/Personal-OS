# 状态损坏 → 自检 → 重建

1. 自检（损坏后）：ok=False，不一致字段：['semester']
2. 重建：repaired=True
3. 再次自检：ok=True

## 重建后的状态（节选）

- 学期：(未设定 —— 等 Personal Context 注入)
- 目标：0 个
- 证据：7 条
- 事件重放：None 条事件
