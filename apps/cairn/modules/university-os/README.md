# university-os —— Cairn 里的 University OS 原生仪表盘（Display Layer 2.0）

导航里的独立页面（id = `university-os`），由 `app.js` 的 `mountGadgets('university-os')` 懒加载。
本页回答用户的原话需求：**“University OS 不该只是一个巨大的状态转储”** —— 五段，先看现在，系统健康置底。

## 五段：各看什么、数据从哪来、谁说了算

| 段 | 看什么 | 数据来源（只读） | 权威 |
| --- | --- | --- | --- |
| **01 NOW** 现在要处理什么 | ① University OS 结论 `focus`（≤3 条，why / confidence / basis 可展开 / external_id）② Cairn 投影里的 P0/P1（档位 + 为什么现在 + 原因可展开）③ 待决策（`pending_permissions`）④ 冲突/阻塞。全空时明确说“现在没有需要你处理的事”，并区分“确实没有 / 来源不可用 / 数据过期”。 | `uos.read view=today_summary` + `GET /api/attention` + `uos.read view=health_snapshot` + `status_snapshot` | 结论与权限队列 = University OS；P0/P1 档位与冲突 = Cairn 投影 |
| **02 TODAY** 今天怎么安排 | 今日时间轴（几何由 `window.ScheduleLayout` 计算）、块数/总时长/现在之后剩余工作量、承诺（手动/导入）与系统建议（inferred）分开标注、冲突只显示不移动、无日期任务不进时间轴 | `GET /api/attention` 的 `today.blocks / all_day / conflicts / load / undated_count` | Cairn 日程（University OS 不拥有日历） |
| **03 INBOX** 收件箱活动面 | `inbox.active`（= ACTIVE 条数）/`inbox.total`、生命周期计数（ACTIVE/SCHEDULED/WAITING/RESOLVED/ARCHIVED）、`tiers`（ACTIVE+SCHEDULED 的档位分布）、Top 5（只从 ACTIVE 取，后端 tier→score 排序）+ 每条“为什么在活动面/为什么这个档位”，跳转收件箱页（`switchTab('recommend-notifications')`） | `GET /api/attention` 的 `inbox.counts / tiers / items / active / total` | Cairn 通知表；生命周期是后端按现有字段的**推导** |
| **04 PROJECTS** 进度来自证据 | 项目（真实 open/done、last_update）+ 机会（net 是**估计**、公式、依据）+ 完成判据（`task_supervision` 按 verdict 分组，不重算完成）+ 最近证据（id/来源/时间/置信度/关联/追溯 trace） | `uos.read view=projects_overview` + `task_supervision`（limit 60）+ `evidence_list` | University OS |
| **05 SYSTEM** 数据可信度 | 来源新鲜度（新鲜 / 过期 / 不可用三分）、失败/未结束会话、未知项与未裁决冲突、证据总量、Cairn 连接器状态。**字号更小、对比更弱、置底**，不占主视线 | `uos.read view=health_snapshot` + `status_snapshot` / `today_summary` 的 `unknowns` + `/api/attention` 的 `system` | University OS（Cairn 连接器部分 = Cairn） |

页头固定显示：来源（University OS + Cairn 投影）、生成时间、freshness（含过期/不可用来源数）、缺口数（未知 + 不可用来源），以及“只读 · 不写任何数据”。

## 权威边界（页面自己也写着）

* **University OS** 拥有：长期目标、项目、机会、证据、完成判据（`task_supervision` 的 verdict）、权限队列（`pending_permissions`）。
* **Cairn** 拥有：任务、日程/课程、通知、连接器状态。`/api/attention` 只是这些权威数据的**只读投影**，不建表、不写回。
* 前端**不造判定**：P0–P3 用接口给的 `tier`，生命周期用接口给的 `lifecycle`，完成与否只看 `task_supervision.verdict`；本页不排序、不重算、不把推断当完成。
* 机制说明：`ACTION Proposal ≠ Execution Receipt`、`Evidence ≠ FACT` —— 本页只展示现状与依据，不替你批准或执行。

## 失败降级（逐段独立，互不拖垮）

