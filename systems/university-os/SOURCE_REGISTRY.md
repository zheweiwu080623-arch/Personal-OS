# SOURCE_REGISTRY —— 来源登记与隐私边界

> 原则（构建指令 §12 / §13）：**没有注册过的来源，一个字节都不读。**
> 注册必须写清四件事：SOURCE / PERMISSION / DATA SCOPE / RETENTION。

## 1 · 注册表里到底存了什么

```json
{
  "id": "git:cairn",
  "source_type": "GIT",
  "adapter": "git",
  "permissions": ["read"],
  "scope": {"repo": "<EXAMPLE_REPO>", "commits": 8},
  "retention_days": 90,
  "enabled": true,
  "status": "enabled",
  "device": "",
  "note": "本机真实仓库（只读 git log/status）",
  "last_pull": "2026-10-12T01:04:52+00:00",
  "last_result": "拉取 8：新增 8（重复 0、被取代 0、冲突 0）"
}
```

| 要素 | 含义 | 硬性要求 |
| --- | --- | --- |
| SOURCE | 来源 id + 类型 | 类型必须是十种之一；`id` 唯一 |
| PERMISSION | 允许做什么 | **本阶段只允许 `read`**；写权限会被注册表直接拒绝 |
| DATA SCOPE | 能看多大范围 | **必填**，空 scope 会被拒绝（不许隐式全盘） |
| RETENTION | 证据留多久（天） | 到期标 `STALE`（保留记录，不再作为依据） |

## 2 · `init` 默认登记了什么（只有这些）

| 来源 id | 类型 | 范围 |
| --- | --- | --- |
| `agent-actions` | AGENT | 本系统**自己的**审计日志（`personal/audit/audit.jsonl`） |
| `user-input` | USER | `personal/inbox/user_input.jsonl`（你说的话） |
| `device-heartbeats` | DEVICE | `personal/inbox/device_heartbeats.jsonl`（平板/手机心跳） |
| `device:pc` | 设备 | 本机（PC），能力：filesystem / git |

**文件系统 / Git / GitHub / 邮箱 / 日历一律没有默认打开** —— 它们都要写一句显式注册。
测试 `test_default_registration_is_narrow` 固定了这条纪律。

## 3 · 怎么接一个真实来源（可直接复制）

### 3.1 文件系统（只看点名的那几个文件/目录）

```bash
python run.py source register fs:cairn-readme --type FILESYSTEM \
  --scope '{"paths":["<USER_HOME>/Desktop/Cairn/README.md"],"emit_modified":true}' \
  --retention 30 --note "Cairn 的 README"

python run.py sync run --source fs:cairn-readme
```

要让某条文件证据挂到某个任务上（**必须显式**）：

```bash
python run.py source register fs:task-evidence --type FILESYSTEM \
  --scope '{"paths":["<EXAMPLE_REPO>/README.md"],"tasks":{"<EXAMPLE_REPO>/README.md":"task_xxx"}}'
```

### 3.2 Git（只读 log / status）

```bash
python run.py source register git:cairn --type GIT \
  --scope '{"repo":"<USER_HOME>/Desktop/Cairn","commits":10,
            "tasks":{"docs: 整理 README 的章节":"task_xxx"}}' \
  --retention 90 --note "本机仓库，只读"
```

* `tasks` 是把"提交主题 → 任务"的映射**写下来**；不写就只是观察，不会算作某任务的证据。
* 多用户/沙箱环境下 git 可能报 `dubious ownership`；适配器用 `-c safe.directory=<该仓库>`
  只对本次只读命令放行，**不改全局 git 配置**。

### 3.3 GitHub（release / commit）

```bash
python run.py source register github:cairn --type GITHUB \
  --scope '{"repo":"zheweiwu080623-arch/Cairn"}' --retention 180
```

本机没装 `gh` 时会如实报 `unavailable`（不假装成功）。没有凭据时用 mock 模式先把链路跑通：

```bash
python run.py source register github:demo --type GITHUB \
  --scope '{"repo":"demo/demo","mock":true,
            "releases":[{"tag":"v1.0.0","name":"v1.0.0","published_at":"2026-10-01T00:00:00Z"}]}'
```

mock 产出的证据在 `provenance.mock = true` 上留了印，不会被当成真实事实。

### 3.4 邮箱（只读导出的 .eml 目录，不读正文、不碰实时邮箱）

```bash
python run.py source register email:export --type EMAIL \
  --scope '{"dir":"<USER_HOME>/Documents/平板回传/mail-export","mailbox":"saved"}' --retention 60
```

只解析信封字段（主题 / 发件人 / 日期 / Message-ID）。测试里专门断言了正文不会被读进来。

