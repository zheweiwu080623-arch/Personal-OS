# 多设备验收演练（Phase 6）

这是一次**模拟**：设备侧只看 `personal/inbox/devices/<device>.jsonl`，
系统侧只走同步引擎。所有断言都写在 `tests/test_multi_device.py` 里（22 项）。

## 0 · 设备与权限范围

```
- device:pc  [PC]  online  最后出现：0 分钟前
    通道：notes, task_inbox, reading_notes, documents, task_state　（可远程执行、可接收）
    能力：—　身份：已签发令牌
- device:tablet  [TABLET]  online  最后出现：0 分钟前
    通道：notes, task_inbox, reading_notes　（可接收）
    能力：—　身份：已签发令牌
- device:phone  [PHONE]  online  最后出现：0 分钟前
    通道：task_inbox, notes, calendar　（可接收）
    能力：—　身份：已签发令牌
```
（演练任务：`task_700438e7a2eb`）

## 1 · PC 完成 Task

- 同步：ok —— 拉取 1：新增 1（重复 0、被取代 0、冲突 0）；已确认消费：device:pc 1
- 产生证据：`task_checked`（family=1，置信度 MEDIUM）→ 任务状态仍然是 `open`（证据不自动改状态）

## 2 · Tablet 添加 Note

- 同步：ok —— 拉取 1：新增 1（重复 0、被取代 0、冲突 0）；已确认消费：device:tablet 1
- 证据：`note_created` → subject=`note:冰菓 第 3 章阅读笔记`

## 3 · Phone 创建 Event

- 同步：ok —— 拉取 1：新增 1（重复 0、被取代 0、冲突 0）；已确认消费：device:phone 1
- 证据：`event_created`（family=0，中性的 —— 建了日程 ≠ 去了）

## 4 · Tablet 离线

- 同步：**offline** —— 设备 device:tablet 现在离线（太久没有心跳）—— 跳过，等它回来再拉
- 队列里还压着 1 条；一条证据都没产生

## 5 · 重连 → 同步

- 同步：**ok** —— 拉取 2：新增 1（重复 1、被取代 0、冲突 0）；已确认消费：device:tablet 2
- 队列剩余：0 条

## 6 · 重复投递（duplicate）

- 第二次同步：拉取 1：新增 0（重复 1、被取代 0、冲突 0）；已确认消费：device:tablet 1
- 该笔记在证据库里只有 **1** 条

## 7 · 冲突（conflict）：PC 说 pending、平板说 done

```
# 未裁决冲突：1 件事

## task:task_700438e7a2eb（3 条说法）
- [2026-10-12T04:55:40+00:00] device:pc · **task_checked**（state=done）　`ev_cfd3b5c737df`
- [2026-10-12T08:00:00+00:00] device:pc · **task_unchecked**（state=pending）　`ev_a2e8db19451d`
- [2026-10-12T09:00:00+00:00] device:tablet · **task_checked**（state=done）　`ev_aa44101493c4`
  裁决：`python run.py conflict resolve "<subject>" --strategy timestamp|evidence|user [--choose <id>]`
```
- 冲突期间任务状态：`open`（没被静默覆盖）
- 按时间裁决：胜出 `ev_aa44101493c4`（task_checked），被拒 2 条；依据：按时间（最新的一条算数）
- 裁决后未决冲突：**0** 条

## 8 · 权限被拒（permission denied）

- 拒绝理由：device:tablet 的权限范围不含通道「documents」（只允许：notes, task_inbox, reading_notes）
- 被拒的事件**没有**被消费（还能人工处理）：队列 1 条

## 9 · Pigeon 远程执行（不真发信）

- 演练：planned —— 演练：没有发送、没有执行、没有产生证据
- 证据数量没变：8 条

## 10 · 结果回传

- 执行：ok；job=`job_fbf651bcc067`；结果=device:tablet 执行 open_note 完成（模拟）
- 回传的证据：`ev_eb03c2eca1c8` → 结果已作为证据入库；它是否让某个任务算完成，由该任务的判据决定

## 小结 · Canonical State 仍然只在 OS 这一侧

- 设备在状态里只占「设备」一栏：['device:pc/online', 'device:tablet/online', 'device:phone/online']
- 待办任务 1 条：[{'id': 'task_700438e7a2eb', 'title': '[演练] 多设备冲突的那个任务', 'due_at': ''}]
- 证据 9 条；事件 25 条；未决冲突 0 条

```
# 最近 30 天：笔记
共 3 条记录，折叠后 3 条（显示前 3 条）

- · [2026-10-12T04:55:40+00:00] `DEVICE/device:tablet` **note_created** — note:冰菓 第 3 章阅读笔记（置信度 MEDIUM）
- · [2026-10-12T04:55:40+00:00] `DEVICE/device:tablet` **note_created** — note:离线时写的读书笔记（置信度 MEDIUM）
- · [2026-10-12T04:55:40+00:00] `DEVICE/device:tablet` **note_created** — note:会被重复投递的笔记（置信度 MEDIUM）

## 来源分布
- device:tablet: 3

## 来源类型
- DEVICE: 3

## 事件分布
- note_created: 3

## 读这条时间线要注意
- 时间线只由证据与会话拼出来：不含聊天记录、不含记忆推断
- 同一条事实若有多个来源，会分别列出（而不是合并成一句无法追溯的话）
```
