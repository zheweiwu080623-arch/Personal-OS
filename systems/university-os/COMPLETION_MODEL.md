# COMPLETION_MODEL —— 完成判据与评估

> 构建指令 §4 / §5：**证据不等于完成。** 任务状态要变，必须过完成判据。

```
Evidence + Completion Criteria → Task Evaluator → DONE / PARTIAL / BLOCKED / UNKNOWN
```

## 1 · 判据长什么样

判据挂在任务上（`task.completion_criteria`），不另存一份真相：

```json
{
  "id": "crit_1a2b3c",
  "kind": "file_exists",
  "description": "README 存在",
  "event": "file_exists",
  "params": {"path__endswith": "README.md"},
  "subject": "",
  "min_confidence": "MEDIUM",
  "required": true
}
```

```bash
python run.py criteria set <task_id> --spec '[
  {"kind":"file_exists","params":{"path__endswith":"README.md"}},
  {"kind":"sections_present","params":{"sections__icontains":"install"}},
  {"kind":"tests_passed"},
  {"kind":"commit_exists"}]'
python run.py criteria show <task_id>
```

## 2 · 判据种类

| kind | 期望的事件 | 说明 |
| --- | --- | --- |
| `file_exists` | `file_exists` | 文件在 |
| `file_absent` | `file_missing` | 文件不在（例如"必须删掉旧文件"） |
| `tests_passed` | `tests_passed` | 测试通过 |
| `sections_present` | `sections_present` | 必需章节齐全 |
| `commit_exists` | `commit_created` | 有一次提交 |
| `release_published` | `release_published` | 发过版本 |
| `user_confirmation` | `user_confirmed_done` | **必须用户本人确认，且证据要挂在当前任务上** |
| `manual` | （无） | 机器判不了，只能等人 —— 永远返回 UNKNOWN |
| `evidence` | 自定义 `event` | 兜底：直接指定要什么事件 |

## 3 · params 的匹配操作符（显式，不猜）

| 写法 | 含义 |
| --- | --- |
| `{"path": "a/b.md"}` | 完全相等 |
| `{"path__endswith": "README.md"}` | 后缀匹配（**路径跨机器/跨斜杠风格时用这个**） |
| `{"path__contains": "/docs/"}` | 包含（区分大小写） |
| `{"sections__icontains": "install"}` | 包含（忽略大小写） |

### 中性事件默认不算数（`allow_neutral`）

「文件被改过」「日历上有课」「收到一封邮件」这类**中性事件**（family = 0）
默认**不能**满足任何判据，**哪怕判据点名了它**。要用它们做依据，必须显式写：

```json
{"kind": "evidence", "event": "calendar_event", "allow_neutral": true}
```

理由：否则"日历上有课"就能把"去上课"判成完成 —— 那是把**发生了一件事**偷换成
**你完成了这件事**（构建指令 §4/§5 明确禁止）。

不做隐式归一化（例如不自动把绝对路径和相对路径视为相同）：
**"为什么算完成"必须说得清**，而隐式匹配说不清。所以判定失败时理由会写"只有中性证据"或"没有达到要求的证据"。

## 4 · 单个判据的四种判定

| 判定 | 何时 |
| --- | --- |
| `SATISFIED` | 有方向为 +1 的证据（或判据点名的事件出现），且置信度 ≥ `min_confidence` |
| `UNSATISFIED` | 有方向为 −1 的反向证据（例如 `tests_failed` / `file_missing`） |
| `CONFLICTED` | 相关证据置信度是 `CONFLICTED`（同一件事两种相反说法） |
| `UNKNOWN` | 没有达到要求的证据；只有中性证据（如 `file_modified`）时也是 UNKNOWN |

## 5 · 整体结论（构建指令 §5 的四档）

按顺序判定：

| 优先级 | 条件 | 结论 | 含义 |
| --- | --- | --- | --- |
| 1 | 没有声明判据 | `UNKNOWN` | 系统不替任务下结论 |
| 2 | 任一必需判据是 `CONFLICTED` | `UNKNOWN` | 有矛盾证据 → 交给人裁决，机器不选边 |
| 3 | 任一必需判据是 `UNSATISFIED` | `BLOCKED` | 有证据明确否定 → 现在不算完成 |
| 4 | 全部必需判据 `SATISFIED` | `DONE` | 完成 |
| 5 | 部分必需判据 `SATISFIED` | `PARTIAL` | 部分完成 |
| 6 | 其余（都还是 UNKNOWN） | `UNKNOWN` | 现在无法判断 |

## 6 · 两个刻意设计

### 6.1 "README 被改过"不算完成

`file_modified` 的方向是 **中性（0）**。所以：

* 判据是 `file_exists` → 它就是"相关但不算数"的证据，理由会写成
  「只有中性证据（file_modified）—— 中性证据不构成完成依据」；
* 除非判据**明确点名** `{"event": "file_modified"}` —— 那时它才算数。

测试：`test_file_modified_alone_is_not_completion`。

### 6.2 结论置信度取"最弱环节"

一条结论由多条证据撑起来时，`weakest()` 取最低的那一档。例如四步判据里
文件证据是 MEDIUM、提交是 HIGH、测试是 HIGH、还有一条用户确认是 CONFIRMED，
那么结论置信度是 **MEDIUM**（不是 HIGH、更不是 CONFIRMED）。

理由：**结论的强度不能超过它最弱的那条证据。**

### 6.3 完成策略与完成权威

受支持的策略只有两种：

| 策略 | 完成条件 | 完成权威 |
| --- | --- | --- |
| `evidence_only` | 全部必需判据都由合格证据满足 | `machine_verified` |
| `evidence_and_user` | 全部必需证据判据满足，**并且**有一条挂在当前任务上的用户确认 | `machine_and_user` |

