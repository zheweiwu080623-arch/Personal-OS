# Task 1 R3 — R2 Baseline Preservation Report

日期：2026-12-20  
状态：PASS

## 1. R2 source checked before creating R3

- Worktree：`<PERSONAL_OS_ROOT>\work\task-branches\project-task-completion`
- Branch：`task1/project-task-completion`
- HEAD：`24157818c4c60b91085c5bbbb5d528bad8480def`
- R2 status：38 normal porcelain entries / 99 expanded entries；uncommitted。
- R1 Preview：PID 42668，`35971`，保持健康。
- R2 Preview：PID 15472，`36971`，保持健康。

没有把远端 `2415781` 当作完整 R2；没有 reset、clean、stash 或 checkout R2。

## 2. Recoverable R2 overlay

独立 overlay：

`<PERSONAL_OS_ROOT>\work\recovery\task1-r2-project-task-completion-overlay-20261220`

包含：

- `tracked-working-tree.patch`：HEAD 到 R2 dirty worktree 的完整二进制安全 diff，
  包含 staged + unstaged；
- `untracked/`：82 个非 ignored R2 untracked 文件；
- `overlay-manifest.json`：路径、Git 状态、字节数、SHA-256；
- README。

Patch bytes：135,894；patch SHA-256：
`814208a7952bd465cc3c6628c0ce6de99f61cf0b64a3ab1cb7dfc59abf8aff8c`。

排除 R2 `work/tmp` Preview 数据、DB/WAL/SHM/日志、node_modules、credentials 与私人 localdirs。

## 3. R3 worktree creation and exact replay

- Worktree：`<PERSONAL_OS_ROOT>\work\task-branches\desktop-companion-vscode`
- Branch：`task1/desktop-companion-vscode`
- HEAD：`24157818c4c60b91085c5bbbb5d528bad8480def`
- 起点干净；R2 overlay patch 与 untracked 文件被选择性重放到新 worktree。

逐文件比对 R2 → R3：

- tracked R2 changed files：17；
- untracked R2 files：82；
- compared：99；
- SHA-256 mismatches：0。

因此 R3 的产品代码起点与 dirty R2 当前实现一致，而非远端 base substitute。

## 4. Non-modification proof

R3 开发过程只写 `desktop-companion-vscode`。R1、R2、原始 Cairn、R0 archive、
desktop source、staging、Research Demo、Task2 Agent Core 均未修改；R1/R2 Preview 未停止。
