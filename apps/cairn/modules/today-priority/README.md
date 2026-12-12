# 今日优先（today-priority）

挂在「今日」页的 **第一屏优先区**：按注意力价值排序 —— 先给结论，再看细节；普通信息不抢位。它**不做判断**，每一块的判断都读各自属主的结论。

## 六块结构

| 块 | 内容 | 数据来源（属主） |
| --- | --- | --- |
| ① 现在需要行动 | 有明确要求 / 临近截止 / 错过代价高的事（档位、来源、置信度、依据、查看任务） | University OS `today_summary.focus`；取不到退回 `/api/priority` 的排序并标明来源 |
| ② 自上次查看以来 | 新增信息 / 内容更新 / 今天完成 | `ctx.DB.notifications`（主应用由 `GET /api/state` 填充）+ `ctx.DB.insights.tasks.doneToday` |
| ③ 今日简报 | 合成结论段 + 今天已完成 / 今天到期 / 逾期 + 早报/晚报入口 | `GET /api/digest?kind=morning` 与 `GET /api/digest?kind=evening` |
| ④ 学习与项目进度 | 已完成 / 今天完成 / 未完成 / **无法判断**；完成度条；桥接状态 | `ctx.DB.insights.tasks` 与 `ctx.DB.student_view`；完成判据读真实存在的 `task_supervision` |
| ⑤ 通知与信息 | 需要行动 / 重要（不急）/ 普通信息 **分区** | `GET /api/recommended`；分类总数读服务端 `counts`，明细只展示该响应的可见 `items` |
| ⑥ 普通信息与兴趣推荐 | 按来源聚合的小卡（不抢占紧急事项的位置） | 同上，只聚合可见的「一般」条目 |

## 模块上下文与读取方式

Cairn 的真实模块加载器 `lib/modules.mjs` + `public/app.js` 给 gadget 的 `ctx` 包含：

* `ctx.api(method, path, body)` —— 主应用的 HTTP 请求函数；
* `ctx.DB` —— 主应用从 `GET /api/state` 读回并合并的对象；
* `ctx.nav` / `ctx.toast` 等界面出口。

本模块因此通过 `ctx.DB` 读 `/api/state` 已经载入的 `notifications`、`insights.tasks` 与 `student_view.undone`；另外直接 GET `/api/priority`、`/api/recommended` 与两种 `/api/digest`。它不会重新请求 `/api/state`，也不会假设 `ctx.DB` 有接口不提供的字段。

主工作树的 Display Layer 3 会隐藏 TODAY 中除注意力带以外的直接子节点。这个 Gadget 只在主应用明确挂载它时，给自己的容器设置可见性；没有全局覆盖 L2/L3/L4 的隐藏规则。

## 三条自我约束（有测试钉住）

1. **只读**：唯一一次 POST 是只读能力的 `invoke`；不碰任务/通知/日历的写接口。
2. **不新造判断**：重要性、重要×紧急、简报、完成度全部读服务端结论；前端不重算。
3. **UNKNOWN 不等于 FALSE**：

   * 后端没有「上次查看时间」→ 用固定 24 小时窗口，并在界面上写明；
   * `first_seen_at` 只表示系统首次捕获/入库，**不是**用户已读证明；
   * `doneToday` 是服务端按本地自然日统计的「今天完成」，不是滚动 24 小时变化；
   * 完成判据（DONE / PARTIAL / BLOCKED / UNKNOWN）没有只读视图时，第四格显示「— 无法判断」并写明原因；
   * 每条通知的「已读 / 已处理」没有字段时，不会标成已读。

## 今日简报的选择规则

早报与晚报都存在时，按 `generated_at` 选择更新的一份。即使两份的 `date` 不同，也以可解析的生成时间为准；只有一份有时间时选有时间的；两份都缺时间时先比较 `date`，日期也相同才按早报优先，并在返回模型里标记选择依据不足。界面不会把缺失的时间猜成一个实际时间。

## 与 Task / Evidence / Completion 的对接

每次加载会探一次 `uos.read` 的 `task_supervision` 只读视图。该视图不存在或不可用时会在启动子进程前 fail closed；模块因此显示「无法判断」，不会把「任务未完成」冒充为「证据核验未通过」。

## 怎么摘掉

设置 → 功能里取消勾选；或删掉本目录。今日页退回原版面，`public/uos-assistant.js` 检测不到本模块时会恢复原来的浮动结论面板。
