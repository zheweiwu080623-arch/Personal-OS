# 模块：推荐通知 / 收件箱（recommend-notifications）

自己的一页（`kind: view`），和「今日」「通知」「学习区」并列在导航里。
Display Layer 2.0 之后，这一页从「四象限平铺 426 条通知」改成了**注意力优先的收件箱**：

> 收件箱不是消息仓库，而是待处理事项的入口。旧通知不删除——归档、移出活动面，仍可查、可恢复。

## 1 · 页面结构

1. **结论条**（第一屏）：一句话结论（「N 条需要你现在处理，M 条可以等」）+ 结论数字（P0/P1、P2/P3、
   已排期、在等、已解决/归档）+ 数据来源与生成时间 + 数据源健康度（来自 `attention.system`）。
   主标题**不用**原始总数（「426 条通知」不是结论）。
2. **生命周期分段**：ACTIVE / SCHEDULED / WAITING / RESOLVED / ARCHIVED（默认 ACTIVE）。
3. **档位过滤**：P0 / P1 / P2 / P3（P0 强红、P1 次强、P2/P3 弱化，用 `display-layer-2.css` 的
   `.dl2-sec / .dl2-tier[data-tier] / .dl2-chip / .dl2-item / .dl2-empty / .dl2-kpis`）。
4. **每条**：档位 chip、标题、来源、相对新鲜度（`age_hours` → 「2 小时前 / 3 天前」）、
   截止（**只有 `has_deadline=true` 才显示**）、why + reasons（`<details>` 可展开）、动作
   （归档 / 恢复 / 打开来源）。
5. **无日期任务**（折叠）：三档生命周期 triage / needs_decision / stale + 已归档；系统给建议时间时
   显示置信度与推断依据，用户点「确认」才写回任务。
6. **口径说明**（折叠）：告诉用户这些状态是谁定的。
7. **「推荐方式」阈值**：只在降级模式（`/api/recommended` 自带 cfg）下以只读折叠区显示——
   这一页本身不再承担阈值设置。

## 2 · 数据与口径（前端不判断，只显示）

主数据：`GET /api/attention`（`lib/attention.mjs` 的只读投影）。

- **档位（tier）**：后端给的 `p0`/`p1`/`p2`/`p3`，来自通知四象限的显式映射表
  （`urgent_important→p0, urgent→p1, important→p2, other→p3`）。前端不做任何分数比较。
- **生命周期（lifecycle）**：后端给的 `ACTIVE/SCHEDULED/WAITING/RESOLVED/ARCHIVED`。
  前端**不推导**（没有「age > 48h 就算已解决」这类规则）；读不到字段时按 ACTIVE 显示并视为契约缺口。
- **顺序**：后端已按 档位 → 分数 → 时间 排好；前端只做分组（按档位）与截断（单次最多 80 条，并如实说明还有多少）。
- **后端口径**：`inbox.active = counts.ACTIVE`（只有 ACTIVE 算活动注意力面）；SCHEDULED / WAITING 属于
  「可等待」。结论条里的 P0/P1、P2/P3 直接用后端 `inbox.tiers_active`（只数 ACTIVE；2026-10-21 后端新增）。
  只有旧 payload 没有该字段时，才退回"数 ACTIVE 条目"兜底（仍然只是计数，不是排名）——这样服务重启的窗口期也不会白屏/错数。
- **同族替代**：同一件事的多个版本（例如 `ddl:<任务uuid>:<提前毫秒>` 的整串提醒）由后端
  `markSuperseded` 标成 `superseded_by` + ARCHIVED（只留最新一条在活动面），前端不擅自合并。
- **截止**：`has_deadline=false`（同步补录条目）时那个时间只是同步时刻，不渲染成截止。
- **置信度**：只显示后端真的给了的 `confidence`（无日期任务的 proposal）；通知条目没有这个字段时不编。

## 3 · 归档语义（软归档，不删数据）

- **通知**：`PATCH /api/notifications/:id {"is_deleted":1}`；恢复用 `{"is_deleted":0}`。
  行保留在数据库里，只是从活动注意力面移出；`ARCHIVED` 分段能看到、能恢复。
- **无日期任务**：`POST /api/attention/disposition {"task_id","action":"archive"|"restore"}`。
  后端只追加一条用户决策记录（`decision-log, kind=disposition, actor=user`），**不删任务行、不改任务状态**；
  恢复后再追加一条。
- 两个动作都只能由**用户点击**触发；成功后**重新拉一遍 `/api/attention`** 再重画（不靠只改本地数组，
  避免页面与后端不一致）。这一页没有任何删除接口调用。
- 「被同族更新条目替代」（`superseded_by` 非 null）的归档条目不是用户归档动作，所以不给「恢复」按钮，
  只标注历史；这是后端的替代关系，前端不拆。

## 4 · 空状态 / 降级路径

- `/api/attention` 不可用 → 退回 `GET /api/recommended`：只按它自己的四象限显示，页面顶部明确写
  「注意力投影不可用 / 已降级 / 生命周期分段不可用（前端不重新推导）」；阈值与决策日志随降级 payload 一起显示。
- 两者都不可用 → 「读不到注意力投影」+ 重试按钮，**不说**「没有待处理事项」。
- 读得到但活动面为空 → 「没有需要你现在处理的通知」+ 解释（都解决/归档，没删）+ 可去归档分段查。
- 筛选到空分段 → 「这个分段暂时是空的」，与「全新安装没有通知」区分。

## 5 · 边界（硬规则）

- **前端不做排名/重算/重新打分**：没有 `.sort(`，没有分数算术，不推导生命周期（由测试守住）。
- 只渲染后端契约字段；缺字段就记录契约缺口，不硬编码样例数据。
- 只读写自己的入口：通知走 `/api/notifications`，任务走 `/api/tasks`，无日期处置走 `/api/attention/disposition`。

## 6 · 已知契约缺口（后端补上后前端就跟着显示）

| 缺口 | 现在前端怎么处理 |
| --- | --- |
| 通知条目没有「截止置信度」字段 | 不显示置信度；只用后端给的 `has_deadline` / `days_left` |
| `ARCHIVED` 没有区分「用户归档 / 被替代 / 过期」的显式原因 | 只有 `superseded_by` 非 null 时标「已被替代」，其余按可恢复归档处理 |
| 通知曾没有 `defer` 写接口（后端 `actions` 曾含 defer） | **已修**（2026-10-21 起 inbox actions 只有 `open/archive`，ARCHIVED 为 `open/restore`）；前端本来就不按 actions 渲染按钮，而是按 lifecycle + superseded_by 渲染，所以不受影响 |
| 注意力投影不含决策日志（只在 `/api/recommended` 有） | 决策日志只在降级模式的折叠区显示 |
| `data.writes` 如实声明为 notifications / tasks / decision_log | 页面会写这三处（都是用户点击触发） |

## 7 · 测试

```bash
cd cairn
node tests/inbox-view.test.mjs     # 固定 payload → 渲染/过滤/空状态/降级/无日期语义
node tests/recommend-page.test.mjs # 页面可追溯性 + 前端不做排名 + 接线守卫
```