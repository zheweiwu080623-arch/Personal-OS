# 统一 Companion UI 报告

## 一个前端，多种 typed profile

仍只有 `public\companion\companion.html/css/js` 一套主界面。Header 显示当前应用、连接状态、目标与 fresh；左侧是手动 Project/Task pin 和应用 context，中央是 R2 Owner-backed Task Workspace 与 Collaboration，右侧是 navigation、capability 和 native lifecycle。

应用切换只改变 `typed_context_schema` 对应区域：

- VS Code：workspace/repository、branch/commit、active file、language/dirty、diagnostics、selection range/hash、explicit shared selection；
- Microsoft Word：document name、URI/identity、file/cloud source、mode/modified、selection length/hash/paragraph count、section/heading、outline support、freshness、read support、explicit shared text；
- Premiere Pro：project name/path/dirty、sequence name/identity/settings、playhead/in/out、video/audio tracks、selected clip id/name/timing、API probe、media policy、explicit timeline context。

没有字段时统一显示 `UNKNOWN_UNSUPPORTED`，没有值时不补零。Project/Task 只来自真实 R2 catalog；未手动选择即 Unlinked，不从文件名、branch、文档标题或 sequence name 猜归属。Pin 只写 UI localStorage；应用切换不清除它。

## 模式与视觉

Reserve 22% / Overlay / Compact / Expanded / Standalone / Hide 全部连接真实 Host message；R3.1b 起默认 Reserve 22%。P5R 黑红 Halftone/切角与 P3R 蓝白 Klein tokens 均为同一组件的真实主题切换，不是并行两套页面。Overlay opacity slider 向 native host 发送 55%–100% 请求。

## 共享协作

三种 profile 共用 R2 typed TaskRef、Goal、Current Situation、Next、四状态轴、exact TaskRef-linked Runs、显式 Approval/Proposal event、Receipts/commands、Evidence/Artifacts。`Agent Core` 永远如实显示 `NOT_CONNECTED`，不制造 Run。未提供确定的 approval 时显示“没有返回显式事件”，不从 Task status 推断。

## 浏览器实测

隔离 bridge + real Chrome CDP：**16/16 PASS**，没有使用设计草图。新增默认 Reserve 22% 模式断言；其余验证 v1 VS Code 被归一化、真实 Research Project 与显式 unassigned fixture Task 可手动选择、VS Code→Word→Premiere→VS Code 时 pin 持续、Word context 不进入 Premiere、Premiere context 不进入 VS Code、Standalone 清除 live context、Compact/Expanded 真实行为。

证据：`task1-r31-evidence\overlay-ui-browser-results.json` 与 `screenshots\` 8 张真实服务页面截图；`native-vscode-overlay.png`、`native-companion-reserved-rail.png` 和 `native-word-reserved-window.png` 是实际窗口图，不是草图。

## 明确未做

没有 Code Editor、Word Editor、Video Timeline、媒体项目副本、Apply/Commit/Save/Run 外部写按钮；Open Project/Task/Activity 跳转到现有 R2 路由。真实 Word 与 Premiere typed 数据的页面由 bridge contract fixture 验证布局与切换；两宿主真实激活仍分别 blocked，不能把 UI browser PASS 当成两软件真实集成 PASS。
