# Task 1 R3 — Rollback Guide

日期：2026-12-20

## 1. Preserved baselines

- R2 recoverable overlay：
  `work/recovery/task1-r2-project-task-completion-overlay-20261220`
- R3 worktree：
  `work/task-branches/desktop-companion-vscode`
- branch：`task1/desktop-companion-vscode`
- base：`2415781`

R1/R2/原始 Cairn/R0/Task2 未修改，3210 未触碰。

## 2. Stop R3 only

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\desktop-companion-vscode\work\ops\task1-r3-preview-stop.ps1'
```

该脚本只根据 R3 runtime file 停止 host/bridge/Cairn；拒绝 production/R1/R2 ports。

## 3. Disable VS Code extension

- 在 Extension Development Host 关闭窗口；
- 或执行 `Personal OS: Disconnect Companion`；
- bridge state connected=false，context 不再作为 current；
- extension 没有写 production config/credential。

## 4. Remove R3-only code

R3 新增目录：

- `apps/cairn/companion/`
- `apps/cairn/public/companion/`
- `apps/cairn/extensions/personal-os-companion/`

R3 native source：

- `apps/cairn/shell/CompanionShell.cs`
- `apps/cairn/shell/build-companion.cmd`

R3 scripts/reports/tests：

- `work/ops/task1-r3-*`
- `work/reports/task1-r3-*`
- `apps/cairn/tests/companion-bridge.test.mjs`

移除这些 R3-only additions 后，产品回到精确的 R2 overlay 基线；不要 reset/clean 任何 worktree。

## 5. Data rollback

R3 data只位于 R3 worktree `work/tmp/task1-r3-preview`；停止后保留供审计，不影响 R1/R2/生产。
Native window state也只位于该 data root 的 `companion-state`。

## 6. Verification after rollback

- R1 health PID 42668、R2 health PID 15472；
- R1/R2 worktree status 与各自报告一致；
- R3 ports 37971/37974 不监听；
- Task2、3210、tray.ps1 未被触碰；
- R2 regression 仍可从 R2 worktree 运行。
