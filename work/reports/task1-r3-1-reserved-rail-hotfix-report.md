# Reserved Right Rail 与点击隐藏修复报告

## 用户反馈

点击 VS Code 时 Personal OS 偶尔隐藏；希望 Personal OS 固定占据屏幕右侧约 1/4–1/5，由 VS Code 自动让出右侧范围，并尝试让 Word 文档页位于左侧。

## 复现证据与根因

Native test log 记录了真实点击后的不稳定目标序列，例如同一 `Code.exe` PID 在 `X=-8,Y=0,Width=1330,Height=1210` 与 `X=201,Y=100,Width=1523,Height=1013` 两个顶层 HWND 间切换，并出现 `target detached: target_window_closed → target attached`。

【读码 + 实测】有三个叠加根因：

1. 旧 Z-order 逻辑只在 `lastZOrderKey` 改变时执行。用户点击目标应用后，Windows 已把目标抬到 Companion 上方，但缓存仍认为“已经在上面”，因此不会再抬升，表现为 Companion 消失。
2. `GetForegroundWindow()` 返回的 HWND 可能是同一进程的 owned/popup/临时顶层窗口。直接跟随原始 HWND 会跳到错误矩形或失效句柄。
3. 其他前台窗口本身位于 Topmost 层时，旧逻辑把 Companion 插到该 HWND 后面，可能使 Companion 的 Win32 `WS_EX_TOPMOST` 位被意外设置，而 `Form.TopMost` 属性仍为 false。

## 修复

- `ResolveTrackingWindow` 使用 `GetAncestor(GA_ROOTOWNER)` 归一窗口根，验证进程、可见性、非最小化及最小 300×200 矩形；多个真实主窗口仍按当前真实前台实例切换。
- 每个 120 ms 跟踪周期检查实际顶层 Z-order，而不是复用“做过一次”的缓存。目标在前台时只用 `SWP_NOACTIVATE` 协调；其他前台窗口为 Topmost 时不跟随进入 Topmost 层。
- `EnsureWindowBelowPeer` 改为明确 `HWND_BOTTOM`，`ClearUnexpectedTopmost` 使用 `HWND_NOTOPMOST`；所有 primary mode 检查和 selftest 都核对真实 `WS_EX_TOPMOST`。
- 原生 selftest 新增：目标被抬到 Companion 上方后能重新协调；故意设置 Topmost 后能清除并退到 peer 后面。最终 23/23 states PASS，0 failed。

## 新的默认模式：Reserve 22%

- 新增 `reserved` 模式并设为默认；旧 `overlay`、`compact`、`expanded`、`standalone` 仍保留。
- Rail 位于目标所在显示器 WorkingArea 最右侧，宽度为目标工作区的 22%，并限制在 300–600 px。
- 目标窗口自动改为左侧剩余区域；支持 VS Code 与 Word 的普通窗口，以及在前台交互时恢复 maximize 后改为左侧平铺。
- 保存目标原始 `WINDOWPLACEMENT`。切换目标、回到其他模式、Hide 或正常退出时恢复原窗口范围；不修改文档内容、Word zoom、VS Code buffer 或应用内部布局。
- 因为左右矩形不重叠，点击 VS Code/Word 不再依赖 Z-order 才能让右侧 Companion 可见；Z-order 修复仍保留，避免其他场景隐藏。

## 真实窗口实测

1920×1200 Per-Monitor V2 物理像素下：

- Companion：`X=1498, Y=0, Width=422, Height=1200`，占工作区 **21.98%**。
- VS Code：目标范围已被自动调整为左侧 `Width=1498`，与 Companion overlap 为 **0 px**；Win32 Topmost=false。
- Microsoft Word Desktop（真实 `WINWORD.EXE`，测试文档）：Word window `X=0, Width=1498, Height=1200`，与 Companion overlap 为 **0 px**；Win32 Topmost=false。
- Word 验证只调整真实窗口范围，不改 Word 页面缩放、正文或保存状态。默认 Word Print Layout 中整页是否可见仍由 Word 自身 zoom/view 决定。

证据：`task1-r31-evidence\reserved-rail-live.json`、`native-companion-reserved-rail.png`、`native-word-reserved-window.png`。

## 交互与回归

- Companion UI browser：**16/16 PASS**，新增默认 `reserved` 模式断言与 `00-reserved-vscode-p5.png`。
- 保留既有 15 项应用切换、pin、privacy、Compact/Expanded/Standalone 测试。
- Native host 重新构建成功；当前隔离预览以 `Reserve 22%` 默认模式运行，并已实际绑定 Word 测试窗口。
- 未自动执行物理鼠标点击；实际前台激活限制仍在，但真实窗口矩形、Win32 Topmost 位、目标切换、Z-order 恢复 helper 与错误 Topmost 清理均由 native selftest/实际窗口证据分别覆盖。

## 限制

- 这是窗口平铺，不是 Windows AppBar；Windows 不会永久把该区域登记给系统，全屏游戏、其他独占应用或用户手动最大化目标时，目标可能暂时覆盖 Rail。
- 只支持真实安装并识别的 VS Code、Word、Premiere；任意其他应用不会自动平铺。
- Word Add-in 真实激活与 Premiere UXP Developer Tool 阻断状态不变；窗口适配不依赖两者，但 Docs/Video typed context 仍需各自真实宿主。
