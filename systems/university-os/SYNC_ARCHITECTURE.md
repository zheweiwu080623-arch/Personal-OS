# SYNC_ARCHITECTURE —— 同步层

> 一句话：**同步只往系统里搬"证据"，永远不直接改任务状态。**

## 1 · 流水线

```
pull → normalize → deduplicate → conflict detection → store evidence → update state
```

| 步骤 | 谁做 | 要点 |
| --- | --- | --- |
| pull | 适配器 | 只读注册过的范围；拿不到就如实报告，不假装 |
| normalize | 适配器 | 把六种现实翻译成同一种 Evidence（这是分层的关键） |
| deduplicate | EvidenceStore | 同一 `dedup_key` 只留一条，追加 `seen_count` 与 observations |
| conflict detection | EvidenceStore | 同一 subject 上方向相反 → 双方 `CONFLICTED`，**谁都不许当依据** |
| store evidence | EvidenceStore | 同时写一条 `evidence:<event>` 事件 |
| update state | SyncEngine → CurrentState | 重建状态（证据段落），**不改任何任务状态** |

## 2 · 七种必须扛住的情况（构建指令 §11）

| 情况 | 处理方式 | 落点 | 测试 |
| --- | --- | --- | --- |
| **重复事件** | 同 `dedup_key` → 不新增，`seen_count` +1，追加一次 observation | `store.add()` | `test_4_duplicate_evidence_is_collapsed` |
| **过期事件** | 同来源同主题同事件里更旧的 → `SUPERSEDED`（**保留**，不删） | `store.add()` | `test_outdated_event_is_superseded_not_deleted` |
| **来源冲突** | 同一 subject 方向相反 → 双方 `CONFLICTED`；评估结论退化为 `UNKNOWN`，等人裁决 | `store.add()` + `evaluator` | `test_3_conflicting_evidence_is_flagged_not_resolved` |
| **来源缺失** | 注册了但拿不到（没装 gh / 仓库不在 / 目录没有） → 该来源 `unavailable`，**整轮不失败** | `sync._sync_one` | `test_7_missing_source_is_reported_not_fatal` |
| **时间戳差异** | 一律用来源时间排序；与本机时钟相差 > 10 分钟 → 记一条 `clock_skew` 事件 | `sync._skew_minutes` | `test_clock_skew_is_recorded` |
| **设备离线** | 设备太旧没心跳 → 该设备名下的来源整条跳过，记 `source_skipped_device_offline` | `devices.is_offline` + `sync` | `test_6_offline_device_skips_its_sources` |
| **部分同步** | 每个来源单独记结果；正常 + 有问题 → 整体 `partial`；全失败 → `failed` | `sync.sync()` | `test_partial_sync_when_one_source_fails` |

另外两个"边界结果"是单独的状态，不和上面混：

* `denied`：来源未注册 / 被停用 / 没有 read 权限 / **读取被系统拒绝**；
* `empty`：来源可用但"现在没有新事实"（**不是错误**，例如审计日志还没有内容）。

## 3 · 只读保证（不碰别人的东西）

| 来源 | 保证 |
| --- | --- |
| 文件系统 | 只 stat / 读**已注册路径**（支持 glob）；不改、不删、不遍历未注册目录 |
| Git | 只跑 `log` / `status`；`-c safe.directory=<repo>` **只对本次命令、只对这一个注册仓库**放行（不改你的全局 git 配置）；不 fetch、不 checkout |
| GitHub | `gh api` 只读 GET；没装 gh → 如实报 unavailable（或用显式 mock） |
| 邮箱 | **只读你导出的目录里的 `.eml` 的信封字段**（主题 / 发件人 / 日期 / Message-ID），**不读正文**、不连你的实时邮箱 |
| 日历 | 走 Cairn 现有的只读接口，不新增账号、不存凭据 |
| Agent 动作 | 读本系统自己的审计日志，固定 LOW 置信度 |
| 设备 | 只读心跳文件 + 设备登记表 |

## 4 · 规范状态与设备（构建指令 §7 / §8）

```
PC ───────┐
Tablet ───┼──→ University OS（唯一真相）→ Current State
Phone ────┤
Email ────┤
GitHub ───┤
Calendar ─┘
```

* **设备不是个人状态**：`Device` 只有 id / type / owner / capabilities / last_seen / status，
  它出现在状态的"设备"段落里是为了回答"现在能问到谁"，不是"我是谁"。
* **设备之间不互相复制状态**：每台设备只是来源；状态只在 University OS 这一侧推导。
* 掉线 = "现在问不到它"，于是跳过它的来源并记一笔事件 —— 不是删除它的历史证据。

## 5 · 状态可以从事件重算（构建指令 §10）

```
Events + Context + Tasks + Projects + Evidence → State Rebuild
```

```bash
python run.py state verify    # 自检：磁盘上的状态 vs 重新推导一遍
python run.py state repair    # 不一致就按推导结果覆盖（等价重建）
python run.py state rebuild   # 重建 + 附上事件重放摘要
python run.py event replay    # 只看事件层重放出了什么
```

演示（`demo/evidence-state-rebuild.md`）：把状态里的学期与目标故意写坏 → `verify` 报出不一致字段 →
`repair` 恢复 → 再 `verify` 通过。**状态坏了就从事件与数据重算，而不是手改。**

## 6 · 一轮同步的输出长什么样

```
# 同步结果（ok）
## 每个来源
- ✅ git:cairn [ok] 拉取 8：新增 8（重复 0、被取代 0、冲突 0）
- ✅ fs:uos    [ok] 拉取 1：新增 0（重复 1、被取代 0、冲突 0）
- · agent-actions [empty] 这个来源现在没有新事实
## 合计
- 来源 5（正常 5 / 有问题 0）
- 拉取 9 → 新增 8（重复 1、被取代 0、冲突 0）
- 证据总量：9
```

每个来源还会写回注册表（`last_pull` / `last_result`），所以"为什么最近没数据"随时可查。

## 7 · 命令

```bash
python run.py sync run [--source <id> ...] [--dry-run] [--retention]
python run.py sync status           # 每个来源现在可不可用（含设备离线）
python run.py source doctor         # 同上的人类可读版
python run.py evidence list|show|why|conflicts|summary
python run.py device list|register|heartbeat|sweep
python run.py event tail|stats|replay
```

## 8 · 2026-11-02 reliability and storage repairs

* Evidence and observation ingestion use one collection read and at most one
  write per batch. An identical replay does not increment `seen_count` or write
  `evidence.json` / `observations.json`, including tokenless evidence.
* Disabled sources return `unavailable` without a poll attempt. Offline device
  sources return `offline`; neither advances its source cursor.
* `clock_skew` is emitted only when a newly committed source timestamp leads the
  collection time by more than ten minutes. Historical timestamps and replays
  do not produce skew events.
* The sync ledger now reports `classified` and `new_unique`; observation runs
  separate created, updated and duplicate observations, and record global
  evidence-ID replays with their contributing source IDs.
* `python run.py source coverage` exposes transport status, successful pull,
  content freshness and completeness separately.

