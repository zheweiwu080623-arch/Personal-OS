# demo/ —— 工作流的真实输出样例（**全部是虚构数据**）

这些文件由 `run.py` 的七个工作流真实生成，输入是 `university_os/selftest.py` 里的虚构学生
「林一」（3 门课 / 2 目标 / 2 约束 / 2 项目 / 3 任务 / 2 机会 / 2 记忆）。

生成时 Cairn 与 Pigeon **都是在线**的（所以 `morning.md` 里能看到"Cairn 在线"），
但数据写在临时目录，**没有动你的真实数据**。

| 文件 | 看什么 |
| --- | --- |
| `morning.md` | 今日优先级 / 风险 / 14 天内截止 / 已逾期 / 数据来源 |
| `evening.md` | 日回顾 + **记忆候选**（注意：只是候选，没写进记忆） |
| `weekly.md` | 五个领域各一段（在做 / 下一步 / 风险 / 缺口）+ 下周优先级 |
| `plan.md` | 计划 / 取舍 / 风险 / 下一步（并明确"未自动创建任务"） |
| `review.md` | 只用**证据**说话（没证据就直说没有） |
| `decision.md` | 三个选项 + 支持/反对 + 机会成本 + 推荐 + 不确定性 |
| `opportunity.md` | Fit / Value / Cost / Risk / Timing + "分数是估计"的免责声明 |
| `orchestrator-ask.md` | 编排器的 15 步执行轨迹（含"选中了几条上下文"） |
| `evidence-sources.md` | 注册过的来源（含边界）与设备 |
| `evidence-sync-first.md` / `-second.md` | 两次同步的结果（第一次部分证据，第二次补齐） |
| `evidence-why-partial.md` / `-why-done.md` | 同一任务从 PARTIAL 到 DONE 的"为什么" |
| `evidence-list.md` | 证据清单（含来源、置信度、状态） |
| `evidence-events.md` | 事件日志（只追加）的真实内容 |
| `evidence-state-rebuild.md` | 状态被写坏 → 自检 → 重建 |
| `evidence-ask-why.md` | 编排器回答"为什么你认为这个任务完成了？" |
| `agent-pipeline.md` | Phase 17：一次自适应流水线（14 步 + 被跳过的步骤与理由） |
| `agent-context-packet.md` | Agent 拿到的那一包上下文（含新鲜度 / 不知道的事 / 冲突） |
| `agent-session.md` | 会话回放："刚才到底做了什么" |
| `agent-tools.md` | 标准工具面 `uos.*` 的真实 JSON 输出 |
| `agent-boundary.md` | 边界：可以提议什么、必须等人确认什么、为什么不能直接改状态 |
| `agent-freshness-before.md` / `-after.md` | 同步前后"信息有多旧"的对比 |
| `attach-demo.md` | 附件自动归档插件：预演 → 执行 → 再跑一次（幂等）的完整输出 |
| `resource-layer.md` | 资源层（Phase 7）的真实输出：本地库 671 文件、按主题搜索、葡萄侧的"诚实拒绝"与门槛清单 |
| `mcp-adapter.md` | Agent 适配器（Phase 8）：工具清单、端到端演练 12 环节、以及**官方 MCP SDK 联调**的输出 |

重跑（会再生成一遍，不覆盖别的东西）：

```bash
python run.py --data-dir ./demo-scratch morning
```

> 说明：`evidence-*.md` 里出现的路径来自**一次性的临时数据目录**，跑完就删了。
> 它们出现在报告里是为了证明"范围是注册过的那一条"，不代表那些路径现在还在。
> 想看证据层自己跑一遍：`python run.py --data-dir ./demo-scratch init`，
> 然后按 [SOURCE_REGISTRY.md](../SOURCE_REGISTRY.md) 注册一个真实来源再 `sync run`。

