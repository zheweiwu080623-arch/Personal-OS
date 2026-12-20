# Task 1 R1 — Module Lifecycle Report

日期：2026-12-20  
状态：PASS for implemented R1 surfaces

## 1. Lifecycle owners

### Route controller

`v13/app.js` owns:

- current route；
- page render epoch；
- current page AbortController；
- per-route hydration；
- global overlays；
- Settings / Onboarding mount triggers。

Today 和 Calendar fetch 都接收 signal；离开/刷新时旧请求失效，不能用迟到结果覆写当前页。

### Existing ModuleHost

`apps/cairn/public/platform/module-host.js` 没有被复制或重写。Workbench 仍使用原 ModuleHost，
负责 single root、stable key、AbortController、duplicate mount protection、cleanup、unmount、
refresh/focus。回归实跑 26/26，其中重复 Home/Tasks 进入后 host size 保持 1。

### Desktop services

- Wallpaper Engine：Shell bootstrap 调一次 `start()`；页面 root 外常驻；
- Local Music：Shell bootstrap 调一次 `start()`；audio 元素在 body；
- Theme：document/body dataset + existing prefs；
- Settings Drawer/route：只创建控制 UI，不拥有 Wallpaper 运行态。

## 2. Explicit cleanup and independence tests

真实 Chrome 实测：

1. Shell start → wallpaper `startCount = 1`；
2. Today → Calendar → Projects → Activity → Settings → Today，`startCount` 始终 1；
3. Wallpaper root 是同一个 DOM node，始终只有一个 `#wallpaper-engine-root`；
4. Settings 打开、更新 mode 后，Wallpaper service 不重启；
5. Calendar API `/api/state` 注入失败时，Calendar 显示真实 warning/empty，
   Wallpaper 仍运行且仍是同一实例；
6. route 不产生 uncaught exception 或 unexpected failed request；
7. 1024 / 768 无页面级横向 overflow；
8. audio 元素在 page root 外，不随 Today unmount 被销毁。

## 3. Classic module adapters

- Settings：真实 `modules/settings/panel.js::mount()` 被挂到 `#unified-classic-settings-host`，
  ctx 提供 API、toast、nav、wallpaper mount callback。
- Onboarding：五步状态与 writes 使用真实 prefs/Owner APIs；Settings/Help 可重开。
- Today Priority / Briefing / Attention / Activity classic 文件仍在 R1 树中且 provenance 完整；
  Unified Today renderer 消费相同真实 API，不重算 Owner priority。
- Calendar / Habits / Music / Wallpaper 的核心逻辑由函数级/API 边界进入统一 Shell，
  没有加载第二个 classic `app.js` bootstrap。

## 4. Known limitations

classic `AttentionBand`、`today-priority`、`settings` 原实现的 fully reversible unmount
仍不是原有源码能力。本轮没有把旧 IIFE 直接无清理地重复挂入 v13；新 R1 surfaces 由 route
controller/global services 管理，legacy classic/Workbench 仍在兼容页面中使用原生命周期。
