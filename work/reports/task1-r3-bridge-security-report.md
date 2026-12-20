# Task 1 R3 — Bridge Security Report

日期：2026-12-20  
状态：PASS

## 1. Transport choice

R3 使用 authenticated loopback HTTP IPC，而不是 Named Pipe：

- bind 固定 `127.0.0.1`，端口配置化，不绑定 LAN；
- 每 session 生成 32-byte random token；
- token 只写入 user-local runtime `companion-session.json`；
- session file 不进 repo、截图、trace 或日志；
- Companion URL fragment 载入 token 后立即 `history.replaceState` 清除地址栏；
- HTTP 不提供读取 session/token endpoint。

Windows Named Pipe仍可是未来增强；R3 选择已验证的 loopback IPC 满足 local-only/random session token。

## 2. Authentication / identity

所有 `/v1/*` 数据/IPC 路由（除最小健康检查）要求：

- `Authorization: Bearer <session-token>`；
- `X-POS-Client-Id`；
- context/disconnect/selection share 只允许 `personal-os-vscode-extension`；
- companion UI actions 只允许 `personal-os-companion-ui`；
- 未认证返回 401，错误 client capability 返回 403。

## 3. Replay / size / schema

- context/selection write 要求 `X-POS-Request-Id`；
- 相同 scope+request id 在 300 秒窗口内拒绝 replay（409）；
- context 最大 65,536 bytes；selection share 最大 220,000 bytes；
- 超出上限返回 413；
- 无 token/错误 client/非法 context/schema/selection content 均拒绝；
- normal context 中 selection.content 必须为 null；
- selection share 必须 `confirmed=true` 且 `permission_scope=explicit_user_action`，并匹配 current context_id。

## 4. Command allowlist

Bridge 只暴露显式路径：

- state；
- R2 read proxy：catalog/project/task/activity；
- explicit TaskIntent POST；
- VS Code context/disconnect/selection share；
- UI refresh request；
- extension control sequence。

没有 generic `/proxy?url=`、shell、file read、arbitrary command 或 Owner DB endpoint。

## 5. Stale / disconnect

- default stale timeout 30 秒；
- stale 后 `/v1/state` 返回 `connected=false, context=null`，仅保留最小 last summary；
- companion UI 显示 Stale/Disconnected，不把旧 active file 当 current；
- bridge unavailable：UI 显示 disconnected；
- reconnect：extension重新发布 context；
- extension disconnect 明确写 connected=false。

## 6. Privacy proof

Bridge trace only records kind/context id/has_selection_range/share id/file URI/length/error—not
selection text/token。自动化断言 trace 不包含 shared text 或 session token。

真实 VS Code context 中：

- normal selection.content null；
- shared selection 仅显式 share command 后出现；
- no full file、terminal、env、credential field；
- WebView NavigationStarting只允许 127.0.0.1；
- CSP companion page `connect-src 'self'`，无外链脚本。

## 7. Tests

`tests/companion-bridge.test.mjs` PASS：

- unauth 401；
- wrong client 403；
- valid context 202；
- replay 409；
- context content present 400；
- oversized 413；
- implicit/unconfirmed selection share 400；
- explicit share 202 且 state 可见；
- stale 后 context null；
- TaskIntent proxy 202 queued；
- Agent Core NOT_CONNECTED；
- trace 无文本/token。

## 8. Limitation

这是 local user boundary，不是抵御已取得同一 Windows 用户权限恶意进程的 OS sandbox；session file
依赖用户目录 ACL。没有宣称它对其他本机用户或已入侵的同用户进程提供加密隔离。
