# R3.1 R3 基线保护报告

## 结论

R3.1 以 R3 当前完整工作树为基线，而不是以远端旧分支为基线。全部实现仅写入新 worktree `cross-app-peer-overlay`，分支 `task1/cross-app-peer-overlay`，HEAD `24157818c4c60b91085c5bbbb5d528bad8480def`。本阶段没有 commit、push、merge、deploy，也未进入 3210、tray.ps1、Task2、原 Cairn 或其他 worktree。

## 基线冻结

- R3 原状态：normal porcelain 49 项，展开后 151 个产品文件；这不是可直接推送到远端的干净提交。
- 只读归档：`<PERSONAL_OS_ROOT>\work\recovery\task1-r3-desktop-companion-vscode-overlay-20261220`。
- 归档包含 17 个 tracked 产品修改和 134 个 untracked 文件；逐文件比较 151 个，SHA-256 mismatch 为 0。
- tracked diff patch SHA-256：`814208a7952bd465cc3c6628c0ce6de99f61cf0b64a3ab1cb7dfc59abf8aff8c`。
- 新 R3.1 worktree 从同一 base commit 建立后重放 R3 overlay，再在其上追加本阶段改动。
- R3 原件、R1、R2 原始 resident copy、R0 与 Task2 均未被本阶段写入；R1/R2/R3 Preview 未被停止或重配。

## 证据分级

- 【实测】handoff 的归档计数、逐文件摘要和重放 SHA-256 已记录为 R3.1 前置审计结果。
- 【实测】本阶段最终只存在 R3.1 worktree 的新增/未提交内容；Git 状态在最终交付中记录。
- 【读码】现有 WebView2 SDK 只从 R3 worktree 只读引用并编译到 R3.1 自己的 `work\tmp\companion-host`，没有改写 R3。

## 保留策略

R3 的 VS Code legacy v1 context、bridge authentication、TaskIntent 代理、selection explicit-share、native single-instance 与旧 Floating/Docked/Focus 模式均保留。新的 v2 与 Overlay 能力以增量和兼容层实现，不覆盖旧协议记录。
