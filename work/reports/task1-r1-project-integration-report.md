# Task 1 R1 — Projects / Activity Integration Report

日期：2026-12-20  
状态：PASS；Owner-backed 能力保留。

## 1. Projects

统一 Shell 的 `#/projects` 使用 v1.3 Owner-backed Catalog adapter：

- `/api/workspace/hierarchies`
- `/api/workspace/action-inbox`

保留：

- Research / Learning Project roots；
- Project RootRef kind/id；
- typed TaskRef；
- Unassigned / Needs Context；
- source warning / freshness / revision；
- Project create/edit；
- TaskIntent queue；
- existing task command queue。

Browser E2E 在隔离 Owner 创建：

- R1 Research Fixture；
- R1 Learning Fixture。

Projects live Catalog 两者均显示。

## 2. Task-first semantics

- TaskIntent 显示 queued，不 optimistic insert formal Task；
- Task command 只返回 command_id/queued；
- Task / Execution / Verification / Acceptance 分列；
- Project update 后重新读取 Owner hierarchy；
- queued receipt 不当作 applied state；
- 无 explicit ProjectRef 的 Task 留在 Unassigned，不按标题猜测。

## 3. Activity / Inbox

Activity 页面在 live 模式读取真实 Action Inbox 与 warnings：

- `Action Inbox / Needs you`；
- explicit `requires_user_action=true`；
- approvals / decisions / owner requests；
- source warning 独立显示，不升级为 Needs You；
- receipt / evidence / fact / proposal 不混写。

## 4. Research / Learning / Workflow

- Research：真实 University OS fixed bridge；create/detail/route test 14 PASS。
- Learning：真实 UOS Learning Owner；Project create/edit、PDF durable intake 保留。
- Learning Canvas：PDF bytes durable；checkpoint/Tutor/Builder 等未伪装成通用 Evidence contract。
- Workflow：保留 flow validate/dry-run/save 与 Workbench trace/approval/run/receipt；
  Workflow Studio topology 继续明确 Demo/Prototype，不声称 arbitrary DAG。
- Code / Documents / Video：保持 Unavailable / Proposed；无真实 TaskHandler/Adapter。

## 5. Regression

- Workbench browser 26/26；
- v1.3 browser 47/47；
- unified R1 browser 35/35；
- Research route 14/14。

## 6. Limitations

R1 不扩 Project archive、Task assign/reorder/dependency/edit schema；这些留给 R2。
Research Experiment/Run control plane、generic Learning version contract、DAG engine 与
Companion 不在本轮。
