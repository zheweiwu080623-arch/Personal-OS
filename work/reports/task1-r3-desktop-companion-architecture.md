# Task 1 R3 — Desktop Companion Architecture

日期：2026-12-20  
状态：IMPLEMENTED — VS Code Sidecar MVP

## 1. Runtime inspection and technical decision

现有 `apps/cairn/shell/PlannerShell.cs` 证明项目已有可用的最小桌面技术栈：

- System .NET Framework 4.x `csc.exe`；
- Microsoft WebView2 SDK；
- WinForms + WebView2；
- 无 Rust/.NET SDK/Electron/npm 新依赖。

R3 没有引入 Electron/Tauri。新增 `CompanionShell.cs`：

- native window host：WinForms；
- renderer：WebView2，加载本地 authenticated bridge 的 `companion.html`；
- lifecycle：独立 Mutex、tray、show/hide/shutdown；
- IPC：只连接用户本地 loopback bridge URL；
- installer：暂不新增安装器；由隔离 Preview 脚本编译/启动；
- Windows integration：工作区状态文件、tray、窗口持久化；
- security boundary：NavigationStarting 仅允许 `127.0.0.1`；不启动或读取 3210；
- future portability：非 Windows 可在 adapter/bridge contract 后另做 native host，不在 R3。

## 2. Layer architecture

```text
VS Code Extension
  ↓ context metadata / explicit selection only
Authenticated loopback Bridge (:configured, 127.0.0.1)
  ↓ state + allowlisted Personal OS API proxy
Native Personal OS Companion Window (WinForms + WebView2)
  ↓ reads only
R2 Personal OS Workspace APIs / existing Owners
```

Extension 不访问 production DB。Companion 不绕过 Personal OS API 写 Owner。Bridge 仅把 user-explicit
TaskIntent POST 代理到既有 API，不直接写 Owner 文件。

## 3. Native window modes

`CompanionShell.cs` 实现：

- **Floating**：独立、可拖动、可调整大小、非 topmost，保存 floating bounds；
- **Docked**：靠当前工作区右侧、宽度可配置（默认 430）、可调大小、topmost；
- **Focus**：较窄 470px、高至 700px、topmost、轻量上下文；
- **Hide / Show**：窗口隐藏到 tray，可恢复；
- **shutdown**：tray Exit，释放 WebView/NotifyIcon；
- single instance：`Local\PersonalOSCompanionShell_v1`；
- state persistence：`window-state.json` 保存 floating x/y/width/height/mode；
- UI 通过 WebMessage 请求模式；tray 也可切换模式。

Docked 是 Windows 工作区边缘对齐 + topmost，不是申请 AppBar 保留桌面工作区的系统级 dock；
这是有意的 MVP 边界，报告不把它夸称为 OS AppBar。

## 4. Windows-supported proof

实际编译 `PersonalOSCompanion.exe`；native selftest：

- started=true；
- single_instance=true；
- webview_ready=true；
- Floating → Docked(x=1106,width=430,height=960,topmost=true) →
  Focus(470×700,topmost=true) → Hidden → Show/Floating；
- shutdown=true；
- 7 个 state trace 全部记录，见 `native-host-selftest.json`。

## 5. Independent lifecycle

Companion 不由 SPA route 管理，也不随 Today/Calendar/Wallpaper route 切换销毁。它通过 bridge
独立 connect/disconnect/reconnect——VS Code 断开后显示 Stale/Disconnected，不会恢复旧数据当实时；
隐藏窗口不改变 R2 API 或 Owner。Calendar/Wallpaper 模块没有被 Companion 调用或改变。

## 6. Editing boundary

Companion 无内置代码/文档/视频编辑器，没有 repository copy、Apply、Commit、Run 假按钮。
通用 `ApplicationContextAdapter` 已定义 `proposeEdit` / `applyApprovedEdit`，但 R3 返回
unsupported/not_authorized；Word/Premiere 均为 NOT_CONNECTED。
