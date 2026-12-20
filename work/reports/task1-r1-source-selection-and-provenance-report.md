# Task 1 R1 — Source Selection and Provenance Report

日期：2026-12-20  
状态：PASS；实现停留在 `task1/unified-desktop-shell`，未 commit/push。

## 1. Approved baseline

用户最新 Full Execution 文件明确授权开始 R1，并修订 D0-03：

- Today 是全局默认；
- Today / Calendar / Projects / Activity 是四个一级入口；
- Settings 是角落入口；
- **Calendar 与 Wallpaper Engine 完全独立，禁止任何 Calendar-driven wallpaper 设计或实现**。

本轮按此最新基线实施。

## 2. R0 verification

恢复前重新读取 `task1-r0-provenance-manifest.json`，验证：

- status：`FROZEN_AND_HASH_VERIFIED`；
- 710 files / 94,980,407 bytes；
- source 与 archive 两端逐文件 SHA-256：710/710；
- aggregate：`47a373eea50b2dc35dd5f1dacf5f455186dc4b11a335d15049ff27011dbb8d93`；
- mismatch：0。

R0 archive 未修改；私有 DB、credentials、localdirs、logs、scratch、node_modules、tray 与 startup scripts 未复制。

## 3. Target worktree

- path：`<PERSONAL_OS_ROOT>\work\task-branches\unified-desktop-shell`
- branch：`task1/unified-desktop-shell`
- base：`24157818c4c60b91085c5bbbb5d528bad8480def`
- initial status：clean；
- final policy：所有产品改动仅在该 worktree，未 commit。

## 4. Desktop dirty delta review

Desktop Product Completion 仍是 dirty worktree。本轮没有整体复制它，也没有用 HEAD 替代工作副本。

已纳入并继续修改的 R1 候选：

- `v13/app.js`、`pages.js`、`shell.js`、`live.js`；
- `v13/learning-canvas.js` 的既有 PDF durable 边界；
- `v13.css`、`redesign.html`；
- `ui-redesign-v13` 单测与浏览器回归；
- `research-route.test.mjs` 的 UOS path 修正。

逐 hunk 重放：

- `server.mjs`：只取 connector event `upsertConnectorEvent` 分支；
- `lib/routes/learning.mjs`：只取 `GET /api/learning/materials/:id/file` 安全文件路由与
  `basename` import；
- Winter staged actions、intake closure、Research 扩展和非 R1 报告没有进入。

审查但未复制：

- `platform/project-catalog.js`、`refs.js`、`context.js`、`route-codec.js`、`router.js`；
- Workbench `primary-navigation.js`、`workbench-shell.js`。

原因：Unified v13 已消费现有 Owner hierarchy/ProjectRef 数据；base 的 Workbench contracts
保持完整并通过 26/26 浏览器回归。没有为了“文件同名”而引入第二套 router/navigation。

## 5. Classic source restoration

Base `2415781` 已包含 R0 冻结的 classic 真实文件，且字节 SHA-256 与 R0 相同，包括：

- `attention-band.js`、`briefing-panel.js`、`activity-panel.js`、`attention-contract.js`；
- display-layer 3/4 CSS；
- `modules/today-priority/*`、`daily-brief`；
- `modules/settings/*`、`modules/onboarding/*`；
- Calendar / Habits / Music / Wallpaper 的 classic app/lib/tests。

因此没有覆盖或重新搬运整个 classic `app.js`、`styles.css`、`index.html`。
Unified Shell 通过真实 APIs、导出模块与 adapter 消费这些能力，没有引入第二份 Owner 数据。

## 6. Restoration manifest

机器可读记录：

`work/reports/task1-r1-restoration-manifest.json`

包含：

- source/target path 与 SHA-256；
- source kind：R0 / desktop / base / new；
- classification：R1_REQUIRED / EXISTING_CAPABILITY / MIXED_REVIEW_REQUIRED / NON_R1；
- selected hunks、依赖、相关测试、rationale、risk、rollback reference；
- Calendar/Wallpaper independence policy。

同一 manifest 还列出 reviewed-not-copied 的桌面平台与非 R1 文件，确保没有把“未复制”误写成“未审查”。

## 7. 结论

进入 R1 的每个产品文件都有来源或明确为 R1_NEW；混合文件只重放审核过的 hunk。
R0、原始 Cairn、desktop source、staging、Research Demo 与 Task2 worktree 均保持未修改。
