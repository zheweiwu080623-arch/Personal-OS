# Task 1 R3 — Companion UI Report

日期：2026-12-20  
状态：IMPLEMENTED + LIVE SCREENSHOT VERIFIED

## 1. UI source

`apps/cairn/public/companion/`

- `companion.html`；
- `companion.css`；
- `companion.js`；
- `application-context-adapter.js`。

UI 由 bridge 同源静态服务，供原生 WebView2 Companion 加载；浏览器仅用于自动化验证。

## 2. Main areas

### Current Work

- Project selector；
- Task selector；
- typed Ref in subtitle；
- Task four axes；
- Project Goal/Objective；
- Current Situation · Observed；
- Next · Owner-reported or Unknown；
- R2 Task Workspace readback。

### External App Context

- VS Code connected/stale/disconnected pill；
- Workspace roots；
- Repository；
- Branch/commit；
- Active file URI/language/dirty；
- Selection range/length/hash；
- diagnostics counts；
- observed_at/freshness/permissions/provenance。

### Collaboration

- linked workflow/Relay runs；
- execution/queued/acceptance receipts；
- Evidence/Artifact refs；
- Native Agent Core 明确 `NOT_CONNECTED`；
- no linked run 明确显示 `NOT_CONNECTED — no exact TaskRef-linked run`。

### Quick Actions

- Open Full Project；
- Open Task Workspace；
- View Activity；
- Refresh VS Code Context；
- Copy Context Summary；
- Pin Current Context；
- Hide Companion；
- Submit TaskIntent；
- Floating / Docked / Focus mode controls。

## 3. Project / Task linking

Catalog 从 R2 `/api/workspace/hierarchies` 生成。用户必须手动选择 Project 与 Task；没有从
file/branch/repository 名推断 ProjectRef/TaskRef。Pin 只保存用户 UI 选择（local UI preference），
不写入 Owner 业务状态。无选择时显示 `Unlinked`。

## 4. Selection display

`#shared-selection` 仅在用户明确 share 后显示 selection text，同时显示 file、range、length、
share timestamp、SHA-256。普通 context 只显示 range/hash metadata。

## 5. Live screenshot evidence

R3 Preview +真实 VS Code Extension Development Host：

1. `01-companion-vscode-context.png`：
   VS Code connected，repository `vscode-integration-workspace`，branch
   `companion-test-branch`，active file `companion-context-sample.js`，fresh live。
2. `02-companion-project-task-vscode.png`：
   同一 live VS Code context，加用户选择后的 R2 Project/Task
   `Review Companion Context`，显示 axes、Current Situation 与 collaboration panels。

截图由实际运行页面 CDP capture 生成，不是静态草图。

## 6. Editing boundary

UI 没有 code/document/video timeline editor，没有 Apply/Commit/Agent Run 伪按钮。提交 TaskIntent
只通过真实 API，返回 queued，且明确不是 formal Task。
