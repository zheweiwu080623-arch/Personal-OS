# Task 1 R3 — Phase C Integration Verification

日期：2026-12-20

## 1. Existing capabilities reused

R2 base already contains Research Hub、Learning Hub、Research/Learning task-content adapters、
Workbench、Relay trace、Approval、Receipt、Evidence/Artifact projections。R3 没有重新开发这些能力。

验证仍使用同一个 typed `ProjectRootRef` / `TaskRef`：

- Project：`research_project|learning_project:<id>`；
- Task：`task:<id>`；
- Companion Project/Task 选择只保存 UI pin，不创建新业务对象；
- Companion 读取 `/api/workspace/projects/...`、`/api/workspace/tasks/:id/workspace`、
  `/commands` 的同一 R2 API；
- Full Shell 的 Task Workspace 使用相同 ID，点击 `Open Task Workspace` 打开同一 typed ref。

同一个 Task 不会在 Companion、Workbench、R2 Shell 中生成三份不同业务状态。

## 2. Three execution layers kept distinct

1. 已有 Agent Relay / Schedule Loop mini collaboration runtime：只按真实 run/task refs 展示。
2. Task2 Native Agent Core N0–N2.5：没有 Cairn HTTP/UI adapter，Companion 显示
   `NATIVE AGENT CORE · NOT_CONNECTED`。
3. R2 UI Service Contract：Project/Task 当前状态唯一读取来源。

没有直接读取 Task2 SQLite，没有 Fake AgentRun / Provider，也没有把 Relay Run 改名成 Native Run。

## 3. Regression evidence

- R2 Unified browser：39/39；
- R2 Workbench browser：33/33；
- v1.3 browser：47/47；
- R2 unit：3/3；
- Research route：14/14，真实 University OS Research fixed bridge；
- Companion UI snapshot 显示真实 `research_project:rproj_d551c4abb74c › task:task_companion_fixture`
  的隔离 fixture，并与真实 VS Code context 同屏；
- R2 Workbench 中 Research literature/question Tasks、Evidence、Artifacts、Receipts、
  approval/apply/rollback 继续通过。

## 4. Boundary

Phase C mini collaboration loop 不等同通用 Workflow Definition Engine；R3 不新增 DAG、
不扩 Learning CourseVersion、不扩 Research Run Control，只读取既有真实记录。
