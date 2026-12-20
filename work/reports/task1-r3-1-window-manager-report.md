# Native Overlay Window Manager 实测报告

## 构建

`apps\cairn\shell\build-companion.cmd` 使用 .NET Framework 4.x `csc.exe` 与已有 WebView2 SDK 成功构建：

`work\tmp\companion-host\PersonalOSCompanion.exe`

它不是新 Electron/Tauri 程序，也不读取 Owner 数据库。

## Native selftest

最终 binary 的原生 selftest：23 个状态全部 PASS，0 failed；WebView2 navigation ready；single-instance；primary modes 的真实 Win32 `WS_EX_TOPMOST` 均为 false。覆盖：

- Overlay 初始与明确目标 attach；
- 默认 Reserved Right Rail：Companion 占右侧 21.98%，目标缩到左侧且 overlap=0，离开模式恢复目标原 bounds；
- 目标被外部抬到 Companion 上方后，下一跟踪周期依据真实 Z-order 重新抬升且不抢焦点；
- 故意污染 Topmost 后清除 `WS_EX_TOPMOST` 并退到 peer 后方；
- 目标移动后同位移跟随；
- 目标 resize 后边界仍在目标/工作区内；
- `SWP_NOACTIVATE` 放到上方时前台 HWND 未改变；
- 相对 peer Z-order 放到另一顶层窗口之后且 Topmost=false；
- Compact 非 Topmost 且尺寸收缩；
- Expanded 非 Topmost、完整模式；
- Standalone 解除目标、非 Topmost；
- Hide/Show 与 Overlay 恢复；
- legacy Docked/Focus 状态和 Floating 兼容状态。

JSON 证据：`task1-r31-evidence\native-host-selftest.json`。

## 真实 VS Code 窗口

在本机启动隔离的 real VS Code Extension Development Host。Native 日志显示目标为 `Code.exe`、其真实 PID，并成功绑定。`GetWindowRect` 实测 Companion bounds 位于 VS Code target bounds 内，扩展样式 `WS_EX_TOPMOST` 不存在，PrintWindow 成功捕获 WebView2 渲染。

证据：`native-vscode-live-trace.json`、`native-vscode-overlay.png`、`context-bridge-trace.jsonl`。

## 真实 Word 与 Reserved Rail

新默认模式已在真实 `WINWORD.EXE` 窗口验证：在 1920×1200 Per-Monitor V2 物理像素下，Companion 为 `X=1498, Width=422`（21.98%），Word 为 `X=0, Width=1498`，overlap=0 px，Win32 Topmost=false。Word 仅被调整窗口范围，没有改文档、zoom 或保存状态。证据：`reserved-rail-live.json`、`native-word-reserved-window.png`、`native-companion-reserved-rail.png`。

## 未验证与限制

- 当前环境 1 个显示器；双屏/混合 DPI/竖屏/分辨率变化为 `NOT_RUN`。
- 自动化会话无法可靠把真实 VS Code HWND 切到最终前台，因此实时 trace 的 `foreground_is_vscode` 为 false；不使用该次观察宣称 focus 切换通过。无激活 Z-order 与相对 peer 关系由 native selftest 单独覆盖。
- 没有系统级 RegisterHotKey；Passive click-through 未启用，恢复入口为 Companion/tray。
- 用户拖动时暂停自动定位，Drag 完成再保存相对锚点；该交互适合人工验收，未纳入无人值守 selftest。
