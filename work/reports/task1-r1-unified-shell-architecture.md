# Task 1 R1 — Unified Desktop Shell Architecture

日期：2026-12-20  
状态：IMPLEMENTED；浏览器运行态已验证。

## 1. Single entry

`apps/cairn/public/index.html` 将无 domain 的 `/` 导向
`/redesign.html#/today`。`redesign.html` 是唯一日常 Desktop Shell；legacy Workbench 与
classic 页面只保留兼容或 recovery 价值。

## 2. Shell composition

```text
Desktop Shell
├─ PrimaryNavigation（唯一）
│  ├─ Today
│  ├─ Calendar
│  ├─ Projects
│  └─ Activity / Inbox
├─ Application Header
│  ├─ Search
│  ├─ Notifications
│  ├─ corner Settings
│  └─ P5R / P3R theme switch
├─ Route-owned page surfaces
│  ├─ Today
│  ├─ Calendar
│  ├─ Projects / Project / Task
│  ├─ Activity / Inbox
│  ├─ Settings
│  └─ Onboarding
└─ Desktop-level services
   ├─ Wallpaper Engine browser layer
   ├─ Local Music audio runtime
   └─ Theme manager
```

## 3. Ownership boundary

- Shell 只拥有导航、路由、theme、全局服务生命周期与页面容器。
- Project / Task / Learning / Research 状态仍由既有 Owner API 持有。
- Briefing / Attention / Habit / Music / Calendar / Wallpaper 仍由各自既有 API 持有。
- 没有新增数据库、Owner Schema 或生产数据迁移。
- Settings panel 由 classic `modules/settings/panel.js` 的真实 `mount()` 渲染。
- Five-step Onboarding 使用真实 `/api/prefs`、`/api/profile`、`/api/connectors`、
  `/api/flows`、`/api/capabilities` 状态。

## 4. Page lifecycle

- 路由层持有当前 page controller epoch 与 AbortController。
- Today / Calendar 的 fetch 接收 AbortSignal；页面离开后迟到响应不能写回旧 root。
- Wallpaper Engine 与 Local Music 不在 page root 内，Shell 路由切换不销毁其运行时。
- Workbench 继续复用既有 `platform/module-host.js`，其重复 mount / cleanup 回归 26/26 通过。
- v13 页面是纯 renderer/controller，不另建第二个 ModuleHost。

## 5. Wallpaper lifecycle

`wallpaper-engine.js` 是单例 Desktop-level service：

- `start()` 幂等；整个浏览器生命周期 `startCount` 只增加一次；
- root 是 `document.body` 下的固定全屏图层，不在 `#v13-app` 内；
- Theme / Rotate / Random、P5R/P3R pools、image/video、picker 与 prefs 使用既有 `/api/wallpapers*`；
- Calendar 页面不 import、不调用、不监听 Wallpaper Engine；Wallpaper Engine 不读取 Calendar；
- Settings 只提供控制 UI，关闭 Drawer 不停止全局 service；
- 当前明确是 **Cairn browser wallpaper layer**，没有声称接入 Windows Wallpaper Engine 进程。

## 6. Local music lifecycle

`music-service.js` 创建独立 `<audio>`，位于路由 root 外：

- 路由切换不销毁播放器；
- 列表/扫描/stream 走既有 `/api/music*`；
- 隔离 Preview 使用空音乐目录，真实显示 0 tracks；
- 没有复制用户音乐或私人 localdirs。

## 7. Theme system

- 保留 P5R black/red、cut-corner、bold/Halftone 基因；
- 保留 P3R blue/white、mirror/Klein-blue/glass 视觉；
- v1.3 typography / spacing / tokens 仍是信息密度基座；
- 两主题截图已保存，平均像素色彩明显不同，不只是单一 token 替换。

## 8. Known architectural boundaries

- Calendar 是新 renderer 消费真实 Calendar/schedule Owner API；它没有复制全部 classic
  CalDAV 配置表单，connector 配置仍由现有 Settings/classic APIs 承担。
- Workbench 与 classic recovery routes 保留用于回滚与既有 deep link，但不占 Unified 主导航。
- Companion、Workflow DAG、Task mutation 扩展等仍明确属于后续阶段。
