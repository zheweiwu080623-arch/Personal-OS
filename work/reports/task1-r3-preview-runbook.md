# Task 1 R3 — Preview Runbook

日期：2026-12-20

## 1. Start

在 R3 worktree：

```powershell
cd '<PERSONAL_OS_ROOT>\work\task-branches\desktop-companion-vscode'
& '.\work\ops\task1-r3-preview-start.ps1'
```

脚本：

1. 启动 isolated Cairn `127.0.0.1:37971`；
2. 关闭 isolated mobile LAN listener；
3. 选择空 music/wallpaper roots；
4. 启动 authenticated Companion bridge `127.0.0.1:37974`；
5. 写 runtime session file；
6. 编译/复用 `work/tmp/companion-host/PersonalOSCompanion.exe`；
7. 打开 native Companion window。

不启动、停止、读取或写入 35971/36971/3210。

无窗口模式：

```powershell
& '.\work\ops\task1-r3-preview-start.ps1' -NoWindow
```

## 2. Connect VS Code Extension

Extension source：

`apps\cairn\extensions\personal-os-companion`

实际 Extension Development Host：

```powershell
$ext = '<PERSONAL_OS_ROOT>\work\task-branches\desktop-companion-vscode\apps\cairn\extensions\personal-os-companion'
$code = '<USER_HOME>\AppData\Local\Programs\Microsoft VS Code\Code.exe'
$env:PERSONAL_OS_COMPANION_SESSION_FILE = '<PERSONAL_OS_ROOT>\work\task-branches\desktop-companion-vscode\work\tmp\task1-r3-preview\companion-session.json'
& $code --extensionDevelopmentPath=$ext --new-window '<your-workspace>'
```

然后在 Command Palette：

- `Personal OS: Connect Companion`
- `Personal OS: Refresh Context`
- `Personal OS: Share Selection with Personal OS`
- `Personal OS: Disconnect Companion`

或打开 installed VSIX/extension 后在 Settings 配置 `personalOS.sessionFile`。

## 3. User actions

- Companion mode buttons：Floating / Docked / Focus / Hide。
- Project/Task selectors：用户明确选择，不从文件/分支猜测。
- Refresh VS Code Context：请求 extension refresh control sequence。
- Copy Context Summary：只复制 typed refs 与环境摘要。
- Submit TaskIntent：走既有 API，结果 queued。
- Open Project/Task/Activity：打开同端口 R2 Cairn Shell 对应 typed route。

## 4. Stop

```powershell
& '.\work\ops\task1-r3-preview-stop.ps1'
```

只停止 runtime file 记录的 R3 host/bridge/Cairn；不停止 R1/R2/3210。
R3 data 留在 `work/tmp/task1-r3-preview` 供审计。

## 5. Troubleshooting

- Bridge unavailable：确认 `companion-session.json` 是本次 bridge 新生成，旧 token 在重启后失效。
- VS Code repo null片刻：`vscode.git` 初始扫描异步；R3 监听 repository open 后自动重发。
- Native window not visible：tray double-click 或选择 Show Companion。
- WebView2 missing：安装 Evergreen WebView2 Runtime；受限构建可用
  `PERSONAL_OS_COMPANION_DEBUG_ARGS=1`，正常桌面环境勿启用。
