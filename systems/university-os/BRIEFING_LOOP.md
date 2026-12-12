# Briefing and Observation-to-Action Loop

> 实现日期：2026-10-27。范围仅限 University OS；Cairn 与 Pigeon 的行为未改动。

## 1. 所有权

* **任务权威**仍是 Cairn（外部任务）或 University OS 本地任务，不复制成第二任务库。
* **事实来源**仍是 Evidence。Observation、Attention 和 Briefing 都是带引用的派生视图。
* **Briefing** 是 University OS 自己的派生对象，存放在
  `personal/store/briefings.json`，不拥有任务、通知或证据。
* **执行事实**只来自 `execution_receipt` 证据。排序、去重、建议和生成报告不会被写成“用户任务已完成”。
* **完成结论**仍由任务完成契约与 `TaskEvaluator` 决定。文件变化、Canvas 状态或简报生成都不能绕过它。

## 2. 实际链路

```text
registered source
  → polling/source adapter
  → evidence
  → normalized observation
  → canonical dedup / task relation
  → decision or proposal
  → approved execution
  → receipt evidence
  → briefing / attention update
```

两种触发共用同一链路：

* observation daemon 每 900 秒做一次 bounded polling；
* 同一 daemon 在每个轮询检查 07:00 早报和 21:00 晚报是否到期。

当前**不是**常驻文件事件 watcher。API 与 daemon 状态都明确返回
`trigger_mode=polling`、`interval_sec`、`last_success_at` 和 `next_run_at`。

## 3. 简报契约

`uos.briefing.v1` 必含：

`briefing_id`、`kind`、`target_date`、`generated_at`、`status`、`summary`、
`top_items`、`changes`、`actions_actually_executed`、`risks`、
`recommendations`、`pending_user_decisions`、`source_refs`、`evidence_refs`、
`generation_run_id`。

状态为 `READY / PARTIAL / STALE / FAILED / NOT_GENERATED`。没有记录时返回
`NOT_GENERATED`；当天生成失败时返回最新 `FAILED`，不会静默展示旧内容。

最多突出 3 项。每项带 `why`、`next_step`、`task_ref`/`source_ref` 和可用的
`evidence_refs`。晚报额外提供 `completion_states`，区分：
`MACHINE_VERIFIED`、`USER_CONFIRMED`、`STATUS_ONLY`、`IN_PROGRESS`、
`NOT_COMPLETED`、`UNKNOWN`。

## 4. 调度与幂等

默认配置（无需配置文件）：

```json
{"enabled": true, "morning": "07:00", "evening": "21:00"}
```

可放在 `personal/store/briefing_schedule.json` 覆盖。同日同类型使用 workflow runner
的幂等键；已经成功或跳过的时段不会重复生成。失败自动最多尝试两次，之后保持失败状态，
可手动重试。

只 catch-up 当天已到期的时段，不回填很多天历史。

## 5. 查询与调试

```powershell
# 查询今天的真实产物
python run.py briefing show MORNING --json
python run.py briefing show EVENING --json

# 手动调试生成（本地派生数据，不发信、不提交作业、不改外部日历）
python run.py briefing generate MORNING
python run.py briefing generate EVENING

# 调度状态、实际轮询间隔和下一次时间
python run.py briefing status --json
python run.py observe daemon status --json

# 统一的机器接口
python run.py api uos.briefing.get --payload '{"kind":"MORNING"}'
python run.py api uos.observation.runs --payload '{"limit":5}'
```

## 6. 观察运行记录

`personal/store/observation_runs.jsonl` 是只追加账本。新记录包含：

`run_id`、`source_id`、`started_at`、`finished_at`、`trigger_type`、`status`、
`errors`、`items_seen`、`items_changed`、`items_deduplicated`、
`candidates_created`、`actions_proposed`、`actions_executed`、
`actions_requiring_approval`、`last_success_at`、`next_run_at`。

运行状态为 `RUNNING / SUCCESS / PARTIAL / FAILED / BLOCKED`。阶段计数在
`stages` 中明确分开：`OBSERVED / DEDUPLICATED / PROPOSED / WAITING_APPROVAL /
EXECUTED / VERIFIED`。

旧记录缺失的字段在读取时标为 `legacy_unknown` 或从旧计数归一化，不改写历史文件。

## 7. Canvas 与文件语义

* Canvas canonical key 为 `canvas:<course_id>-<assignment_id>`。`unsubmitted → submitted`
  更新同一观察并追加证据，不新建第二个事项。
* 文件 canonical key 为 `filesystem:<normalized path>`。创建、修改、移动、删除都产生幂等证据。
* Canvas 状态更新只更新来源关注状态；本地文件出现/修改只证明“产生了文件”。
  两者都不会直接产生任务 DONE。

## 8. 开源项目边界

| 项目 | 结论 | 本实现采用的边界 |
| --- | --- | --- |
| ActivityWatch | BORROW PATTERN | 采用来源隔离和事件/观察分层；不引入全局键鼠、屏幕或聊天采集 |
| watchdog | DEFER | 当前 bounded polling 已覆盖验收；未安装新依赖。若采用需单独确认版本、许可证、成本和移除方案 |
| Super Productivity | BORROW PATTERN | 保留计划/实际/执行回执分离；不复制任务引擎 |
| LangGraph | BORROW PATTERN | 采用 checkpoint、approval、resume 的状态思想；现有 workflow run、session、permission gate 已承担该层，不替换 runtime |
| Prefect | DEFER / BORROW PATTERN | 借鉴 run state、retry、history；继续使用小型本地 daemon，不引入 Prefect Server |

本轮**没有新增第三方运行时依赖**。

## 9. 已知边界

* 文件变化目前通过轮询快照对账，不能宣传为实时。
* `email:export` 在当前机器不可用；简报状态因此为 `PARTIAL`，而不是“无变化”。
* 不发送消息、不提交作业、不改外部日历、不删除原始文件。
* 某一来源 unavailable 时，保留旧 cursor，下一次成功后再安全续跑。

## 10. 2026-11-02 reliability repairs

* Briefing context starts at the local day boundary, or at an earlier same-day
  morning briefing for the evening edition. It no longer starts at the latest
  15-minute observation run.
* Open actionable observations are appended independently of the change window,
  so an already-stored Canvas assignment is not omitted later in the day.
* Isolated workflow output now carries `actions_proposed` back to the parent
  workflow ledger.
* Canvas deadline candidates retain `possible_deadline`. Explicit task/canonical
  identity keeps that deadline when a Canvas observation and mapped task
  describe the same item.
* Briefing merging prefers explicit `task_ref` or canonical ID and only then a
  normalized title. Canvas display titles come from `data.title`, so the
  adapter's internal subject prefix cannot create a duplicate top item.
* The daemon observes due sources before generating a due briefing, so the
  briefing sees the same tick's fresh evidence.
