# university-os —— Cairn 里的 University OS 页面

导航里的一个独立页面（与「今日 / 任务 / 学习区」并列），四个区：

| 区 | 看什么 | 数据来源（只读视图） |
| --- | --- | --- |
| 🎯 总览 | 长期目标 / 近期重点 / 风险 / 未解决的未知与冲突 | `status_snapshot` |
| 📌 项目与机会 | 项目（含任务完成数）、机会（net 估计 + 依据）、任务来源（本地 vs Cairn） | `projects_overview` |
| 🔍 证据与时间线 | 证据列表（id / 来源 / 时间 / 可信度 / 关联 / 追溯方式）+ 完成判据评估 | `evidence_list` |
| 🩺 数据与 Agent 健康 | 来源新鲜度、待审批、最近会话、非正常结束的会话、世界观察熔断与 Receipt | `health_snapshot.workflow_runtime` |

## 权威边界（页面自己也写着）

* 项目、机会、证据、会话、评估的**权威来源是 University OS**；
* Cairn 的任务与日程**权威在 Cairn**；UOS 的评估只作为「评估」显示，**不改** Cairn 的任何状态；
* 任务聚合成一张表时，每条都带 `source` 与 id —— **同一件事不显示成两条独立记录**；
* 查不到就说「不可用 / 未知」，**不当作「没有」**。

## 它不做什么

除了世界观察回路在熔断后由用户显式点击「手动恢复」外，不批准、不改任务、不发通知、不删东西。
手动恢复只创建一个带 principal / reason / generation 的新尝试，不删除旧失败 Receipt。
想批准或执行，去 University OS 原来的权限入口（`python run.py perm pending`）。
