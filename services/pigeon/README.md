# Pigeon（信鸽）

用**邮件**把你本机的 AI agent 接到任何设备上：手机、平板、工作本发一封邮件，
本机的 Codex 执行，结果原路回信。

不需要公网 IP、不需要域名、不需要科学上网、不需要第三方账号，也不需要改动你现有的
Codex 配置。单文件、零第三方依赖（只用 Python 标准库）。

## 为什么是邮件

- **设备兼容性最好**：Windows / macOS / iPad / iPhone / Android 全都原生支持，
  不需要装任何客户端。
- **国内可直连**：邮箱服务在国内正常可用，不用为了收消息长期挂代理。
- **天然可审计**：每条指令与每次回复都留在邮箱里，可搜索、可回溯。
- **邮箱与你隔离**：agent 的杂事都发生在专用的中转邮箱里，不污染你的重要邮箱。

## 典型架构

```
你的设备 (QQ / iCloud / 任意邮箱)
        │  ① 发一封邮件
        ▼
   中转邮箱 (专用，例如 163)  ◀── ② Pigeon 轮询取信
        ▲                              │
        │                              ▼
        │                        本机 agent (codex exec)
        │                              │
        └──── ④ 结果回信 ◀── ③ 执行完成
```

## 执行状态与对外投递状态

从 2026-11-03 P0 起，Pigeon 不再用一个 `done` 同时表示“agent 跑完”和“邮件真的发出”。

| 字段 | 值 |
| --- | --- |
| `execution_status` | `pending / executing / done / failed / skipped / unknown` |
| `delivery_status` | `not_attempted / submitted / fallback_local / failed / dry_run / unknown` |
| `status` | 组合生命周期：`execution_done / submitted / fallback_local / delivery_failed / ...` |

- SMTP 接受消息只记为 `submitted`；没有读回执时 `external_confirmation=unknown`。
- 发信失败但成功改投本机 Cairn，记为 `fallback_local`，`ok=false`。
- 只生成本地 fallback 不等于外部发送成功。
- `app-status` 不再仅凭 host 已配置就把邮箱标成 `ok`；未做实时认证探测时明确为 `warn`。

## Official QQ learning-material intake

`python -m pigeon.qq_official` is a bounded transport adapter for the official Tencent QQ Bot
platform. It does not automate an ordinary QQ account and does not use private protocols.

```bash
python -m pigeon.qq_official status
python -m pigeon.qq_official setup --json-stdin
python -m pigeon.qq_official pair-start --ttl 600
python -m pigeon.qq_official pair-confirm --openid <owner-openid> --challenge <code>
python -m pigeon.qq_official mock-receive --event event.json
```

- App credentials are accepted only through stdin and stored in Pigeon's ignored `.env`.
- The paired owner OpenID is exact; unauthorized senders are rejected before file handling.
- Events are deduplicated by event ID. A replay returns the prior terminal state without creating a
  duplicate Cairn material reference.
- Pigeon stages the file and sends bytes plus provenance to Cairn. Cairn validates type/content and
  creates a durable resource; University OS then shows it in Pending Material Inbox.
- A transfer receipt does not classify the material and never changes mastery or a study plan.
- Personal QQ developers default to QQ Channels. Group access and message-list C2C scenarios remain
  platform-limited. The current repository reports the live WebSocket as unverified until the user
  supplies an approved official QQ Bot scenario and credentials.

## 5 分钟上手

1. 准备一个**专用中转邮箱**（推荐 163），在邮箱设置里开启 IMAP/SMTP 并生成授权码。
2. 把本项目放到一个固定目录，例如 `C:\Tools\pigeon`。
3. 初始化配置（授权码只写进本机配置文件，不会外传）：

   ```bash
   python pigeon.py --init
   ```

4. 体检，确认登录态、邮箱连通性、agent 命令都没问题：

   ```bash
   python pigeon.py --doctor
   ```

5. 用你的手机给中转邮箱发一封邮件，然后在电脑上跑一轮：

   ```bash
   python pigeon.py --once
   ```

   手机收到回信就说明整条链路通了。之后用 `--loop` 常驻，或交给系统的计划任务。

## 命令

| 命令 | 作用 |
| --- | --- |
| `--init` | 交互式生成配置（第一次用这个） |
| `--doctor` | 上线前体检：配置、登录态、邮箱连通性 |
| `--selftest` | 离线自检整条流水线，不联网、不用真实邮箱 |
| `--once` | 只跑一轮，适合交给计划任务 |
| `--loop` | 常驻轮询，推荐配合开机自启 |
| `--status` | 查看配置与最近任务 |
| `--threads` | 列出可同步的 Codex 会话（配合 `--bind-thread`） |
| `--bind-thread 序号/ID/标题` | 把邮件指令同步进指定 Codex 会话；`off` 解除 |
| `--dry-run 邮件.eml` | 处理本地邮件副本，只写出回信不发送 |