### 3.5 日历（走 Cairn 的只读接口）

```bash
python run.py source register cal:cairn --type CALENDAR \
  --scope '{"provider":"cairn","url":"http://127.0.0.1:3210"}' --retention 30
```

Cairn 没在跑 → `unavailable`，其它来源照常同步。

### 3.6 用户输入（唯一能到 CONFIRMED 的来源）

往 `personal/inbox/user_input.jsonl` 追加一行即可（平板也能推）：

```json
{"subject":"task:task_ab12","event":"user_confirmed_done","task":"task_ab12","id":"u-001","at":"2026-10-12T09:00:00+08:00"}
```

或者直接记一条：

```bash
python run.py evidence add --subject "task:task_ab12" --event user_confirmed_done \
  --task task_ab12 --source-type USER
```

### 3.7 设备心跳（平板 / 手机 / 另一台电脑）

```bash
python run.py device register device:tablet --type TABLET --capabilities "notes,camera"
echo '{"device":"device:tablet","app":"StarNote","at":"2026-10-12T08:40:00+08:00"}' >> personal/inbox/device_heartbeats.jsonl
python run.py device list
```

太久没心跳（默认 30 分钟）→ 该设备名下的来源会被跳过，并记 `device_offline`。

### 3.8 合成来源（测试 / 演练专用）

```bash
python run.py source register fake:git --type GIT \
  --scope '{"fixture":"<EXAMPLE_PATH>/fake_git.json","source_type":"GIT"}'
```

六种假来源（Fake Git / Filesystem / Email / Calendar / Device / User）共用这一个适配器，
区别只在 fixture 里每条事实写的 `source_type`。产出的证据带 `provenance.synthetic = true`。

## 4 · 体检与运维

```bash
python run.py source list            # 有哪些来源
python run.py source show <id>       # 一个来源的完整边界
python run.py source doctor          # 现在谁可用、谁离线、证据总量
python run.py source disable <id>    # 停用（历史证据保留）
python run.py source enable  <id>
python run.py source adapters        # 本系统有哪些适配器可用
```

体检输出示例：

```
# 来源体检
- git:cairn [GIT] 可用
    仓库：<USER_HOME>/Desktop/Cairn
- device-heartbeats [DEVICE] 设备离线
- email:export [EMAIL] 不可用
    目录不存在：<EXAMPLE_REPO>/mail-export
证据：9 条（有效 9、被取代 0、过期 0、冲突 0）
事件：14 条
```

## 5 · 边界与自我保护

| 危险动作 | 本层的态度 |
| --- | --- |
| 全盘扫描 | 不提供。只认 scope.paths 里的路径（可 glob） |
| 读浏览器历史 / 聊天记录 / 邮件正文 | 不提供。`BROWSER` 只留类型位 |
| 写权限 | 注册表直接拒绝（只允许 `read`） |
| 未注册来源 | 同步拒绝并记 `source_not_registered` |
| 停用的来源 | 拒绝并记 `source_denied` |
| 过期证据 | 标 `STALE` 保留（不做静默删除） |
| 冲突证据 | 标 `CONFLICTED`，不允许被当成依据，等人裁决 |

## 6 · Phase 5 补充：四个真实来源的 scope 写法

（对应 `REAL_SOURCE_TEST_REPORT.md`；这四条就是本机**实际注册**的样子。）

### 6.1 Filesystem —— 目录级注册

```bash
python run.py source register fs:pigeon --type FILESYSTEM \
  --scope '{"dirs":["[PIGEON_SOURCE_ROOT]"],"include":["*.py","*.md","*.json"],
            "exclude":[".git","__pycache__","outbox","tmp","cache","logs"],
            "max_files":200,"emit_modified":true,"modified_within_hours":240}' \
  --retention 90 --note "只读文件时间戳"
```

| 键 | 作用 |
| --- | --- |
| `paths` | 单个文件或 glob（存在性 / 缺失） |
| `dirs` | **显式注册的目录**（会遍历；排除规则只看相对该目录的路径段） |
| `include` / `exclude` | 目录遍历时的过滤（默认排除 `.git/node_modules/__pycache__/.scratch/.venv/outbox/tmp/cache`） |
| `max_files` | 硬上限（默认 400），防一次拉爆 |
| `emit_modified` + `modified_within_hours` | 只有"确实很新"的文件才报 `file_modified` |
| `tasks` | `{绝对路径: task_id}` —— 把某个文件显式挂到某个任务上 |

### 6.2 Git —— 仓库级注册（含分支 / tag / release / 测试报告）

