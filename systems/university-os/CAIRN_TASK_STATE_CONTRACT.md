# Cairn ← University OS：任务状态的最小接口契约（2026-10-16）

> 这一页只写**接口**，不写 Cairn 前端怎么显示。按 Goal 的要求：
> UOS 不替 Cairn 写前端逻辑，只把权威状态摆出来。

## 一、Cairn 需要消费什么

每个任务一行，四个状态之一 + 能自证的解释：

```json
{
  "ref": "ext:cairn:task:42b2b604-9209-4053-a2bf-0d6f88399d43",
  "state": "DONE",
  "verdict": "COMPLETED",
  "why": "全部必需判据都有达标的证据支撑（策略：只看证据）",
  "confidence": "HIGH",
  "machine_checked": true,
  "completion_authority": "machine_verified",
  "claim": null,
  "criteria": [
    { "id": "crit_xxx", "description": "决策日志模块存在", "judgement": "SATISFIED",
      "evidence": ["ev_2e044de5d546"] }
  ],
  "evidence_ids": ["ev_2e044de5d546", "ev_0f80efcfaab0", "ev_76e3295fc9e1"],
  "missing": [],
  "evaluated_at": "2026-10-16T23:20:00+08:00"
}
```

* **`state` 只有四个值**：`DONE` / `PARTIAL` / `BLOCKED` / `UNKNOWN`。
* **`ref` 就是任务身份**：`ext:cairn:task:<Cairn 的 uuid>`（取自 `/api/state`，是数据库真 id）。
  Cairn 用它 join，**不要按标题匹配**。
* `verdict` 是 UOS 内部五档（多一个 `NO_VERIFIABLE_PROGRESS`），对外**已经折算进 `state`**：
  内部"有契约但窗口内没有能对上的证据"对外是 `UNKNOWN` —— 那等于"不知道做没做"，
  说成 `PARTIAL` 就是替用户下结论。
* `completion_authority` 说明这个结论需要哪种权威：`machine_verified`（`evidence_only`：
  契约判据 + 合格证据）、`machine_and_user`（`evidence_and_user`：证据判据 + 任务关联的
  用户确认）或 `null`（还没有完成结论）。**不要只看 `state=DONE`**。
* `claim` 保存用户声明本身，例如
  `{"source":"user_confirmed_done","text":"做完了","evidence_id":"ev_x","machine_verified":false}`。
  声明可以在证据不足时继续存在，但不会把 `state` 抬成 `DONE`，也不会单独设置
  `completion_authority`。
* `machine_checked=true` 表示评估器真的逐条评估了适用判据；它不等于
  `machine_verified`。`evidence_and_user` 完成时两者必须同时成立，权威仍是
  `machine_and_user`。
* 每个非 UNKNOWN 的结论都带 `criteria`（哪条判据被什么证据满足/否定）与 `evidence_ids`，
  可以一路点到证据本身（`run.py evidence show <id>`）。`evidence_and_user` 完成时，
  `evidence_ids` 必须包含那条用户确认。

自由文本 check-in 不直接进入任务状态。用户要在专注复盘里显式给出
`--task ext:cairn:task:<uuid>` 并说“做完了”，系统才会写一条
`USER / user_confirmed_done / related_task=<uuid>` 证据；任务状态仍由 Cairn 和授权命令拥有。
`machine_checked`、`completion_authority` 与 `evidence_ids` 的口径由 UOS
`COMPLETION_MODEL.md` 统一定义。

## 二、怎么取

今天已有的出口（**只读**）：

```bash
python run.py supervise --json     # rows[].ref / state / why / confidence / completion_authority / criteria / evidence_ids / missing
```

它顺带给出 `task_source`（Cairn 可用与否、任务条数、id 依据）与 `unknowns`
（例如"Cairn 不可用：任务情况未知"）—— Cairn 侧显示时**把 unknowns 一起显示**，
不要把它当成"没有任务"。

## 三、Cairn 侧**不需要**做的

* 不需要照抄任何判定逻辑（判据、证据、置信度都在 UOS）；
* 不需要新字段以外的改动：若要在界面上标状态，最小改动是给任务行加一个 `state` 徽标；
* 不要因为页面上没显示就认为任务没完成 —— 权威状态在上面这份 JSON 里。

## 四、现在还没有的（如实记下）

* **契约覆盖率仍然接近 0**：没有 `contract set` 的任务只能是 `UNKNOWN`（设计如此）。
  现在用 `run.py supervise` 给出的草案（文本 + `--done/--evidence` 示例命令）来补，一条大约 10 秒；
* **可判判据需要人写**：Agent 只能起草（`upsert_draft`），`set` 只接受 `by="user"`；
* **`user_confirmation_only` 已不支持**：新写入会被拒绝；旧值评估为 `UNKNOWN` 并明确标注；
* Cairn 侧目前还没有消费这个 `state`（本轮不改前端）。
