# R3.1 Isolated Preview Runbook

## 固定隔离范围

- Worktree：`<PERSONAL_OS_ROOT>\work\task-branches\cross-app-peer-overlay`
- Branch：`task1/cross-app-peer-overlay`
- Cairn / UI：`http://127.0.0.1:38971/`
- Companion Bridge / UI：`http://127.0.0.1:38974/`
- Word Bridge Host 页面：`http://127.0.0.1:38974/word-companion/taskpane.html`
- Data root：`work\tmp\task1-r31-preview`
- Session（含一次性 token，勿截图/复制到日志）：`work\tmp\task1-r31-preview\companion-session.json`
- 禁止使用/停止/重配：3210、R1 35971、R2 36971、R3 37971/37974。

## 启动 / 停止

```powershell
cd "<PERSONAL_OS_ROOT>\work\task-branches\cross-app-peer-overlay"
powershell -ExecutionPolicy Bypass -File .\work\ops\task1-r31-preview-start.ps1
# 停止仅属于这套 runtime 的 host/bridge/Cairn 与隔离 live VS Code：
powershell -ExecutionPolicy Bypass -File .\work\ops\task1-r31-preview-stop.ps1
```

`-NoWindow` 只启动 Cairn + bridge，不打开 Companion；最终交付预览使用默认可见模式并记录 PID。Stop script 只有在 listener 或 executable path 与 runtime 匹配时才停进程，不按端口盲杀其他 worktree。

R3.1b 起 Native Host 默认是 `Reserve 22%`，不是覆盖式 Overlay。当前隔离预览绑定真实 Word 测试窗口：Word 在左侧，Companion 在右侧 422/1920 px（21.98%），overlap=0。点击 VS Code/Word 时目标窗口让出右侧，Companion 不再依靠永久 Topmost 才能可见。`Stop script` 的 host PID 更新在 runtime file 中；隔离测试 Word/VS Code 文档只用于布局验收，不应保存为生产文档。

## 可选隔离 fixture

```powershell
node .\work\ops\task1_r31_seed_preview.mjs
node .\work\ops\task1_r31_capture_overlay_ui.mjs
```

Seeder 只接受 schema `personal-os.task1.r31-preview-runtime.v1`、port 38971 且 data root 位于当前 worktree。它调用真实 Research Owner POST 创建/复用 preview Project，并只写当前 preview 的显式 fixture Task。

## 适配器人工验收

- VS Code：Reopen Folder 为 `work\tmp\task1-r31-vscode-workspace`，Extension Development Path 指向 retained `extensions\personal-os-companion`；session 环境指向 preview session file。真实验收路径已由 12/12 覆盖。
- Word：按 `extensions\personal-os-word-companion\README.md` 配置 developer trusted catalog；只输入 preview session URL/token 到此机当前 taskpane，不保存到磁盘。没有可信 HTTPS/catalog 时不要绕过 Office 安全策略。
- Premiere：安装/打开 UXP Developer Tool，Developer Mode → Add Plugin → Load `extensions\personal-os-premiere-companion\manifest.json`。只输入 preview loopback session；不安装到 production profile。

## 端到端观察

Bridge trace：`work\tmp\task1-r31-preview\bridge-trace.jsonl`。它不记录 token、正文或媒体内容。Native log：runtime `native_state_dir\companion-host.log`。Word CSP 只允许自身 static asset 与 Microsoft Office.js 官方来源；Companion 页面 CSP `connect-src 'self'`。
