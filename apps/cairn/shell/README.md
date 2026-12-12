# PlannerShell —— Codex Planner 的桌面外壳

> 建立于 2026-09-13。作用：把 Planner 从 "Edge 浏览器窗口" 换成**独立窗口 + 托盘常驻 + 单实例**的桌面应用形态。
> 依赖：**系统自带的 .NET Framework 4.8（含 `csc.exe`）+ 已安装的 WebView2 运行时**。不需要安装 Rust、.NET SDK 或 npm 包。

## 文件

| 文件 | 说明 |
| --- | --- |
| `PlannerShell.cs` | 外壳全部源码（约 300 行） |
| `build.cmd` | 编译脚本（调用系统 `csc.exe`，产物输出到 `dist\`） |
| `sdk\` | **本地构建前置条件，不随源码仓库分发。** 需要准备 WebView2 的 Core、WinForms 和 Loader DLL |
| `app.ico` | 窗口与托盘图标 |
| `dist\PlannerShell.exe` | **本地编译产物，不随源码仓库分发。** 双击即用 |
| `dist\host.log` | 本地运行日志（排查问题看这个） |

## 首次构建前的 WebView2 SDK 准备

源码树有意不提交 `sdk\` 和 `dist\`。要构建桌面外壳，先准备 WebView2 SDK 中的以下文件：

- `Microsoft.Web.WebView2.Core.dll`
- `Microsoft.Web.WebView2.WinForms.dll`
- `WebView2Loader.dll`

默认位置是 `shell\sdk\`。在迁移仓库的自动验证中，也可以用
`PERSONAL_OS_WEBVIEW2_SDK_ROOT` 指向一个包含上述文件的等价目录。

缺少编译器或 SDK 时，构建检查必须报告 `NOT_RUN`；自动验证整体应显示
`PASS_WITH_DECLARED_NOT_RUN`，不能把未执行的 C# 构建写成普通 `PASS`。

## 怎么用

**启动**：双击本地生成的 `dist\PlannerShell.exe`（或给它建个快捷方式）。

**托盘菜单**（右键右下角图标）：

| 菜单项 | 作用 |
| --- | --- |
| 打开面板 | 打开窗口（若已关闭则重建 WebView，约 0.6 秒） |
| 立即检查 Canvas | 手动触发一次巡检 |
| 查看巡检状态 | 气泡显示 `/api/canvas-watch` 的返回 |
| 打开数据目录 | 打开 Planner 目录 |
| 查看运行日志 | 打开 `data/tray.log` |
| **退出 Planner（后台）** | 结束外壳；**只结束由外壳启动的 node**，别人启的它不动 |

双击托盘图标 = 打开面板。

**行为**：

- **关窗（✕）≠ 退出**：窗口关闭时销毁 WebView（WebView2 进程全部退出，实测 0 个 / 0 MB），程序留在托盘。
- **单实例**：重复双击 exe 不会开出第二个窗口（命名互斥体），实测有效。
- **启动后端**：先探测 `http://127.0.0.1:3210/api/state`；已在运行就复用，不会重复拉起 node。

## 重新编译

1. 按上面的说明准备 WebView2 SDK。
2. 双击 `shell\build.cmd`，或运行仓库的自动验证脚本。

命令行自动验证只生成到 `artifacts\verify\csharp\PlannerShell.exe`，并记录编译器、
SDK 引用哈希和输出哈希；它不会把构建产物写回源码目录。

构建产物声明为 `BUILD_NOT_DETERMINISTIC`：编译器/SDK/输入哈希和构建成功是可复现的，
PE 时间戳等元数据会导致两次构建的 EXE 字节哈希不同。

## 已知限制 / 注意

1. **窗口打开时的内存偏高**：实测 7 个 WebView2 进程合计约 1060–1080 MB。主要嫌疑是 `public/assets/wallpapers/seq03.mp4`（61 MB）在持续解码；另外受限环境为了绕过限制强制了软件渲染（`--disable-gpu`），也会放大内存。**真机不开调试参数时应该更低，但 "给页面资产瘦身" 仍是最值得做的一项优化。**
2. 调试参数：仅在受限环境需要。设置环境变量 `PLANNER_SHELL_DEBUG_ARGS=1` 才会加 `--no-sandbox --disable-gpu`；**默认不启用**。
3. 自检模式：`PLANNER_SHELL_SELFTEST=1` 时窗口打开 15 秒后自动退出并写日志，供自动化验证用。

## 回滚

外壳不动任何原有文件。要回到旧形态：

1. 托盘右键「退出 Planner（后台）」
2. 双击原来的 `start-tray.vbs`（或 `启动后台.cmd`）

原工作区的备份在 `data\backups\pre-shell-2026-09-13\`（含 `server.mjs.bak` / `tray.ps1.bak` / `start-tray.vbs.bak` / `launcher.mjs.bak`）。迁移仓库不包含这类本地备份。
