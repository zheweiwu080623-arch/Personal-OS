# Bridge v2 安全报告

## 保留的 R3 安全边界

Bridge 只 bind `127.0.0.1`；每次启动随机 32-byte session token 只写用户本地 session file，不经 HTTP 下发；bearer token + allowlisted `X-POS-Client-Id` 同时校验。请求有唯一 `X-POS-Request-Id` 与 replay map；body 有 4 KB/20 KB/64 KB/220 KB 等按路由上限；context 超 60 KB 拒绝。默认 30 秒 stale，active view stale 时不返回旧 context。

## v2 增量

- 四个独立 client：VS Code、Word、Premiere、Companion UI；各有不可互换的 capability declaration。
- UI 不能 publish context/share；VS Code/Word 不能 share timeline；Premiere 不能 share selection；client identity 必须与 `application_id` 匹配。
- typed schema 必须与 `application_id` 匹配，未知 app/schema 拒绝。
- `safeContextForUi` 同时删除 v1 `selection.content` 与 v2 `selection_metadata.content`。
- 默认 300 authenticated requests/minute/client；超出 429 并带 `Retry-After`。Unauthenticated 请求不进入 in-memory working sets。
- Trace ring 上限 80；写盘 row 只含 kind、application、context id、长度/count 等。实测 trace 不含 token、选区正文、timeline summary 正文或媒体路径。
- `/v1/state` 只返回 active application 的 live context；每 app 独立 status、age、context id；shared selection/timeline 只在对应 active app 中暴露。

## 显式分享

Selection/Timeline POST 都要求 `permission_scope=explicit_user_action`、`confirmed=true`、当前 context id、允许的 client。源适配器与 UI 都不提供自动分享：VS Code 命令二次确认，Word 任务页浏览器 confirm，Premiere panel 两步 confirm。失败或缺确认返回 400/409。

## 测试

Bridge v1 安全回归 1/1 PASS；v2 多应用隔离与安全 3/3 PASS。覆盖未认证、错 client、跨 app schema、自动 content 注入、replay、payload size、wrong share client、per-app disconnect、stale、shared context 隔离、rate limit、trace privacy、Word static route/CSP。

未做：Windows Named Pipe、mTLS、OS 用户隔离之外的原生安装器、公开网络暴露；本阶段明确保持 loopback local-only。
