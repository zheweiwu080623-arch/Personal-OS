# VS Code 兼容性报告

## 保留与升级边界

原 `personal-os-companion` 扩展没有重写 Context Adapter，也没有改它的写入边界。它继续发布 R3 `personal-os.companion-context.v1`，因此原有真实 VS Code 测试和已有用户工作流不需要迁移。桥接仍接受 v1；Companion 的 `VSCodeContextAdapter` 把 v1 规范化为 v2 observation view，typed schema 为 `personal-os.code-context.v1`，并显式移除 selection content。

## 真实宿主结果

最终运行使用独立 VS Code user-data/extensions 目录和仅含测试文件的 Git workspace，branch `companion-test-branch`。真实 Extension Development Host：**12/12 PASS，0 failed**。

覆盖 activation、Connect、workspace/active file、selection range/hash、Git repository/branch/commit、active editor change debounce、dirty state、显式 selection share、Refresh、Disconnect、Reconnect；另由 10 秒 heartbeat 保持桥接 live。

证据：`task1-r31-evidence\vscode-extension-host-results.json`。第一次启动曾因父进程遗留不完整 `GIT_CONFIG_*` 环境变量使 `vscode.git` 无 repository；清理仅用于隔离测试的启动环境后，同一产品代码 12/12 通过。失败原件保存在 `vscode-extension-host-results-attempt1-failed.json`，没有把它算作产品通过。

## Overlay 集成

最终隔离预览仍运行该 VS Code host，扩展以 explicit AutoConnect 发布真实上下文；R3.1 native host 绑定其 `Code.exe` 窗口。实际 Companion bounds 位于 VS Code 窗口范围，Topmost=false，WebView2 截图成功。

## 限制

多个 VS Code 窗口的“由用户显式选择非前台实例”没有独立 chooser；实现优先前台窗口，前台为 Companion 时保留原目标。自动测试未覆盖所有真实鼠标输入顺序。