## 同步到 Codex 会话历史

默认每封邮件都是一个独立会话，这符合"任务之间互不干扰"的直觉，但代价是：
它们在 Codex 的会话列表里**看不见**（`codex exec` 起的一次性会话不进侧栏）。

想让"手机发出去的邮件指令"和"电脑上看到的 Codex 对话"是同一条线，就绑定一个会话：

```bash
python pigeon.py --threads            # 看看有哪些会话可选（✓ = 会显示在 Codex 左侧列表）
python pigeon.py --bind-thread 3      # 把邮件指令同步进第 3 个会话
python pigeon.py --bind-thread off    # 解除，回到"每封邮件独立会话"
```

绑定之后：

- 每封邮件都会被**追加**进那个 Codex 会话，指令与结果都出现在会话历史里；
- 回信末尾仍会带上会话 id，直接回信就能接着上一轮继续；
- 建议单独建一个会话（例如「📮 Pigeon 收件箱」）来当收件箱，别用正在干活的会话；
- 该会话的上下文会随邮件累积（更连贯，但每封邮件的输入 token 更多、花费略高）；
- 如果那个会话正被 Codex 桌面端占用、这一轮没写进去，Pigeon 会自动退回独立会话执行，
  并在回信里注明"这次没同步"，不会让指令丢失。

## 安全

- **白名单**：只有 `allow_senders` 里的地址发来的邮件会被执行，其他人发来的直接忽略。
- **去重**：按 `Message-ID` 去重，同一封邮件不会被执行两次。
- **登录态保护**：每次执行前自动备份 `auth.json`，若被意外登出会自动恢复。
- **不要提交配置**：`pigeon.config.json` 里含邮箱授权码，`.gitignore` 已排除。
- **沙箱**：agent 默认以 `workspace-write` 沙箱运行在工作目录内，越权命令会被拦下。

## Windows 上常驻运行

先把整个 `pigeon` 文件夹放到一个**固定位置**（例如 `C:\Tools\pigeon`），再选一种方式：

- **手动跑一次**：双击 `windows\start-pigeon.cmd`
- **常驻 + 自动看护（推荐）**：双击 `windows\安装开机自启.cmd`

  它会做两件事：① 在「启动」文件夹放一个快捷方式，登录后自动拉起托盘 + 邮件桥；
  ② 注册计划任务 `PigeonBridgeGuard`，每 5 分钟兜底检查一次（托盘和邮件桥一起被杀
  也能恢复）。平时不需要管理员权限。
- **撤销**：双击 `windows\卸载开机自启.cmd`（配置和任务记录都不会动）

存活判断基于心跳文件 `pigeon.heartbeat`，不依赖进程枚举权限，因此不受系统权限差异影响。

### 兜底看护（2026-09-19 起）

