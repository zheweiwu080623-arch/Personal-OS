# Task 1 R1 — Navigation and Routing Report

日期：2026-12-20  
状态：PASS

## 1. Canonical routes

| Route | 入口 | 运行行为 | 数据来源 |
| --- | --- | --- | --- |
| `/` → `#/today` | Today | 默认首页 | digest / attention / habits / music / workspace inbox |
| `#/calendar` | Calendar | Month / Week / Day | `/api/state`、schedule-loop blocks |
| `#/projects` | Projects | Owner-backed Catalog | `/api/workspace/hierarchies` + Research/Learning owners |
| `#/projects/:kind:id` | Projects | Project Workspace | Owner hierarchy |
| `#/projects/.../tasks/:id` | Projects | Task-first workspace / command queue | Owner hierarchy / commands |
| `#/activity` | Activity | Activity + explicit Inbox | `/api/workspace/action-inbox` |
| `#/settings` | corner Settings | 真实 classic Settings + Wallpaper picker | prefs/profile/connectors/modules/health/localdirs |
| `#/onboarding` | first-run / reopen | 五步 Onboarding | prefs/profile/connectors/flows/capabilities |
| `#/tasks` | auxiliary | All Tasks | Owner hierarchy |

## 2. Compatibility

- `#/home` 在正式模式转换成 `#/today`；显式 `?demo=1` 仍可看原 Control Room 设计样本。
- `#/inbox` 转换成 `#/activity`。
- Research / Learning 旧路径保留为 Projects lens 或现有工作区，不再占 Primary Navigation。
- Workbench typed routes、classic `?classic=1&tab=...` 保留 recovery；
  它们不再承担正式并列主 Shell。

## 3. Primary navigation proof

浏览器实测 DOM 顺序：

```text
Today
Calendar
Projects
Activity
```

Settings 是 top bar 角落链接，不存在一级导航项。More 菜单只放 All Tasks、Research/Learning lens、
Workflow capability 与 unavailable Companion 入口。

## 4. Route safety

- 默认 root pathname 实测为 `/redesign.html`、hash `#/today`；
- unknown route 仍走 explicit Not Found；
- malformed typed ref 不猜对象；
- Activity sample data 只在 demo；live 模式读取真实 action inbox；
- Research / Learning live fixture 均显示在 Owner-backed Projects route。

## 5. Evidence

- `task1-r1-test-results.json#unified-r1-browser`：35/35 PASS；
- `task1-r1-evidence/browser-trace.json`；
- `v13-browser-regression`：47/47 PASS，覆盖旧 Project/Task/Learning demo routes；
- `workbench-browser-regression`：26/26 PASS，覆盖 typed Workbench recovery routes。
