# Task 1 R3 — User Acceptance Report

日期：2026-12-20  
状态：READY FOR USER INSPECTION

## 1. Independent previews

- R1 Preview：`http://127.0.0.1:35971/`，PID 42668，保持运行。
- R2 Preview：`http://127.0.0.1:36971/`，PID 15472，保持运行。
- R3 Cairn Preview：`http://127.0.0.1:37971/`
- R3 Companion Bridge：`http://127.0.0.1:37974/companion.html`
- R3 native Companion：`work/tmp/companion-host/PersonalOSCompanion.exe`
- R3 data root：`work/tmp/task1-r3-preview`
- R3 session file：`work/tmp/task1-r3-preview/companion-session.json`

三个 Preview 使用不同端口、不同 data root；R3 仅 loopback。

## 2. User can actually see/use

### Native Companion

- separate Desktop Companion window；
- Floating / Docked / Focus / Hide / Show；
- resizable，floating bounds persistence；
- tray restore/modes/exit；
- independent lifecycle；
- no duplicate instance。

### VS Code context

- Connect/Disconnect/Refresh/Share Selection commands；
- Workspace roots、repository、branch、commit；
- active file URI/language/dirty；
- selection range/length/hash；
- diagnostic counts；
- explicit selection text sharing with confirmation；
- stale/disconnected state。

### R2 linkage

- Catalog loaded from R2 APIs；
- user manually picks Project and Task；
- same typed ProjectRef/TaskRef；
- Open Full Project / Open Task Workspace；
- current task axes、goal、situation、next、runs、Evidence、Artifacts、receipts；
- Native Agent Core remains NOT_CONNECTED；
- TaskIntent explicit提交 remains queued。

## 3. Actual proof

- Native host compiled and selftested Floating/Docked/Focus/Hide/Show/shutdown；
- actual VS Code Extension Development Host：12/12；
- Companion UI screenshots with真实 VS Code branch/file + R2 Project/Task；
- bridge trace contains no token or selection text；
- R2 Unified39/39、Workbench33/33、v1.3 47/47、R2 unit3/3、Research14/14。

## 4. User inspection steps

1. 使用 R3 Preview session file 启动 VS Code Extension Development Host；或运行
   `Personal OS: Connect Companion`。
2. Companion 窗口显示 Current Work / External App Context。
3. 在 VS Code 打开/切换文件并选择一段文本。
4. 执行 `Personal OS: Share Selection with Personal OS`，确认 modal。
5. Companion 显示 shared selection source/hash/text。
6. 手动选择 Project、Task。
7. 点击 Open Task Workspace，R2 Shell 打开同一 TaskRef。
8. 切换 Floating/Docked/Focus，Hide/Show。
9. Disconnect 后确认 Companion 进入 stale/disconnected，而不是保留旧数据当实时。

## 5. Still unavailable / not connected

- Native Agent Core HTTP/UI adapter、real Provider；
- Word/Office、Premiere Adapter；
- R3 proposeEdit/applyApprovedEdit；
- system AppBar dock reservation、global hotkey；
- full editor/document/video timeline inside Personal OS。

这些都在界面/报告中如实标记，不影响读取、显式分享、typed link 与 Task workspace observation 闭环。
