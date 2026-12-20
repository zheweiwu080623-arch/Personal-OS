# Task 1 R2 — User Acceptance Report

日期：2026-12-20

## 1. Independent Preview

- R1 Preview：`http://127.0.0.1:35971/`，PID 42668，保持运行且未修改。
- R2 Preview：`http://127.0.0.1:36971/`
- R2 entry：`http://127.0.0.1:36971/#/today`
- R2 worktree：`<PERSONAL_OS_ROOT>\work\task-branches\project-task-completion`
- R2 data root：该 worktree 下 `work\tmp\task1-r2-preview`
- 监听实测：仅 `127.0.0.1:36971`；music directory 为空；未触碰 3210。

启动 / 停止：

```powershell
& '<PERSONAL_OS_ROOT>\work\task-branches\project-task-completion\work\ops\task1-r2-preview-start.ps1'
& '<PERSONAL_OS_ROOT>\work\task-branches\project-task-completion\work\ops\task1-r2-preview-stop.ps1'
```

## 2. What user can do now

### Project

- 创建 Research / Learning Project；
- 查看真实 Owner-backed Project detail；
- 查看 objective、stage/maturity、task counts、linked Tasks、unlinked Runs；
- 编辑当前 Owner 接受的 Research/Learning Project 字段；
- refresh 后从 Owner readback 确认持久化；
- 查看 Owner 没提供的 Constraints/Decisions/Resources 时显示 unavailable，不造数据。

### Task

- 从 Project 进入 nested Task Workspace；
- 看 four axes；
- 看 Objective、Current Situation、What Now/Next、dependencies；
- 看 Evidence refs、Artifacts、Runs、execution receipts；
- 看并排队当前支持的 lifecycle commands；
- 看 queued command receipts；
- 在 Eligible receipt 上排队 acceptance request；
- 对缺失的 edit/assign/dependency/archive 等看到 explicit Owner Approval gap。

### Closure

- TaskIntent queued 不等于 formal Task；
- command queued 不等于 applied；
- receipt queued acceptance 不等于 accepted；
- Inbox 只显示 explicit action；
- warnings / Evidence / Job Run / Task 不混写。

## 3. What is still not available

- formal Task create from TaskIntent；
- generic Task edit、assign、priority/due edit、reorder；
- add/remove dependency；
- pause/resume formal state mapping beyond current commands；
- archive/reopen/delete；
- Project archive/delete；
- Agent assignment / live AgentRun / Provider connection；
- Task2 Native Core UI adapter。

这些能力是 Owner 合同缺口，不是页面加载失败，也没有被 localStorage/mock 伪装。

## 4. Automated acceptance

- R2 unit：3/3；
- R2 Unified Browser：39/39；
- R2 Workbench closure browser：33/33；
- v1.3 regression browser：47/47；
- R1 preview 仍健康运行；R2 preview 独立运行；
- runtime exceptions：0；unexpected failed requests：0。

## 5. Suggested owner check

1. 在 R2 Preview 创建 Research Project；
2. 打开 Project，编辑 research area / stage / maturity / next action；
3. 刷新并确认值保持；
4. 提交一个 TaskIntent，确认仍为 queued；
5. 在带正式 Task 的隔离验收环境中进入 Task Workspace；
6. 看 four axes、Evidence/Receipts/Commands；
7. 检查所有 BLOCKED owner gaps。
