# PERSONAL_OS_MODULE_CONTRACT —— Personal OS 模块契约

> 时间：2026-10-13 ｜ 对应：**Phase 12 — Personal OS Modular System Integration**
> 一句话：**把 Cairn / University OS / Pigeon 正式当成同一个 Personal OS 的三个模块来定义契约，
> 但今天不合仓、不并库、不重写接口。**

本文件是**契约**，不是计划书：每条都指向真实文件或真实命令；不确定的地方写 UNKNOWN，
不写"应该能"。

---

## 1 · 四个部件的职责边界

| 部件 | 一句话职责 | 它**拥有**什么 | 它**不拥有**什么 |
| --- | --- | --- | --- |
| **Cairn** | 交互与信息入口 + **唯一定时调度** | UI、信息源接入、实际任务与日历、通知、报告展示 | 不做状态评估、不保存证据、不做权限判定 |
| **University OS** | 个人状态与证据核心 | Personal Context / Goals / Memory、任务完成条件与评估、Evidence / Event / State、Workflow Runs、Agent Sessions、权限与审计 | 不拥有"实际任务"本身（那是 Cairn 的）、不自己造计时器、**不是 Agent** |
| **Pigeon** | 通信与受控远程执行 | 邮件指令通道、远程执行、执行回执 | 不保存个人状态（不是第二份数据库） |
| **Agent Runtime** | 可替换的推理与编排能力（当前 = Codex + DeepSeek） | 分析、规划、草稿、工具选择 | **不是事实的权威**：它说的话进 Evidence 时置信度最高只能到 LOW |

**代码仓库：暂时保持三个独立仓库。** 理由：接口还在演进，独立开发/测试/发布更容易避免连锁故障；
等到"版本不兼容/必须反复切目录/部署繁琐"真的成为日常痛点，再考虑模块化 monorepo。

## 2 · 数据权威（字段级）

沿用并强化 `PERSONAL_OS_DATA_CONTRACT.md` 的结论；下表是它的"谁说了算"速查版。

| 数据 | 权威 | 其他模块怎么用 |
| --- | --- | --- |
| 实际任务、日历安排、课程表 | **Cairn** | UOS 只读 + 保存评估与关联 ID；**不复制任务** |
| 任务的完成条件、完成判定 | **UOS**（依据原始证据） | Cairn 展示结论；要改 Cairn 任务状态必须走批准 |
| Personal Context / 长期目标 / 约束 | **UOS** | Cairn 只展示摘要 |
| 证据、事件、状态重建 | **UOS** | 其它模块只提供"原始事实"，不直接改 State |
| 数据源收集与信息展示 | Cairn / 各原始来源 | UOS 接收**规范化后的证据** |
| 邮件与远程执行结果 | **Pigeon**（或对应执行来源） | UOS 记录回执证据；Cairn 展示 |
| Agent 推理结果与回复草稿 | Agent Runtime | UOS 存档（置信度受限）；Cairn 展示 + 提供编辑入口 |
| 审批与审计 | **UOS** | Cairn 提供操作入口，但**不绕过**权限检查 |

### 跨项目引用格式（**不许复制两份**）

```
ext:<system>:<kind>:<id>        例：ext:cairn:task:541ef5a7-81c5-4a4f-8ffe-82cfe3c8661e
```

Cairn 的任务 id 是真的（`/api/state` 实测 198/198 带 uuid），所以**不需要**退化成标题哈希。

## 3 · 接口清单（谁调谁、怎么做、失败怎么办）

| 调用 | 通道 | 方向 | 失败时的行为 |
| --- | --- | --- | --- |
| Cairn → UOS | `python run.py workflow run <名字> [--scheduled-at]`（子进程，幂等键 = `<wf>@<整点档>`） | 触发 | UOS 返回非 0 → Cairn 记 job 失败；**不重试成"成功"** |
| Cairn → UOS（读） | 白名单只读 Adapter：`data/capabilities/uos.read.mjs`（固定可执行文件 + 参数数组，无 shell 拼接，有超时与 schema 校验） | 读 | OS 不可用 → Cairn 显示"数据不可用"，原有功能照常 |
| UOS → Cairn（读） | `CairnAdapter`：`/api/health`、`/api/state`、`/api/mcp/*` | 读 | 如实标 `unavailable`，**不等于"没有任务"** |
| UOS → Pigeon | `PigeonAdapter`：`status` / `budget` / `doctor`；发信只出计划（RED，桩） | 读 + 计划 | 桩住：只回"本来会发什么" |
| Agent → UOS | `uos.*` 工具（21 个，统一信封 + 每次进审计）或 CLI JSON | 读 + 受限写 | 写必须过 PermissionGate；非法迁移也留审计 |
| Agent → Cairn | 只读 Adapter（同上）；**写回暂无**（见 §6） | 读 | —— |

## 4 · 统一运行记录与事件格式

* **Workflow Run**（`uos.workflow_run.v1`，17 字段）：`job_id / workflow_name / scheduled_at /
  started_at / finished_at / input_snapshot / sources_checked / data_freshness / agent_runtime /
  tools_called / actions_proposed / evidence_created / report_path / status / error / retry_count /
  approval_state`。**只追加**：开始写一条、结束补一条，历史都在。