双击 `windows\install-scheduled-guard.ps1`（或执行下面对应的命令）会注册计划任务
`PigeonBridgeGuard`，每 5 分钟检查一次：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File <PERSONAL_OS_ROOT>\pigeon\windows\install-scheduled-guard.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File <PERSONAL_OS_ROOT>\pigeon\windows\install-scheduled-guard.ps1 -Status   # 看状态
powershell -NoProfile -ExecutionPolicy Bypass -File <PERSONAL_OS_ROOT>\pigeon\windows\install-scheduled-guard.ps1 -Remove   # 撤销
```

它和托盘里的看护是**互补**的：托盘看护负责 15 秒级的快速拉起，兜底看护负责
"托盘和邮件桥一起被外部干掉"这种极端情况（详见下一节）。

## 为什么 Pigeon 会"死掉"

按发生次数排序，一共有三种，前两种已经修掉：

1. **被别的程序连坐杀掉（2026-09-19 发现）**
   把 Pigeon 从 Codex 桌面端（或任何应用）里启动时，它的进程会挂在那个应用的进程树下。
   Codex 桌面端每次自动更新都会用 `ForceTargetApplicationShutdown` 关掉自己那棵进程树——
   于是托盘和邮件桥**同一秒**消失，两边日志都没有任何报错、也没有崩溃记录。
   * 修法：兜底看护计划任务的父进程是系统服务，不属于任何应用，5 分钟内一定把它拉回来；
     邮件桥启动时还会把父进程写进 `pigeon.pid` 与日志，下次一眼能看出"当时挂在谁下面"。
2. **没人看护（2026-09-15 / 09-17）**
   早期只有一个后台进程：它挂了没人知道（9/15 停了 2 小时）；后来加了托盘看护，
   但托盘自己死了也无人知晓（9/17 18:41 到 9/18 17:09 停了近一天）。
   * 修法：邮件桥与托盘互相看护 + 计划任务兜底。
3. **被自己的看护误杀（2026-09-18）**
   电脑休眠时心跳必然"停在上一次写文件的时刻"，醒来后旧逻辑把它当成进程卡死，
   杀掉重来——连续几次之后就成了"睡一觉醒来 Pigeon 就没了"。
   * 修法：心跳交给独立线程写、判死门槛放宽到 180 秒并要求连续确认、休眠后给 3 分钟宽限。

想进一步排查时看这几个文件：`pigeon.log`（业务日志）、`pigeon.log.crash`（崩溃栈）、
`launcher.log`（托盘看护）、`pigeon.guard.log`（兜底看护）。

## 已知坑

- 如果 `~/.codex/config.toml` 里有 `forced_login_method = "api"`，CLI 会认为必须用
  API key 登录，并在已用 ChatGPT 登录的机器上尝试登出。Pigeon 默认会给每次调用加上
  `-c forced_login_method="chatgpt"` 规避，但你自己手动执行 `codex exec` 时要注意。
- 163 / QQ 之间的自动收发容易被判垃圾邮件，建议在两边互相加白名单。
- 邮件是轮询，不是即时；`poll_interval_sec` 决定延迟。

## 路线图

- v0.2 多收件箱、附件回传、失败重试与退避
- v0.3 可选的通知加速通道（Bark / 飞书机器人），仅用于"更快知道结果"
- v1.0 跨平台打包（Windows / macOS / Linux）、一键安装脚本、架构文档

## 备用通道：邮件发不出去时，内容送到本机 Cairn（2026-10-01）

**为什么有它**：中转邮箱的服务商会风控。2026-10-01 实测过一次：163 突然开始拒绝 SMTP 认证
（`535 Error: authentication failed`）——**收信一切正常，发信全挂**，回信和课程材料邮件都卡在
`outbox/` 里等人。这期间内容不该丢，于是加了一条**不依赖外网、也不需要新凭据**的备用通道：

```
发信失败 → POST http://127.0.0.1:3210/api/local-drop → 本机 Cairn 写进「通知」页
                                                      （并推一条 Bark 短句到手机）