`evidence_and_user` 不要求契约里额外写 `user_confirmation` 判据：策略会自动把
“你本人明确确认完成（任务关联）”作为一条隐含的必需判据参与评估。反过来，
`evidence_only` 不会因为存在一句“做完了”就完成；用户确认只有在契约**显式**
把它列为判据时才参与，且此时完成权威仍是 `machine_verified`（策略只要求证据）。

用户确认必须同时满足：

* `source_type = USER`（Agent / 文件系统等来源即使冒用事件名也不算）；
* `event = user_confirmed_done`；
* `related_task` 精确等于当前任务引用；
* 证据仍为 `ACTIVE`，并达到判据的置信度门槛。

`user_confirmation_only` **已退出支持集**：它过去能被写入，却没有判定路径。
新的契约写入会直接拒绝；旧数据若仍带这个值，评估结果是 `UNKNOWN` 并明确写出
“策略已不受支持”，不会静默套用 `evidence_and_user` 或别的策略。

输出字段的含义：

| 字段 | 含义 |
| --- | --- |
| `completion_authority` | 完成所必需的权威：`machine_verified` / `machine_and_user`；未完成时为 `null` |
| `machine_checked` | 评估器是否真的逐条评估了适用判据（包括隐含的用户确认要求） |
| `evidence_ids` | 真正支撑判据结论的证据；`evidence_and_user` 完成时包含那条用户确认 |
| `claim` | 用户声明本身（文本、证据 id、`machine_verified=false`）；它可以在证据不足时被保留，但不冒充完成依据 |
| `confidence` | 支撑证据的最弱环节 |

自由文本 **不再**是 `supervision.verdict()` 的输入。用户话语必须先经过
`focus checkin` 的分类，并在给出显式 `--task` 时落成任务关联证据；分类本身只产生
声明或观察，不直接修改任务状态。

check-in 分类器采用保守的确定性规则，疑问、不确定、接近完成、部分完成、否定和
阶段性收尾都不算肯定完成。例如 `做完了吗`、`是不是做完了`、`应该做完了`、
`差不多做完了`、`almost done`、`nearly finished`、`not quite done`、`never done`、
`90% done`、`can't say it's done`、`done for now` 都不会产生完成声明；单独的
`done`、`finished`、`completed` 也不够。只有 `做完了`、`已经完成`、`全部完成`、
`task complete` 这类显式肯定句式才会进入 `COMPLETION` 分类。即使如此，也必须有
显式任务引用才会落成 `user_confirmed_done` 证据；其余说法只落 `user_checkin`，
不带完成权威，也不会改变任务状态。分类器不调用模型、网络或外部依赖。

## 7 · 应用：状态怎么变

```bash
python run.py task evaluate <task_id>            # 只看结论（只读）
python run.py task evaluate <task_id> --apply    # 把结论写回任务状态
python run.py task why <task_id>                 # 人类可读的"为什么"
python run.py evidence why <task_id>             # 同上（别名）
```

`--apply` 会写三个字段，让日后能复盘：

```json
{
  "status": "done",
  "status_source": "completion-evaluator",
  "status_evidence": ["ev_a1", "ev_b2", "ev_c3", "ev_d4"],
  "status_reason": "全部必需判据都有达标的证据支撑"
}
```

**默认不自动应用**：同步与评估都不会自己改状态（测试
`test_1_task_completion_with_full_evidence` 断言评估后任务仍是 `open`，只有显式 apply 才变 `done`）。

## 8 · 它能回答的问题（构建指令 §15）

```
$ python run.py task why task_ab12

# 为什么这个任务是这样的状态：把 Pigeon README 整理完（演示任务）

**结论：DONE** —— 全部必需判据都有达标的证据支撑
（任务当前记录状态：open）

## 判据
- ✅ README 存在  → SATISFIED（最低置信度要求 MEDIUM）
    满足：file_exists（置信度 MEDIUM，来源 fs:project-readme）
- ✅ 必需章节齐全  → SATISFIED（最低置信度要求 MEDIUM）
    满足：sections_present（置信度 MEDIUM，来源 ci:synthetic）
- ✅ 测试通过  → SATISFIED（最低置信度要求 MEDIUM）
    满足：tests_passed（置信度 HIGH，来源 ci:synthetic）
- ✅ 存在一次提交  → SATISFIED（最低置信度要求 MEDIUM）
    满足：commit_created（置信度 HIGH，来源 git:demo）

## 用到的证据
- [2026-10-12T00:14:52+00:00] FILESYSTEM/fs:project-readme · file_exists · 置信度 MEDIUM
- [2026-10-12T00:54:03+00:00] AGENT/ci:synthetic · tests_passed · 置信度 HIGH
- [2026-10-12T01:00:00+08:00] GIT/git:demo · commit_created · 置信度 HIGH

## 汇总
- 来源：ci:synthetic, fs:project-readme, git:demo
- 结论置信度（取最弱环节）：MEDIUM
- 冲突：无
```

而不是回答"因为数据库里写着 DONE"。

## 9 · Read-only completion interface (2026-11-02)

Tool: `uos.task.completion` with `{ "task_id": "..." }`.

It never mutates the task. Every result includes:

* `task_id` and `status` (`DONE`, `PARTIAL`, `BLOCKED`, `UNKNOWN`);
* `evidence_refs`, `evidence`, and `observation_time`;
* `status_change_reason`, `confidence`, and explicit `uncertainty`;
* `source_freshness` and recorded `transition_history`;
* `proposed_transition.applied=false`.

No criteria or no qualifying evidence produces `UNKNOWN`. Notification,
observation candidates, task-status text and agent self-report never satisfy
completion by themselves.

