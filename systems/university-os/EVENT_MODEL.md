# EVENT_MODEL —— 事件模型

> 构建指令 §9：**Event Log 是事实发生历史。不要直接修改历史事件。**

## 1 · 事件与证据的分工

| | Evidence（证据） | Event（事件） |
| --- | --- | --- |
| 是什么 | 一条观察 | "某来源在某个时刻发生了一件事"的历史条目 |
| 会变吗 | **会** —— 置信度会被改成 CONFLICTED，状态会被标 SUPERSEDED / STALE | **不会** —— 只追加 |
| 为什么 | 因为人会重新判断 | 因为"当时确实拉到了这条数据"这件事不该被后来的判断改写 |
| 关系 | — | 事件可以带 `evidence_id` 指回证据 |

一句话：**证据是可评估的，历史是不可改写的。**

## 2 · 记录格式

```json
{
  "id": "evt_3f9c1a2b",
  "timestamp": "2026-10-11T17:48:15+08:00",
  "recorded_at": "2026-10-12T01:04:52+00:00",
  "source": "git:cairn",
  "event_type": "evidence:commit_created",
  "payload": {"subject": "v1.2.0 发版准备：…", "confidence": "HIGH", "status": "ACTIVE"},
  "evidence_id": "ev_9c2b1f"
}
```

| 字段 | 说明 |
| --- | --- |
| `timestamp` | 事情发生的时间（来自来源，因此可能不在本机时钟/时区上） |
| `recorded_at` | 我们**记录**它的时间 —— 两者故意分开，才能事后发现时钟偏差 |
| `source` | 来源 id；系统自身动作写 `system` |
| `event_type` | 见 §3 |
| `payload` | 该事件类型的细节 |
| `evidence_id` | 关联的证据（如果有） |

存储：`personal/events/events.jsonl`（一行一条，只追加）。

## 3 · 事件类型

| 类别 | event_type | 何时写 |
| --- | --- | --- |
| 拉到证据 | `evidence:<event>` | 每条新证据入库时（`evidence:commit_created` …） |
| 一轮同步 | `sync_run` | 每次 `sync run` 结束（带各来源计数与整体结果） |
| 来源异常 | `source_unavailable` / `source_not_registered` / `source_denied` / `source_error` | 拉不到、没注册、被停用、适配器报错 |
| 设备 | `source_skipped_device_offline` / `device_status_changed` | 设备离线跳过 / 在线状态变化 |
| 时钟 | `clock_skew` | 来源时间与本机相差超过 10 分钟 |
| 权限 | `permission_denied` | 读取被系统拒绝 |

## 4 · 只追加怎么保证

`EventLog` 只暴露 `append()`、`all()`、`tail()`、`since()`、`stats()`、`replay()`、`export()`。

**没有 `update`，也没有 `delete`。** 测试 `test_event_log_is_append_only` 直接断言这两个方法不存在。
要"撤销"一条错误事件，办法是**再写一条相反的事件** —— 与真实世界记账的规矩一致。

## 5 · replay：从历史重算"我们曾经观察到什么"

```bash
python run.py event replay
```

```json
{
  "event_count": 14,
  "evidence_ids": ["ev_…", "ev_…"],
  "by_source": {"git:cairn": 8, "fs:uos": 1, "system": 2},
  "by_type": {"evidence:commit_created": 8, "sync_run": 2},
  "last_seen_by_source": {"git:cairn": "2026-10-11T17:48:15+08:00"},
  "replayed_at": "2026-10-12T01:04:52+00:00"
}
```

replay 是**只读**的：产出"派生事实"，不写新事件。用途见 §6。

## 6 · 状态可以从事件重算（构建指令 §10）

```
Events + Context + Tasks + Projects + Evidence → State Rebuild
```

```bash
python run.py state verify    # 磁盘状态 vs 重新推导：ok / 不一致字段列表
python run.py state repair    # 不一致 → 按推导结果覆盖
python run.py state rebuild   # 重建并把 event_replay 摘要挂进状态
```

实测（见 `demo/evidence-state-rebuild.md`）：故意把状态写坏后
`verify.ok = false`（列出 `semester` / `active_goals`）→ `repair` → `verify.ok = true`。

**这就是"事件是真相、状态是视图"的实际含义**：状态文件损坏不会丢事实。

## 7 · 时间纪律

* 存储一律 UTC（`now_iso()`）；"今天是几号"这种人看的判断用本地时区（UTC+8，`today_local()`）。
* 排序、取代、过期判断都用**证据自己的时间戳**，不用 `recorded_at`。
* 来源时间比本机快/慢超过 10 分钟 → 记 `clock_skew`，而不是偷偷"修正"它。

