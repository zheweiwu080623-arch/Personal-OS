# Task 1 R1 — Independent Wallpaper Engine Report

日期：2026-12-20  
状态：IMPLEMENTED + BROWSER VERIFIED

## 1. Product boundary

Wallpaper Engine 是本 R1 的 Desktop-level browser wallpaper service。它不复用 Calendar
状态，不接受 Calendar event/date/state 作为输入，不创建 Calendar-driven wallpaper。

最新执行基线明确把二者定义为完全独立功能；旧的“Calendar → Dynamic Wallpaper 规则”
提案已被本轮授权取代，没有实现。

## 2. Implemented runtime

`v13/wallpaper-engine.js`：

- singleton；
- `start()` 幂等；
- root 挂在 `document.body`，不在 routed page root；
- image background + video layer；
- `/api/wallpapers` 读取库、map、prefs、pools；
- `/api/wallpapers/:id/use` 选图；
- `/api/wallpapers/prefs` 持久化 mode/period；
- `/api/wallpapers/shuffle` 执行现有 rotate 逻辑。

保留已有模式：

- Theme；
- Rotate；
- Random；
- P5R / P3R style pools；
- image / video；
- picker；
- preferences；
- use / shuffle。

## 3. Settings connection

Settings 页面内嵌真实 Wallpaper preferences / picker；它只发送控制请求。关闭 Settings
不销毁 service。服务故障只影响自身状态，不影响 Calendar。

## 4. Independence proof

Real Chrome E2E 35/35：

1. start Shell 后 `startCount=1`；
2. Today → Calendar → Projects → Activity → Settings → Today 始终 `startCount=1`；
3. `#wallpaper-engine-root` 始终只有 1 个且是同一 DOM node；
4. Calendar Month/Week/Day 切换不改变 service；
5. Settings 打开关闭或更新 Preferences 不重启 service；
6. 注入 Calendar `/api/state` failure，Wallpaper 仍运行；
7. Theme switch 把全局图层从 P5R 切到 P3R，但没有新建 second service；
8. no runtime exception / failed request。

## 5. Resource boundary

Preview 的 `PLANNER_WALLPAPER_DIR` 指向隔离空目录；仍可显示 R0/base 已存在的内置视觉资源。
没有复制用户壁纸目录、prefs 或私人媒体。

## 6. Limitations

当前交付是 **Cairn browser wallpaper layer**，不是 Windows Wallpaper Engine 外部进程的
native IPC 集成。只有在用户本机配置/授权目录后才能扫描个人壁纸；未配置时显示真实的空/
未配置状态。