1. **取数并行、逐项失败**：7 个源（6 个 UOS 视图 + `/api/attention`）用 `Promise.all` 同时取；每个失败只影响自己那一段，并且**明确写“不可用”**，不会显示成“没有”。
2. **`/api/attention` 不可用（404/超时）**：NOW 只显示 University OS 结论与待决策；TODAY/INBOX 显示“今日时间轴/收件箱不可用”+ 跳转日历/收件箱页按钮；不猜有没有事、有没有新消息。
3. **University OS 不可用**：NOW 的结论区显示“University OS 结论不可用”，Cairn 投影仍可用；PROJECTS 的对应子块分别标注不可用。
4. **`window.ScheduleLayout` 未就绪或调用失败**：TODAY 自动降级成**按时间排序的列表**，并注明原因；**绝不手写绝对定位**做第二套几何。
5. **空状态区分**：确实没有 / 来源不可用 / 数据过期三种文案不同；空状态必须解释“为什么空”。
6. **并发与超时（实测）**：University OS 后端对并发视图调用**排队**（6 个视图并行时最后一个 ≈ 15–16s）。因此单次超时设为 **30s**；超时**不重试**（重试只会再排一次队），只有网络/连接类错误才重试一次并提示“已重试 1 次”。
7. **渐进渲染**：7 个数据源各自完成就重画——`/api/attention` 最快（本地投影）→ NOW/TODAY/INBOX 先出现；UOS 视图随后逐个补齐 PROJECTS/SYSTEM，不让整页等最慢的一个。

## 契约缺口（记录，不在前端绕过）

1. `projects_overview.projects[].tasks.open/done` 目前**全为 0**（任务没有关联到 project，`related_project` 为空）→ 项目进度不可计算。页面显示“任务没有关联到项目 → 进度不可计算（不伪造百分比）”，不画假进度条。
2. `projects_overview.projects[].last_update` 目前为空 → 页面显示“接口未给出（contract gap）”。
3. `notifications` 没有 `archived_at / incorporated_into / superseded_by` 字段 → INBOX 生命周期只能是推导值（由 `lib/attention.mjs` 推导，前端不重算）。
4. Cairn 没有 `schedule_origin / confirmed_at`，`autoAdjustConflicts` 改过 `due_at` 也不留痕 → TODAY 只表达 origin=confirmed/external/inferred 的**来源**，不声称“用户确认过这个时间”。
5. `today_summary.focus` 最多 3 条是 University OS 的刻意设计（“摘要不是待办清单”），不是本页截断。
6. `/api/attention` 的 tier/lifecycle 是**显示层投影**，不写回任何权威系统。
7. 【实测】`status_snapshot.freshness.state = "stale"` 但 `stale_sources = []`（只有 `email:export` 在 `unavailable_sources`）—— `state` 与列表不一致。页面照实显示“新鲜度 stale”与“0 个来源过期”，不自行改判；来源健康以 `health_snapshot.sources` 的逐条状态为准（当前除 `email:export` 不可用外均为 fresh）。

## 助理对话去哪了

页内不再嵌“助理对话”卡片（2026-10-21 起）：那份功能由全站常驻的 `cairn/public/uos-assistant.js` 提供（`index.html` 加载，默认折叠）。同一功能不在两处出现，避免两份输入框/两份结论层抢注意力。

## 它不做什么

不批准、不改任务、不发通知、不删数据、不移动日程 —— 页面上没有写操作按钮（只有“重新读取”和“去别的页”两个只读动作）。
想批准或执行，去 University OS 原来的权限入口（`python run.py perm pending`）或 Cairn 对应页面。

## 证据与测试

* 单测：`cd cairn && node tests/modules.test.mjs`（模块发现/校验；本页无独立单测，靠真实浏览器 DOM 断言）
* 截图 + DOM 断言：`work/display-layer-2/shots/after-C/`（五段各一张、整页一张、`dom-assertions.json`）
* 驱动：`node work/display-layer-2/cdp2.mjs work/display-layer-2/spec-C.json`
* `dom-assertions.json` 断言：分区顺序 NOW→TODAY→INBOX→PROJECTS→SYSTEM；SYSTEM 标题 14px < NOW 17px、正文 11px < 11.5px、整段 `opacity:0.9`；`window.ScheduleLayout.VERSION` 存在且 TODAY 的 12 个块两两矩形不相交；页头/TODAY/INBOX 的 KPI 与渲染快照（`#uos-root[data-snapshot]`，来自接口的原始计数）逐项一致；快照与再取一次的接口值（focus/projects/sources/supervision.checked/today.blocks/undated/conflicts）一致；页面不含写按钮、含“只读/不写任何数据”声明；无骨架残留、无硬编码示例串。
* 注：`/api/attention` 的计数是**实时值**（同一分钟内也可能变），所以数字一致性用“渲染快照 ↔ data 属性”比对，再用稳定的接口字段交叉核对。