# Task 1 R1 — Today Restoration Report

日期：2026-12-20  
状态：IMPLEMENTED + BROWSER VERIFIED

## 1. Today sections

Today 是默认首页，保持 Personal Life & Attention 语义：

- Daily Report / Briefing；
- Today Priority；
- Needs You；
- Observed；
- System Handled；
- Next；
- Growth / Habits；
- Local Music。

它是只读投影与用户控制面，不重算 Owner priority，不把 Briefing 当 Evidence，不把 job-run
当 Task 完成。

## 2. Real sources

`v13/today.js::loadToday()` 并行读取：

- `/api/digest?kind=both`
- `/api/attention`
- `/api/state`
- `/api/recommended`
- `/api/job-runs?days=2`
- `/api/pending`
- `/api/status`
- `/api/habits`
- `/api/workspace/action-inbox`

每个请求独立 settled；失败项保留 warning，不把 unavailable 写成 0。

## 3. Semantics

- Briefing：展示真实早报标题、生成时间与 Top；没有项时明确空，不生成 sample。
- Priority：只读取 attention 的 P0/P1，不改写 why/source。
- Needs You：使用 explicit action inbox 或 `requires_user_action=true`；空态文案明确
  “Observed warnings are not promoted”。
- Observed：显示真实 source state / age。
- System Handled：显示 job-run 状态，注明不是 Task 完成。
- Next：来自 attention today blocks；缺失时显示未提供。

## 4. Browser evidence

`unified-r1-browser` PASS：

- Today 是 root redirect；
- P5R / P3R Today screenshots；
- real digest、Owner inbox 或 truthful empty；
- classic API 回归：Today Priority、Briefing Panel、Activity Panel 均通过。

截图：

- `01-onboarding-first-run-p5-1440.png`
- `02-today-live-p5-1440.png`
- `03-today-live-p3r-1440.png`
- `09-today-1024.png`
- `10-today-768.png`

## 5. Limitations

Needs You 当前主要显示 workspace explicit action inbox；其他未来 control-plane 来源只有在
其现有 API 明确给出用户动作字段时才能进入。未知字段继续保持 unknown。