```

三条刻意的边界（都写在 `pigeon/adapters/local_drop.py` 的文件头里）：

1. **只走本机**：127.0.0.1，Cairn 那边也只接受 loopback 来的请求；
2. **不假装邮件发出去了**：原消息**仍留在 `outbox/`**，邮件恢复后照旧补发（宁可收到两次）；
3. **只送正文**：附件不进通知（附件走邮件；超大附件本来也不该塞进通知里）。

配置（`pigeon.config.json`，不写就是默认值）：

```json
"fallback": {
  "enabled": true,
  "url": "http://127.0.0.1:3210/api/local-drop",
  "timeout_sec": 5,
  "push": true
}
```

* `enabled: false` = 关掉备用通道（邮件坏了就真的没有兜底）；
* `push: false` = 只进 Cairn 的通知页、不推手机；
* 投递时带 `urgent: true`（内部字段）= 连免打扰一起绕过，默认**尊重免打扰**。

体检：`python pigeon.py --doctor` 会多查一条 `备用通道（本机 Cairn）`，Cairn 没在跑就会标出来。
手工验证（不真的发信，只走备用通道）：

```bash
PIGEON_FORCE_FALLBACK=1 python -m pigeon send-mail --json-stdin < 请求.json
```

## 许可

**MIT**，见 [LICENSE](LICENSE)（Copyright (c) 2026 OS Contributors）——与 Cairn 保持一致，方便两边代码互相参考。

---

## 分流：按主题前缀把邮件分到不同的线（2026-10-02）

用户 2026-10-02 要求「做分流」。做法**不是**多收件箱 —— 一个邮箱 + **主题前缀**就够，
而且"谁发的"仍然由 `allow_senders` 把关：

```json
"routes": [
  { "id": "paper", "label": "论文", "prefix": "[论文]", "session": "", "task_template": "", "notify": true },
  { "id": "life",  "label": "生活", "prefix": "[生活]", "session": "", "task_template": "", "notify": true },
  { "id": "misc",  "label": "杂事", "prefix": "",       "session": "", "task_template": "", "notify": true }
]
```

每条线可以有自己的三样东西：

| 字段 | 作用 |
| --- | --- |
| `task_template` | 这条线专用的任务模板（留空 = 用全局 `agent.task_template`）。模板里可用 `{prompt}` `{brief}` `{route}` `{subject}` |
| `session` | 这条线专属的 **Codex 会话**（留空 = 用全局 `agent.sync_thread`）—— 论文与生活的上下文各走各的，不互相污染 |
| `notify` | 这条线跑完要不要**推手机**（`false` = 只回信、不打扰） |

匹配规则：**前缀最长的先匹配**（大小写不敏感）；空前缀那条是**兜底**；
一条都没匹配上（且没兜底）→ 那封邮件**不执行**，只回一句说明。
回信主题会自动带上这条线的标签（`Re: [论文] …`），你在邮箱里一眼能看出是哪条线、也能用规则自动归档。

老配置的保护：如果 `require_prefix` 非空，那么**必须**带它才会被执行 ——
兜底线不会把以前该被忽略的邮件放进来。

## 通知线：并列的第二条备用线（2026-10-02）

线 1（经本机 Cairn）好用，但它有个单点：**Cairn 没在跑，这条就哑了**。所以加了**并列的第二条线**：

```json
"notify": {
  "enabled": true,
  "max_chars": 140,
  "lines": [
    { "kind": "cairn", "enabled": true },
    { "kind": "bark", "enabled": false, "key": "", "server": "https://api.day.app", "level": "active" },
    { "kind": "webhook", "enabled": false, "url": "", "format": "plain" }
  ]
}
```

| 线 | 是什么 | 需要什么 |
| --- | --- | --- |
| 线1 `cairn` | 投到本机 Cairn：内容进「通知」页 + Cairn 帮推 Bark | 无需配置（默认开） |
| 线2 `bark` | **Pigeon 自己直推 Bark**，不经过 Cairn —— Cairn 挂了也能提醒你 | 把 Bark 的 key 填进 `key`，`enabled` 改 true |
| 线3 `webhook` | 任意 webhook：飞书机器人（`format: "feishu"`）或自建小服务（`plain`） | 填 `url`，`enabled` 改 true |

三条**并列**，互不等待（线程池同时发）：谁成功都算"通知到了"；一条失败不影响另外几条；
全都失败只记一行日志，**绝不影响任务本身**。`python pigeon.py --doctor` 会逐条报状态：

```
✓ 通知线：线1 本机 Cairn✓ · 线2 Bark 直推✗（还没填 key） · 线3 Webhook✗（还没填 url）
```

---

## 通知加速：任务跑完，手机先响一下（2026-10-02，路线图 v0.3 第一块）

邮件是**轮询**的：结果已经出来了，你还得等下一轮才收到回信。这一块就是补掉那段等待 ——

```text
任务跑完 + 回信发出 ──► 手机一条短句（"✅ 任务标题：结果开头…"）
发信失败、已改投本机 ──► 手机也会响一下（"📨 邮件发不出去，已投到本机…"）
```

三条边界（和备用通道同源）：

1. **不新增凭据**：推送走本机 Cairn 的同一个投递口（Bark 的 key 在 Cairn 里，Pigeon 不另存）；
2. **只记不弹**：投递时带 `silent: true` —— Cairn 只留一条记录、**不弹桌面通知**
   （手机已经响了，页面上再弹一次是噪音；但事后能查到推过什么）；
3. **推不出去不影响任务**：任何失败只记一行日志，该回信照回信；仍然**尊重免打扰**
   （安静时段不响，这是 Cairn 的规则）。

```json
"notify": { "enabled": true, "max_chars": 140 }
```

`enabled: false` 就关掉。手工验证：`python pigeon.py --selftest` 里有一条用假 HTTP 的用例
（**自检不会真的推你手机** —— 这本身也是 2026-10-02 修掉的一个副作用：以前自检会通过
通知通道真的推手机，跑一次测试骚扰一次）。

## outbox 记账（2026-10-02）

以前 `sendmail-*.eml`（Cairn 走 `send-mail` 发出的那批）**从来不改名**，于是 `outbox/` 只增不减、
也分不清哪些是"发成功的留档"、哪些是"真失败等人管"。现在：

* 发成功 → 改名成 `*.eml.sent`（和回信那条路同一个约定）；
* 发失败 → **保持 `.eml`**（留着等重试 / 一眼看出出过事），并走备用通道把事情送到你面前。
