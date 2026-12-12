# 今日优先：选择性集成记录

日期：2026-10-31  
结论：**PASS**

## Objective

把 Dashboard 分支的 `today-priority` Gadget 选择性抽取到 Cairn 主工作树，作为「今日」页第一屏的只读概览。它不是 Dashboard 分支合并，不继承 Dashboard 对主程序文件的替换。

## Scope

* 只改 `<PERSONAL_OS_ROOT>\cairn`。
* 新增 `modules/today-priority/` 与对应测试、fixtures。
* 只向主样式表追加 `.tp-*` 样式块和 `tpFlash` keyframes。
* 从 `public/uos-assistant.js` 选择性接入结论发布与事件机制，保留原助理折叠偏好。
* 保持主工作树的 Display Layer 2/3/4 资源和 script 版本链完整。

## Non-Goals

* 不合并或 rebase `dashboard/hierarchy`。
* 不替换 `public/index.html`、`server.mjs`、`lib/store.mjs`、`lib/course-sync.mjs`、`lib/decision-log.mjs`。
* 不修改 University OS、Pigeon、Agent Relay 或 Cairn Dashboard 工作树。
* 不提交、不删除 Dashboard 工作树。
* 不把 `UNKNOWN` 解释成 `FALSE`，不把系统首次捕获解释为用户已读。

## Phase 0 基线

* Git 分支：`main`，相对 `origin/main`。
* HEAD：`92727a6063c320162b1db22a53bb857059fc584a`。
* 改动前工作树已很脏：记录到 67 个 Git-tracked status entry 和 41 个 untracked entry；全部保留，没有 reset / clean / stash / checkout。
* 主入口和关键文件均未被 Dashboard 版本替换。
* 基线 portable suite：**135/135 通过**。

基线 SHA-256：

| 文件 | SHA-256 |
| --- | --- |
| `public/index.html` | `7F1BBF4A5099CD5D57CBE4B9A926EA98D8D29356520640D1574773C22E902F00` |
| `server.mjs` | `7C267769194558650F363FD39E05AFF319705E38292761C8BA360CE7BC058212` |
| `lib/store.mjs` | `EF5171CB3DAA4B6FD0116EE189832A92D182D6330BE3AFFA1B7D55F0FCCDC655` |
| `lib/course-sync.mjs` | `0B2497C058D6133B74638C83A15586D4CC9B5A3227EDB00A61FE50F59CDF7FEF` |
| `lib/decision-log.mjs` | `F521C2D6A42808EC6729DD122B70072414538F5E67A06B8F83EFE59542FCCFD2` |
| `lib/modules.mjs` | `ADDA0E14B2CB51A5FF1B7D6BE5CE978367BC71538422B61C7E3D5794BC169CEF` |
| `public/uos-assistant.js` | `42B4B9D3ACAD24D1D9236222C5B904B8D8A1DF8A84BA59DCAAA2F650875E6C8E` |
| `public/styles.css` | `76B892E536AC88687644BC836CCDF0F720DB282E79311AD1B23D224C66B331AA` |

备份目录：`work/backups/today-priority-20261031-120242/`。

## 契约兼容矩阵

| 契约 | 实际检查 | 结果 |
| --- | --- | --- |
| 模块加载器 | 真实 `lib/modules.mjs#scanModules` 与 `GET /api/modules` 均发现 `today-priority` | PASS |
| Gadget 上下文 | `ctx.DB` 由主应用从 `GET /api/state` 填充；含 `notifications`、`insights.tasks`、`student_view.undone` | PASS |
| `GET /api/priority` | `priority.v1`；`ranked[]`、`counts` 可用 | PASS |
| `GET /api/recommended` | `recommended-notifications.v1`；`items[]`、`counts`、`total` 可用 | PASS |
| `GET /api/digest?kind=morning` | `digest.v1`；`brief.generated_at` / `date` / `stats` 可用 | PASS |
| `GET /api/digest?kind=evening` | 同上，独立报告 | PASS |
| `POST /api/capabilities/invoke` | `uos.read` 可调用；实际发布 `today_summary` | PASS |
| `task_supervision` | 真实存在的 `uos.read` 视图；返回 `uos.task_supervision.v1` 与 `data.rows` | PASS |
| 无进程副作用 | 单测用 fake spawn 证明未知视图在 `spawn` 前返回，计数为 0 | PASS |
| Display Layer 2/3/4 | 首页 L2/L4 可挂载；L3 模块资源可真实 import + mount；原 CSS/script 引用保留 | PASS |
| L3 首屏可见性 | L3 默认隐藏 TODAY 的非注意力子节点；Gadget 仅在自身被主应用挂载时，对自己容器设 `display:block !important` | PASS |

## Phase 1 逻辑修正

