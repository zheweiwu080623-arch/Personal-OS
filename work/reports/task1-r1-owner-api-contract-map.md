# Task 1 R1 — Owner and API Contract Map

日期：2026-12-20

## 1. Read / presentation contracts

| Surface | API | Owner / semantics |
| --- | --- | --- |
| Today Briefing | `/api/digest?kind=both` | Cairn digest projection; not Evidence |
| Today Priority | `/api/attention` | Cairn attention projection; no frontend score recompute |
| Recommended / State | `/api/recommended`、`/api/state` | existing Cairn projections |
| System Handled | `/api/job-runs?days=2`、`/api/pending`、`/api/status` | job execution is not Task completion |
| Needs You / Activity | `/api/workspace/action-inbox` | explicit user action only |
| Habits | `/api/habits`、`/api/habits/:id/toggle` | Cairn habits/habit_logs Owner |
| Music | `/api/music`、`/api/music/scan`、`/api/music/stream` | local selected directory only |
| Calendar | `/api/state` events、`/api/schedule-loop/blocks`、`/api/status` | existing Calendar/schedule owners |
| Wallpaper | `/api/wallpapers`、prefs、use、shuffle、preview、video | existing local wallpaper prefs/media owner |
| Settings | prefs/profile/connectors/localdirs/modules/health/backups/capabilities/flows | existing Cairn control surfaces |
| Projects | `/api/workspace/hierarchies` | Research / Learning owners through Workspace read model |
| Project create/edit | `/api/research/projects*`、`/api/learning/projects*` | University OS respective Owners |
| TaskIntent | `/api/workspace/task-intents` | queued intent; not formal Task |
| Task command | `/api/workspace/tasks/:id/commands` | revision checked queued receipt |
| Learning material | `/api/learning/materials*`、`/:id/file` | Cairn durable bytes + UOS pending material |
| Research | fixed `/api/research/*` bridge | University OS Research Owner closed action set |

## 2. Non-inference rules

- 缺失 `requires_user_action` 是 unknown，不是 false；
- Task status/title/priority 不能推断 Needs You；
- Briefing 生成不产生 Evidence；
- Habit streak 不是 mastery；
- Job-run ok 不是用户 Task done；
- queued TaskIntent 不是 formal Task；
- queued command receipt 不是 applied state；
- PDF bytes stored 不是 inspected/learned；
- Calendar fact/proposed/inferred 不互转；
- Schedule block 不驱动 Wallpaper。

## 3. No new owners

R1 没有新增数据库、持久化 Owner、Task/Learning/Research schema 或迁移 production DB。
所有业务写操作仍走原有 API；浏览器 local state 只承载 UI preference、demo 或既有
Learning demo state，并持续标明边界。

## 4. Calendar / Wallpaper hard boundary

`wallpaper-engine.js` 没有 Calendar import/API/state 输入；`calendar.js` 没有 Wallpaper
import/调用。自动化测试确认 Calendar failure、route unmount 与 view switch 不改变
Wallpaper 实例。没有 Calendar-driven wallpaper rule engine。
