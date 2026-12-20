# Multi-application Lifecycle 报告

## 已实测的共享生命周期

Chrome browser acceptance 在同一个 Companion page 中依次执行：

1. VS Code live profile → 手动选择真实 Research ProjectRef 与显式 fixture TaskRef。
2. 点击 Word target → active application 与 context 切换为 document profile，pin 不丢，旧 VS Code 内容不再作为 live 显示。
3. Premiere target → video profile、project/sequence/clips 显示；Word 文档内容不串入。
4. Compact 仍显示同一 Task 与 Needs You。
5. 切回 VS Code → 恢复 code profile，Premiere 内容不串入。
6. Standalone → 清空 active app live context，仍保留手动 pin。

结果为 15/15 PASS。证据：`task1-r31-evidence\overlay-ui-browser-results.json`。

## 真实宿主可证明部分

- VS Code real Extension Development Host 完整运行 12/12，并在最终隔离预览 live 发布。
- Native host 实际绑定该 `Code.exe`；目标最小化/关闭逻辑由 native selftest 驱动 dummy top-level target，Overlay/Compact/Expanded/Standalone/Hide 和 legacy 模式均通过。
- Word 与 Premiere 的真实 adapter 激活分别被 Office trust/HTTPS 与缺失 UXP Developer Tool 阻断；没有把 browser contract fixture 说成真实 Word/Premiere 生命周期。

## 未执行

VS Code→Word→Premiere→VS Code 的 15 步物理鼠标 E2E、多个真实 Word/Premiere 项目窗口、目标 app 真正最小化/重新打开、跨屏拖动、人工输入焦点往返均为 `NOT_RUN`，前置是完成两宿主真实激活与多屏人工验收。已经验证的状态机不会创建第二个 Companion；应用切换不修改 Owner。
