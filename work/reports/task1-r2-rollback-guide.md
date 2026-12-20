# Task 1 R2 — Rollback Guide

日期：2026-12-20

## 1. Preservation

- R1 worktree 未被修改；
- R1 Preview PID 42668 未被停止；
- R1 overlay 保存在：
  `<PERSONAL_OS_ROOT>\work\recovery\task1-r1-unified-desktop-shell-overlay-20261220`
- R2 起点与 R1 overlay 的 62 个文件 hash 一致。

## 2. Stop R2 Preview only

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\project-task-completion\work\ops\task1-r2-preview-stop.ps1'
```

不会停止 35971 的 R1 Preview。

## 3. Remove R2-only changes

R2-only product changes:

- `apps/cairn/public/v13/r2-workspace.js`；
- `v13/app.js` 中 R2 cache/hydrate、Project/Task enrichment 和 receipt handler；
- `v13.css` R2 section；
- `lib/workspace/command-service.mjs::listTaskCommands`；
- `workspace-platform.mjs` GET `/tasks/:id/commands`；
- R2 tests/scripts/reports。

Rolling these back returns R2 worktree to exact R1 overlay baseline without touching R1.

## 4. Roll back R2 worktree entirely

保留该 worktree 原样后，可另建新的隔离 worktree 并重放 R1 overlay；不得 reset/clean R2 或 R1。

## 5. Data

R2 Preview data 只存在 R2 worktree `work\tmp\task1-r2-preview`，与 R1 和生产数据隔离。
停止进程后可保留该目录作审计，不需要删除。

## 6. Verification

- R1 `/api/health` 仍为 PID 42668；
- R2 Preview 只监听 36971；
- 3210 未触碰；
- Task2、desktop source、staging、research demo 均未修改。
