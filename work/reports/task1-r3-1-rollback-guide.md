# R3.1 Rollback Guide

## 原则

不得 reset hard、clean、stash 或删除其他 worktree。R3 原件已在 `<PERSONAL_OS_ROOT>\work\recovery\task1-r3-desktop-companion-vscode-overlay-20261220` 做 hash-verified 恢复副本；它不是本阶段的待删除临时目录。

## 先撤销运行态

1. 运行 `work\ops\task1-r31-preview-stop.ps1`。它只停止 runtime 中、listener/path 已核对的 R3.1 host/bridge/Cairn，以及 command line 明确含 R3.1 `task1-r31-vscode-profile-live` 的隔离 VS Code。
2. 不调用、重启或修改 3210；不停止 R1/R2/R3 Preview。
3. Session token 文件只留在 ignored `work\tmp`；若不再验收，可连同 R3.1 临时目录一起由后续安全清理流程归档，不在本轮删除。

## 源码回退

本阶段全部产品变化都只在 `cross-app-peer-overlay` worktree 且未提交。可由 owner 审核后选择：

- 保留当前未提交工作树作审计；
- 或在确认无其他用户改动后，用审核过的 diff 逐文件回退到 base commit；
- 或丢弃该新 worktree 并重新从 base commit + R3 recovery overlay 建立。该操作只能由用户明确要求后执行。

不要触碰原 R3 worktree；不要用 R3 远端旧分支替代本地完整 overlay。R3 recovery manifest/patch SHA 已写入 baseline report。

## 文档与证据

`work\reports\task1-r3-1-*`、`task1-r31-evidence`、临时 companion-host 与 preview data 可原样保留。若只撤销功能，不删除证据；若以后归档，保留最终 consolidated Word 与 source hashes。

## 外部宿主清理

- Word：若用户曾手动注册 developer catalog，应按其安装方法移除测试 manifest；R3.1 自动化没有写 Office trust registry。
- Premiere：若用户手动 Load & Watch，应在 UXP Developer Tool 卸载/停止开发插件；R3.1 自动化没有安装它。
- VS Code：仅隔离 user-data/extensions 目录；Stop script 只匹配该隔离 profile command line，不关闭用户日常 VS Code。

## 恢复验收

回退后重新检查 `http://127.0.0.1:3210/` 未被触碰（只读），R1/R2/R3 既有 preview 地址仍按原 owner 管理方式可用，且 R3.1 的 38971/38974 无 listener。不得自动 commit、push、merge 或 deploy。