* **Event Log**：`timestamp / source / event_type / payload / evidence_id`，**只追加、不修改历史**；
  `state rebuild` 可以从事件重算 Current State。
* **Evidence**：`source / source_type / timestamp / subject / event / data / confidence / status /
  related_* / provenance`；置信度五档（CONFIRMED / HIGH / MEDIUM / LOW / CONFLICTED）。
  Agent 自述固定 **LOW**。

## 5 · 权限矩阵（谁能做什么）

| 动作 | 档位 | 谁批准 | 现状 |
| --- | --- | --- | --- |
| 读上下文 / 证据 / 报告 | GREEN | 自动 | 已通 |
| 写 UOS 自己的账（证据、会话、运行记录） | GREEN | 自动 | 已通 |
| 改任务完成状态、加任务 | YELLOW | 逐次确认 | UOS 侧已实现（Cairn 写回未接） |
| 建/改 Apple Music 歌单、下载资源 | RED（或**常设授权**） | 人（一次一用）或常设授权（有范围/上限/可撤销） | 已通（2026-10-13 实测建歌单成功） |
| 发邮件 / 对外发布 / 远程执行 / 删除 / 付款 | RED | 逐次人工 | Pigeon 发送仍是桩，只出草稿 |

**常设授权**（`grants.py`）是"自动"与"RED 必须人确认"之间的桥：人写一次，
有范围、有每周上限、会过期、可随时撤销；超限或过期 → **自动退回"等你批"**。

## 6 · 错误与降级语义（**最重要的一条**）

1. **不可用 ≠ 没有**：来源不可达时一律标 `unavailable` / UNKNOWN，并写明"这不等于没有"。
2. **不伪造成功**：缺凭据 / 缺客户端 / 没联网 → 返回 `need_*` + 下一步怎么做，**不用看似正常的报告冒充运行成功**。
3. **成本三态**：`ok` / `over_limit`（建议可给、动作不执行）/ `unavailable`（**保守拒绝执行**）。
4. **失败留痕**：失败也写进运行记录 + 审计 + 证据（`*_failed` 事件）。
5. **只追加**：事件、审计、运行记录都不改历史。

## 7 · 验收场景（整合成功了没有，看这个）

> **07:00 · Cairn 触发晨间工作流**
> 1. 读睡眠（UOS 记录）、日历与任务（Cairn）、真实进度证据（文件/Git/专注）
> 2. UOS 提供个人状态，Agent 生成"今天怎么安排"的建议
> 3. 权限层检查哪些建议可以自动执行（当前：**全部只能建议**，写回未接）
> 4. Cairn 显示晨报、调整理由、待确认事项
> 5. 运行结果 / 证据 / 失败状态被记录，晚间复盘能读到

**判定标准不是"三边都能启动"，而是这条链路能跑完并且诚实**：
如果**没有睡眠数据**、**Agent 没被成功调用**、或 **UOS 不可用**，
整条流程必须如实显示失败或 UNKNOWN，**不能生成一份看起来正常的晨报就宣称成功**。

## 8 · 已验证 / 未验证（照实写）

**已验证（有实测证据）**

* UOS 全量测试 **502/502**，且**与宿主环境解耦**：qBittorrent 开着 / 关着 / 连 Codex 会话日志都没有，
  三次结果完全一致（2026-10-13 实测）。
* UOS 的 8 个工作流都能真跑（`workflow list` 的"还没做"一节已空），运行记录/证据/审计齐全。
* Apple Music integration was exercised with synthetic clients only; account-store, playlist and song counts are not distributed.
* Cairn 的只读 Adapter 与今日页卡片（Phase 10A）已装；UOS 不可用时会降级。

**未验证 / 未接通（照实说）**

* **Cairn 每天自动触发 UOS**：还没接（这是当前最大功能性缺口，见 §9）。
* **真实 Agent Runtime（DeepSeek）参与定时推理**：未接（`llm.py` 默认关）。
* **Cairn 里的真实浏览器交互验收**：未做（只验过数据契约与降级逻辑）。
* **Pigeon 真发信**：仍是桩（只出草稿）。
* **葡萄的真实抓取**：需要你在浏览器里把页面交给桥（这一步无法自动化）。
* **bgm.tv 域名在本机解析不了**（2026-10-13 实测），Bangumi 官方 API 等网络恢复。
* **审阅包里没有 Cairn / Pigeon 的完整源码仓库**，所以"真实 Cairn 页面与 Pigeon 生产执行"
  这两句**不能凭这份包下结论**。

## 9 · 下一步（按依赖排序，来自 Phase 11）

1. **✅ 可靠性与状态统一**（本轮已做）：测试与环境解耦；状态报告与实现对账（新增一条测试
   直接读 `WORKFLOW_RUNNER_REPORT.md` 与 `workflow list` 比对，数字漂移就会红）。
2. **打通一条真实的每日闭环**：先只让 Cairn 每天自动跑一次 `morning_review`
   —— 形成运行记录 + 报告 + Cairn 页面结果；**暂不同时开放写回、发邮件、下载**。
3. **接入真实 Agent**（Codex + DeepSeek 作为可替换推理后端），并明确"模型不可用时如何降级"。
4. **进入真实使用期（2–4 周）**：用真实数据验证睡眠 / 学习 / 专注 / 机会 / 推荐，
   再决定是否开放 Cairn 日程写回、更多自动通知与媒体操作。
