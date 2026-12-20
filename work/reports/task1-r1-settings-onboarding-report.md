# Task 1 R1 — Settings and Five-step Onboarding Report

日期：2026-12-20  
状态：IMPLEMENTED + BROWSER VERIFIED

## 1. Settings corner

Settings 位于 top bar 角落，不是一级导航。`#/settings` 在统一 Shell 中显示：

- Wallpaper global-service status / preferences / picker；
- existing classic Settings module。

Adapter 调用真实 `apps/cairn/modules/settings/panel.js::mount()`，注入：

- `api(method, path, body)`；
- toast；
- unified navigation；
- `mountWallpaper()`；
- applyLayout no-op。

真实 Settings 继续消费既有 APIs：prefs、profile、connectors、localdirs、modules、health、
backups、capabilities、flows。没有第二份 Settings DB。

## 2. Five-step Onboarding

五步：

1. Connect Sources；
2. Describe Interests；
3. Choose Modules；
4. Compose Capability Flow；
5. Appearance。

状态由真实 Owner/API 推断：

- configured connectors；
- profile keywords；
- flows count；
- stored theme；
- explicit `wizard.done.modules`。

First-run gate：

- default fresh Profile 会显示；
- 可跳过并写 `wizard.dismissed=true`；
- 可跳过单步并保存 `wizard.skipped`；
- 可完成并写 `wizard.completed_at`；
- 完成后进入 Today；
- 可从 Settings 的 `Reopen onboarding` 再进入；
- 不伪造 completed 状态；
- 不成为长期一级导航。

## 3. Browser evidence

- 默认 root 显示 first-run gate；
- 点击 skip 后 gate 消失，prefs 中只出现 dismissed，没有 completed_at；
- `#/onboarding` 重开显示五个 step cards；
- `#/settings` 成功 mount existing classic panel，并显示 Wallpaper picker；
- Settings open/close/reopen 无 duplicate listener/runtime exception。

## 4. Secret boundary

Settings adapter 不新增日志输出；报告与测试不复制 connector credentials。Preview 使用隔离
空 preferences/connectors；没有生产 secret 明文展示或写入。

## 5. Limitations

Settings classic panel 的某些嵌入式子面板回调用 no-op/受支持 callback 映射；核心
Sources / Appearance / Modes / Modules / Health / Local dirs / Wallpaper 由真实模块/API 提供。
没有为 R1 修改 settings/Owner schema。
