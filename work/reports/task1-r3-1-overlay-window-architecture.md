# Peer Overlay Window 架构

## 两个平级顶层 GUI

External Application 与 Personal OS Native Companion 是两个独立 Windows 顶层窗口。Companion 继续使用 WinForms + WebView2，没有嵌入 VS Code Webview、Word Task Pane 或 Premiere UXP Panel，也没有引入 Electron/Tauri。

数据方向固定为：

`External Application → Application-specific Adapter → authenticated loopback bridge → Application Context Manager → Native Companion → R2 Workspace API`

## 模式

- `Reserve 22%`（`reserved`，R3.1b 起的默认）：Companion 占据目标显示器工作区最右侧约 22%，目标应用自动调整到左侧剩余范围；二者不重叠。离开该模式、切换目标或 Hide 时恢复目标原始 `WINDOWPLACEMENT`。
- `Overlay`：可选；有目标时覆盖在目标窗口范围内，非永久 Topmost，不移动或缩小外部应用。
- `Compact`：520×176 设计尺寸，保留应用、Project/Task、Needs You 与 Expand。
- `Expanded`：860×760 设计尺寸，显示完整共享工作区与外部上下文。
- `Standalone`：主动解除目标，恢复保存的正常桌面窗口，非 Topmost。
- `floating` / `docked` / `focus`：只作为旧 R3 兼容入口保留；docked/focus 沿用 legacy topmost 语义，不是默认体验。

## TargetWindowTracker

目标身份按进程而非标题：`Code.exe`、`WINWORD.EXE`、`Adobe Premiere Pro.exe`。`GetForegroundWindow`、`GetWindowThreadProcessId`、`GetWindowRect`、`IsWindow`、`IsIconic`、`IsZoomed` 和 `SetWindowPos` 驱动生命周期。

1. 前台窗口属于受支持进程时，切换到该 HWND；同一应用多个窗口因此优先实际前台实例。
2. 前台是 Companion 自身时保留原目标，避免点击 Companion 后解除绑定。
3. 其他应用位于前台时，Companion 只在 Z-order 上退到该窗口之后，不使用全局 Topmost 覆盖它。
4. 目标最小化时自动隐藏；恢复时以 `SWP_NOACTIVATE` 显示。
5. 目标销毁时解除旧 HWND 并回到可恢复入口；新的受支持窗口可重新绑定。
6. 启动时若前台并非受支持应用，允许绑定一个真实存在的受支持主窗口；它仍不会覆盖当前其他前台应用。

位置使用目标矩形内的相对锚点 `anchor_x` / `anchor_y`，随移动、resize、maximize、restore 重新计算并限制到目标所在显示器的 WorkingArea。用户拖动/缩放后更新锚点和模式尺寸。

## Z-order 与输入

- 目标位于前台：`SetWindowPos(... SWP_NOACTIVATE)` 把 Companion 放到其上方，acquire 不调用 `SetForegroundWindow`。
- Companion 被用户点击：它可以正常持有键盘焦点；Win32 不允许两个顶层窗口同时拥有键盘焦点，因此输入仍归实际点击的窗口。
- 其他应用位于前台：显式放到该窗口之后；不无条件覆盖。
- 仅 legacy docked/focus 使用 Topmost；Reserved/Overlay/Compact/Expanded/Standalone 均要求真实 Win32 `WS_EX_TOPMOST=false`。
- `Esc` 在前端从 Overlay/Expanded 收为 Compact；Hide 通过 tray 恢复。
- Reserved 模式不靠 Topmost 维持可见，而是通过左右互不重叠的工作区保证可见；Z-order 每个周期按实际前后顺序检查，修复用户点击目标应用后 Companion 偶尔留在目标下方的问题。

## DPI 与多屏

启动时尝试 `SetProcessDpiAwarenessContext(-4)`（Per-Monitor V2），失败时退回 `SetProcessDPIAware()`。所有目标重定位按目标所在 Screen 的 WorkingArea 裁剪。当前机器实测只有 1 个显示器，因此双屏、混合 DPI、竖屏和分辨率变化仍属于未验证限制，不外推为通过。
