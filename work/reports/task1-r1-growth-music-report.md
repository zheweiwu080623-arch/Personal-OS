# Task 1 R1 — Growth / Habits and Local Music Report

日期：2026-12-20  
状态：IMPLEMENTED + OWNER-BACKED

## 1. Growth / Habits

Today 的 Growth section 使用 Cairn 既有 Owner：

- `/api/habits`
- `/api/habits/:id/toggle`
- SQLite `habits` / `habit_logs` 的既有 store owner

显示：

- habit list；
- icon/name；
- recorded day count；
- done-today 状态；
- real toggle button。

隔离 Preview 从空用户库开始。自动化测试创建 `R1 Owner Habit`，点击 `Record today` 后
`/api/habits/:id/toggle` 持久化，Today 重新读取并显示 `Done today`。没有伪造 streak
history，也没有把 streak 当 mastery。

## 2. Local Music

`v13/music-service.js` 是 Shell-level 单例：

- 读取 `/api/music`；
- `Scan library` 调 `/api/music/scan`；
- 播放走 `/api/music/stream`；
- Previous / Next / Play / Pause 由常驻 audio runtime 管理；
- audio 元素位于 route root 外，离开 Today 不会销毁。

UI 明确标记 `LOCAL-ONLY`。隔离 Preview 的 music directory 是空临时目录，
真实显示 `0 tracks` / `No current track`，没有读取或复制用户私人音乐。

## 3. Tests

- `media.test.mjs`：wallpaper/media/music scan/stream/security tests PASS；
- `study-routes.test.mjs`：Habits CRUD/toggle/streak/route tests PASS；
- `unified-r1-browser`：Habit toggle、empty local music、route-independent audio service PASS。

## 4. Limitations

真实个人音乐目录需要用户在 Settings/localdirs 中授权；R1 不复制任何私人路径或文件。
浏览器自动播放策略仍可能阻止无用户手势播放，此时 UI 保留明确错误，不宣称播放成功。
