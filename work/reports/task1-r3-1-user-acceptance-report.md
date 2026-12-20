# R3.1 User Acceptance Report

## 用户现在能实际看到什么

隔离预览由当前运行的 Native Companion 与 browser evidence 使用。主窗口 R3.1b 起默认 `Reserve 22%`：P5R/P3R 双主题、应用 target、Project/Task selector、固定 pin、应用 context、R2 Task Workspace、Collaboration、Approval/Evidence/Artifacts/Receipts 和真实 Warning/freshness。

当前隔离 preview 运行真实 Microsoft Word Desktop 测试文档，Native host 已实际绑定 `WINWORD.EXE`；Companion 在右侧占 21.98%，Word 在左侧，overlap=0 px，真实 Win32 Topmost=false。VS Code 窗口布局也已用同样模式实测为左侧 1498 px + 右侧 422 px、overlap=0。

## 已经真实接通

- VS Code real host → authenticated bridge → v1 normalization → Companion Code profile；12/12。
- Native window build、single-instance、Reserve 22%/Overlay/Compact/Expanded/Standalone/Hide、跟随 move/resize、真实 Topmost 清除、实际 Z-order 恢复、窗口范围恢复；23/23 states。
- 同一前端在三个 typed profiles 间切换，pin 不丢、context 不串用、Standalone 清 live；16/16。
- R2 existing workflows 无回归：39/39、33/33、47/47、unit 3/3、Research 14/14。
- Bridge v2 per-client auth/capability、selection/timeline 显式确认、stale、replay、rate 与 trace privacy；16 个 Node tests 全 PASS。

## 页面中真实可操作的 preview 数据

Research Project `rproj_1bd0d2c162bd` 由隔离 preview 的 University OS Research Owner 创建。Task `task_r31_companion_fixture` 是明确标记的 isolated fixture，保留真实 project_ref，但因没有编造 Research Stage 关系仍在 hierarchy 中显示 unassigned/needs context；用户可以手动选择它验证 typed TaskRef。此事实体现未猜归属，不是产品缺陷。

## 仍为 package/prototype 或 blocked

- Word Add-in package 已完整构建并测试，但真实 Word Add-in 未激活：`BLOCKED_REAL_HOST_TEST`。
- Premiere UXP package 已完整构建并 mock 测试，但本机没有 UXP Developer Tool：`BLOCKED_BY_MISSING_UXP_DEVELOPER_TOOL`。
- 因此真实 Word 选区、Word modified state、Premiere active sequence/clip、跨三 app 的物理点击 E2E 尚未验收。
- 双屏/混合 DPI、真实显示器变化与人工焦点往返未运行。
- Agent Core 不是 demo：它根本没有接通，界面明确 `NOT_CONNECTED`。

## 实际截图

`task1-r31-evidence\screenshots\` 含 8 张真实服务页面截图，新增默认 Reserved VS Code P5；另有 `native-companion-reserved-rail.png`、`native-word-reserved-window.png` 与 `native-vscode-overlay.png` 实际窗口图。它们不是 Photoshop 草图或静态设计稿。

## 建议的人工检查顺序

1. 确认当前 Companion 在右侧、Word 测试窗口在左侧且不重叠；切换 Reserve 22%/Overlay/Compact/Expanded/Standalone。
2. 打开或点击 VS Code，窗口应自动移到左侧、Companion 保持在右侧；再改 active file/selection，观察 Code profile 更新且不出现 selection 正文。
3. 查看 Word/ Premiere package README；只有完成对应可信宿主安装后，才进行真实 Docs/Video profile 与 explicit Share。
4. 停止预览后不修改 3210，也不把 R3.1 未提交内容合并。