```bash
python run.py source register git:cairn --type GIT \
  --scope '{"repo":"<USER_HOME>/Desktop/Cairn","commits":15,
            "test_report":"<EXAMPLE_PATH>/to/last-tests.json"}' --retention 180
```

产出事件：`commit_created`（HIGH）· `commit_reverted` · `working_tree_dirty` ·
`branch_merged`（`git branch --merged <默认分支>`）· `tag_created` · `release_created`
（只有版本号形状的 tag 才算发布）· `tests_passed` / `test_failed`
（来自**你写的** `test_report` 文件：`{"passed":140,"failed":0,"at":"...","label":"..."}`，
**不靠跑测试**）。

`branches: false` / `tags: false` 可以关掉对应部分。

### 6.3 Calendar —— 注册日历 + 选中事件

```bash
python run.py source register cal:cairn --type CALENDAR \
  --scope '{"provider":"cairn","url":"http://127.0.0.1:3210",
            "calendars":["Planner"],"event_filter":{"include":["考试|quiz"],"exclude":["提醒"]}}'
```

**铁律**：日历条目永远是中性证据（family=0），`data.attendance` 恒为 `unknown（不推断出勤）`；
判据即使点名 `calendar_event` 也不会因此算完成（除非显式 `allow_neutral: true`）。

### 6.4 Email —— 导出目录 + 显式分类规则

```bash
python run.py source register email:export --type EMAIL \
  --scope '{"dir":"<项目>/personal/inbox/mail-export","folders":["inbox","admissions"],
            "rules":[{"id":"offer","event":"application_accepted",
                      "from_contains":"admission","subject_contains":"offer"},
                     {"id":"prof","event":"professor_replied",
                      "from_contains":"@sjtu.edu.cn","subject_contains":"re:"},
                     {"id":"ddl","event":"deadline_changed","subject_contains":"deadline"}]}' \
  --retention 60
```

只读 `.eml` 的**信封字段**（主题 / 发件人 / 日期 / Message-ID）；`folders` 之外不读；
命中规则 → 产出该事件（`application_accepted` 是 HIGH），没命中 → `email_received`（中性）。
**正文永远不参与判断** —— 用正文里的词写规则是匹配不到的（有测试固定）。

## 7 · Phase 6 补充：设备（离线队列）作为一种来源

设备不是"另一个数据库"，它是**来源 + 客户端 + 执行节点**。接法是两步：

```bash
# 1) 登记设备 + 拿令牌（明文只出现这一次）
python run.py device register device:tablet --type TABLET --capabilities "notes,reading"
python run.py device token device:tablet          # → devtok_xxx（放进平板配置里）

# 2) 把设备的队列登记成来源（scope 写清是哪台/哪几台设备）
python run.py source register device-inbox:device:tablet --type DEVICE \
  --adapter device-inbox --scope '{"devices":["device:tablet"]}' --retention 365
```

平板侧要做的只有一件事：**把本地事件追加进队列文件**（离线也能写）：

```
personal/inbox/devices/device_tablet.jsonl   # 一行一条：
{"id":"dev_xxx","at":"2026-10-12T09:00:00+08:00","channel":"notes",
 "data":{"title":"第 3 章阅读笔记"},"token":"devtok_xxx"}
```

| 通道 | 产出的事件 | 典型用途 |
| --- | --- | --- |
| `notes` / `reading_notes` | `note_created` | 笔记、读书笔记 |
| `task_inbox` + `{"state":"done"}` | `task_checked` | 在平板上勾掉任务 |
| `task_inbox` + `{"state":"pending"}` | `task_unchecked` | 标记还没做完（与上面冲突时进 CONFLICTED） |
| `documents` | `document_modified` | 文档改动（平板默认**没有**这个通道） |
| `calendar` | `event_created` | 手机端建日程 |

运维命令：`device list` / `device scope <id>` / `device set-scope <id> --channels notes`
/ `device revoke <id> --reason "丢了"` / `queue show <id>` / `queue pull <id>`
/ `conflict list` / `conflict resolve "<subject>" --strategy timestamp|evidence|user`。

## 8 · Source coverage report (2026-11-02)

`python -X utf8 run.py source coverage` is read-only. It reports:

- the six audit categories: Canvas, email, calendar, Feishu, devices and local files;
- `registered`, coverage and completeness without inventing absent sources;
- last successful pull, last new content and last attempted poll separately;
- transport status and content freshness as distinct values.

`UNREGISTERED` and `UNKNOWN` are uncertainty states, never evidence of zero
content. A healthy registered source is at most
`BOUNDED_TO_REGISTERED_SCOPE`; this does not prove external completeness.