| 问题 | 修正 |
| --- | --- |
| 早报永远胜出 | 按可解析的 `generated_at` 选最新；一份缺时间时选另一份；两份都缺时先比较 `date`，同日才稳定选早报，并披露无法判断真实新旧。 |
| `first_seen_at` 被说成「已看过」 | 改为「系统已捕获」，依据明确写“不代表用户已读”。没有 user-read 字段时不声称已读。 |
| `doneToday` 被叫「进度变化」 | 改为「今天完成」，说明这是服务端本地自然日计数，不是滚动 24 小时变化。 |
| 分类总数从前端截断的 `items` 算 | 总数读服务端 `recommended.counts` / `total`；`items` 只决定当前可见行。增加 items 截断测试。 |
| README 的数据来源说不清 | README 明确：`ctx.DB` 是主应用从 `/api/state` 读回并合并的数据；本模块不重复请求 state。 |
| `span[role=button]` 键盘交互不完整 | 改为原生 `<button type="button">`，补 focus-visible 样式。 |
| `UNKNOWN` 可能被当作 `FALSE` | 缺失完成判据显示「— 无法判断」，并保留探测错误；缺失推荐 counts 时只标为可见样本，不冒充完整总数。 |

## 改动文件

主工作树相对改动前备份的 tracked diff：

```text
public/index.html          2 insertions, 2 deletions
public/styles.css         88 insertions, 0 deletions
public/uos-assistant.js   86 insertions, 20 deletions
tests/run-portable.mjs     1 insertion, 0 deletions
```

新增：

```text
modules/today-priority/module.json
modules/today-priority/README.md
modules/today-priority/view.js
tests/today-priority.test.mjs
tests/today-priority-live.test.mjs
tests/today-priority-browser.mjs
tests/fixtures/today-priority/morning.json
tests/fixtures/today-priority/evening.json
work/ops/20261031-clean-today-priority-browser-profiles.ps1
docs/TODAY_PRIORITY_INTEGRATION.md
```

没有修改：

* `server.mjs`
* `lib/store.mjs`
* `lib/course-sync.mjs`
* `lib/decision-log.mjs`
* `public/app.js`
* Display Layer 2/3/4 的脚本和样式文件

## 测试与证据

| 检查 | 结果 |
| --- | --- |
| 改动前 portable | **135/135 PASS** |
| 改动后 portable | **136/136 PASS** |
| `today-priority.test.mjs`（UTC） | PASS |
| `today-priority.test.mjs`（`TZ=Asia/Shanghai`） | PASS |
| 真实主服务 API 契约 | **10/10 PASS** |
| 真实 Chrome 浏览器验收 | **21/21 PASS**，0 uncaught exception |
| 桌面截图 | `work/evidence/today-priority-browser-20261031042940/today-priority-desktop-1600.png` |
| 窄屏截图 | `work/evidence/today-priority-browser-20261031042940/today-priority-narrow-720.png` |
| Gadget 禁用态截图 | `work/evidence/today-priority-browser-20261031042940/today-priority-gadget-disabled.png` |
| DOM 断言 | `work/evidence/today-priority-browser-20261031042940/dom-assertions.json` |

证据 SHA-256：

| 证据 | SHA-256 |
| --- | --- |
| desktop PNG | `94B84244579CBBCE0BEE222ED3718FF2DD9FD1ACAF9ADF5A592D0E14BA88E6CF` |
| narrow PNG | `3FA93F0D9C1AD739BAA419B4F18FD44B163763B96C6E4C6172BA54C4D0B3D4DD` |
| disabled PNG | `4EEE267D072203ABA42EA08E69CB5615F41D2291CDDD23E8545D0975E0660C5C` |
| DOM JSON | `6A3169D8A5017F7ACAF706DFF9271EA3F0C1DD378E28C5BDF29677A24D6420E5` |

浏览器断言覆盖：

* TODAY 实际 active，模块出现在第一段且有真实尺寸。
* 模块只出现一次；tab 点击、依据展开、任务导航正常。
* 离开再返回、整页 reload 后重新挂载且无重复。
* 阻断 `/api/recommended` 时只有该块降级，其他块继续渲染。
* 助理真实发布 `today_summary`；Gadget 存在时不创建浮层。
* Gadget 被禁用时旧浮动结论面板恢复。
* 助理折叠偏好跨 reload 保留。
* Display Layer 3 资源可真实加载和挂载。

## Known Risks and Limitations

* 2026-11-03 P0 修复后改用真实存在的 `task_supervision`。证据核验后的
  DONE / PARTIAL / BLOCKED / UNKNOWN 四档可读；缺判据的任务仍显示 UNKNOWN，
  不会把任务状态本身当作机器核实完成。
* 推荐接口当前 `counts` 键为 `urgent_important / urgent / important / other`。若服务端改名，前端会退回“仅可见计数”并披露不完整。
* 「今天完成」沿用服务端 `doneToday` 的本地自然日口径；服务端跨时区时不会自动转换成用户时区。
* 两栏在 1180px 以下切成一栏；720px 窄屏已截图验证，但未覆盖移动端软键盘、屏幕阅读器和所有缩放级别。
* UOS L3 的父级规则会隐藏 TODAY 非注意力子节点；本模块只在被主应用明确挂载时恢复自身容器可见性。没有全局覆盖 Display Layer 3 规则。

## Next Phase

1. 已有 `task_supervision` 只读契约；后续只需在真实数据中逐步补齐任务完成契约。
2. 为服务端 `recommended.counts` 增加契约测试，锁定象限键和小写字段。
3. 补屏幕阅读器/键盘全流程检查；当前已消除虚假 `role=button`。
4. 若用户要保留 Dashboard 后续视觉资源，另行做增量抽取评审，不做分支合并。
