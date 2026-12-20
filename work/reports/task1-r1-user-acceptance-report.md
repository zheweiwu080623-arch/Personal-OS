# Task 1 R1 — User Acceptance Report

日期：2026-12-20  
状态：IMPLEMENTED；独立 Preview 已实际启动并可由用户检查。

## 1. Preview

- URL：`http://127.0.0.1:35971/`
- Entry：`http://127.0.0.1:35971/#/today`
- Worktree：`<PERSONAL_OS_ROOT>\work\task-branches\unified-desktop-shell`
- Data：该 worktree 下 `work\tmp\task1-r1-preview`
- Listener：实测仅 `127.0.0.1:35971`；LAN mobile listener 关闭。
- Music：empty isolated directory；Wallpaper：isolated empty user directory + built-in R0 assets。

启动：

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\unified-desktop-shell\work\ops\task1-r1-preview-start.ps1'
```

停止：

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\unified-desktop-shell\work\ops\task1-r1-preview-stop.ps1'
```

## 2. User can actually do

1. `/` 默认进入 Today；
2. 用唯一导航切换 Today / Calendar / Projects / Activity；
3. 在角落打开 Settings；
4. Fresh Profile 看五步 Onboarding，可 Skip 或完成；之后可从 Settings 重开；
5. Today 看真实 Briefing、Priority、Needs You、Observed/System Handled/Next；
6. 创建/记录一个隔离 Habit；刷新后保留；
7. Local Music 扫描空的隔离目录并显示 local-only/empty；授权真实目录后由既有 API 播放；
8. Calendar Month/Week/Day 浏览隔离 Owner event，查看 TZ / truth / freshness；
9. P5R / P3R 切换；Wallpaper Theme/Rotate/Random prefs 与 picker；
10. Projects Owner-backed Catalog、Research/Learning Project create/edit、TaskIntent queued；
11. Activity explicit actions/warnings；
12. 1024/768 responsive。

## 3. What is not claimed

- Calendar-driven Wallpaper：**禁止，不存在**；
- Windows Wallpaper Engine native process：未集成；
- Native Desktop Shell / Hotkey / Active-app Detection：未实现；
- VS Code / Word / Premiere Adapters：未实现；
- 完整 Task edit/reorder/assign/dependency/archive：留给 R2；
- generic CourseVersion/LessonVersion：留给 R3；
- Research Experiment/Run control：未扩；
- 任意 DAG Workflow Engine：未实现；
- Code/Documents/Video real owner：仍 Unavailable；
- Self-improvement/tablet：不在 R1。

## 4. Automated acceptance

- R1 unified browser：**35/35 PASS**；
- v1.3 browser regression：**47/47 PASS**；
- Workbench browser regression：**26/26 PASS**；
- no runtime exceptions / unexpected failed requests。

## 5. Manual check for owner

打开 Preview 后建议依次检查：

1. Today P5R / P3R；
2. Onboarding Skip 与 Settings 重开；
3. Calendar Month → Week → Day，同时观察背景 Wallpaper 不变；
4. Settings 的 Wallpaper picker / mode；
5. Projects 的 Research/Learning owner cards；
6. Activity empty 或 explicit approvals；
7. habit 记录在隔离 Owner 中刷新保持。
