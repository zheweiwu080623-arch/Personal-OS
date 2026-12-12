# contracts/ — Planner ⇄ Pigeon 数据契约（Day 1）

这两个进程只通过本目录里的版本化契约交换数据。改契约的规矩：**只增不改**，破坏性变更必须同时新增 fixtures 与双方测试。

| 文件 | 方向 | 用途 |
| --- | --- | --- |
| `viewmodel.v1.schema.json` | 内部（显示层） | 所有显示面共用的 ViewModel。原生视图、Web、CLI、邮件、Markdown 都消费它 |
| `app-status.v1.schema.json` | Planner + Pigeon → 托盘 | 机器可读健康状态；`status.ps1` 只读它，不再解析日志文本 |
| `planner-notifications.v1.schema.json` | Planner → Pigeon | 通知导出（HTTP `/api/export/notifications` 或离线快照） |
| `planner-snapshot.v1.schema.json` | Planner → Pigeon | Planner 离线时的完整只读快照（带 `exported_at` 与 `stale_after_hours`） |
| `pigeon-mail.v1.schema.json` | Planner → Pigeon | `pigeon send-mail --json-stdin` 的入参 |
| `pigeon-mail-result.v1.schema.json` | Pigeon → Planner | 发信结果；Planner 的 `MailPort` 返回类型 |
| `job-spec.v1.schema.json` | Pigeon 内部 | 定时作业定义；`source.type=planner` 是目标形态，`sqlite` 仅排障 |

`fixtures/` 里是从真实系统抓下来的样例，用来做双向测试：给 Planner 的渲染器喂 Planner 的 fixture，给 Pigeon 的渲染器喂 Pigeon 的 fixture，任何一侧改契约先跑 fixtures。

## 契约层怎么跑到仓库里（Day 1）

Planner 仓库由本会话的沙箱明确禁写（DENY ACE），所有改动先在
`work\stage\planner\**` 生成，再用 `work\ops\daily-ops.ps1 -Action apply` 镜像进仓库：
进入前逐文件比对 SHA256，只覆盖有差异的文件，被覆盖的旧版会自动备份到
`work\backups\day1-<stamp>\overwritten\`，事后写一份 `work\apply-logs\apply-<stamp>.json`。
Pigeon 仓库 `<PERSONAL_OS_ROOT>\pigeon` 沙箱可写，契约目录直接落盘。

Day 1 的改动全部是**新增**：`contracts/`、`public/viewmodel.js`、`tests/`，
没有任何既有文件的语义被修改，所以随时可以只删这几个新增文件回滚。

契约版本号写在每个文件里（`$id` 与载荷的 `schema` 字段），载荷版本与文件名一致。
