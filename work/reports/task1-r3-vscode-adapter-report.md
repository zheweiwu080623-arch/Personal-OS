# Task 1 R3 — VS Code Context Adapter Report

日期：2026-12-20  
状态：IMPLEMENTED + REAL EXTENSION DEVELOPMENT HOST PASS

## 1. Extension source

`apps/cairn/extensions/personal-os-companion/`

- `package.json`：4 个 commands、session file setting；
- `extension.js`：activation、connect/disconnect、debounce、listeners、status bar；
- `context-provider.js`：真实 VS Code/Git API → context contract；
- `bridge-client.js`：Bearer token、client id、request id、schema；
- `test/integration.js`：真实 Extension Development Host tests；
- `test/context-provider.test.js`：multi-root/no workspace/privacy unit tests。

## 2. Captured context

正常 context 包含：

- workspace roots（支持 multi-root）；
- Git repository root、branch、commit；
- active file URI、language、dirty；
- selection start/end/length/content hash；
- diagnostics error/warning/info/hint counts；
- observed timestamp/freshness/permissions/provenance。

normal context 的 `selection.content` 永远为空。active file 变化、selection 变化、dirty、
workspace folders、diagnostics、Git state 使用约 550ms debounce/batching；没有光标移动即写网络。

## 3. Git/restart behavior

Extension 通过 `vscode.git` API 读取 repository state。真实集成发现 Git 扫描可能在 extension
connection 后异步完成，因此 R3 修复为监听 `onDidOpenRepository` / repository state change，
再 debounce publish。VS Code restart / extension host restart 时新 context_id 发布；旧 bridge
context 超时后 stale，不能继续当 current。

## 4. Explicit Selection sharing

`Personal OS: Share Selection with Personal OS`：

1. 要求 active selection 非空；
2. 正常 command 先显示 modal confirmation，说明字符数；
3. 用户选择 Share 后发送 `personal-os.companion-selection-share.v1`；
4. 包含 context_id、file URI、range、text、permission_scope、confirmed；
5. Bridge 记录 share_id、SHA-256、时间与 provenance。

没有 terminal、环境变量、credentials、完整文件自动上传。

## 5. Real Extension Development Host evidence

实际启动安装的 VS Code：

- `--extensionDevelopmentPath=<Personal OS Companion>`；
- isolated `--user-data-dir`；
- isolated Git repository branch `companion-test-branch`；
- extension host activation `personal-os.personal-os-companion` 可见。

结果：**12/12 PASS**：

- activation；
- connect；
- workspace/active file；
- selection range/hash/no content；
- repository/branch/commit；
- active editor switch debounce；
- unsaved dirty state；
- explicit share；
- shared source/hash；
- Refresh；
- Disconnect；
- Reconnect。

证据：`vscode-extension-host-results.json` 与 `context-bridge-trace.jsonl`；trace 不含 token 或
selection text。

## 6. Unsupported / not tested in actual VSCode

- extension host crash 的 OS 级击杀由 bridge stale timeout 设计覆盖；自动化未杀真正 extension host。
- multi-root/no workspace/unsupported editor 由 context-provider unit tests 覆盖；真实 host flow
  使用单根 Git workspace。
- VS Code restart 作为新 instance/context_id 处理，旧 context stale；未宣称跨重启 continuation。
- Word/Premiere 没有 adapter。
