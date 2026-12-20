# Task 1 R1 — Rollback Guide

日期：2026-12-20

## 1. Safety invariants

- target worktree 是唯一被修改的产品目录；
- 原始 Cairn、R0 archive、desktop source、staging、Research Demo、Task2 均保持原状；
- 没有 commit、push、merge、deploy；
- Preview 仅使用隔离 data root 与 loopback port。

## 2. Stop Preview

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\unified-desktop-shell\work\ops\task1-r1-preview-stop.ps1'
```

脚本只停止 runtime file 记录的 R1 Preview PID，并拒绝 3210/3211。

## 3. Roll back in layers

### A. UI routing

若新 Shell 阻断使用：

- 将 `apps/cairn/public/index.html` 的 default target 恢复为 base 行为；
- 将 `v13/model.js` default route 恢复 `/projects`；
- 保留 classic 与 Workbench recovery routes。

### B. Wallpaper / Music global services

- 移除 `wallpaperEngine.start` / `localMusic.start` bootstrap；
- 恢复 base `v13/shell.js` 的页面级 `v13-bg` 与 `hydrateWallpaper`；
- 删除/停用 `wallpaper-engine.js`、`music-service.js` 的 bootstrap import；
- 这不会修改用户 data root 以外任何状态。

### C. New pages

- 移除 `today.js`、`calendar.js`、`onboarding.js`、`settings.js` 与其 route branches；
- 恢复 base v13 Projects default 或显式 Workbench recovery。

### D. v1.3 verified baseline

- `app.js`、`pages.js`、`shell.js`、`live.js`、`learning-canvas.js`、`v13.css`、
  `redesign.html` 的来源与 hash 见 restoration manifest；
- 可逐个按 source SHA-256 对照 desktop verified copy；
- 不要对 desktop source 做写入，复制到新隔离目录进行比较。

### E. Mixed hunk

- `server.mjs`：只撤销 `upsertConnectorEvent` 四行分支；
- `lib/routes/learning.mjs`：只撤销 `basename` 与 `/materials/:id/file` hunk；
- 不撤销其他既有能力。

## 4. Data rollback

Preview data 位于 target `work\tmp\task1-r1-preview`，与 production DB 完全分离。
停止 Preview 后保留该目录供审计；不会影响 3210 或 production Owner。

## 5. Verification after rollback

- R0 aggregate 再验；
- original worktree status 与 R0 基线一致；
- base `git diff` 只包含预期文件；
- Workbench/classic recovery routes 可打开；
- 不启动任何 production service。
