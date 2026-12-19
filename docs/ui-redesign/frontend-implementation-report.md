# Personal OS Frontend Redesign v1.3 实施报告

日期：2026-12-19  
分支：`frontend/task-first`  
审查基线 HEAD：`2c7a22152057a9e650c73af56da20c810dfc5fb1`  
状态：**实现与本地/隔离环境验证完成，等待 Owner 检查；未 commit、push、merge 或 deploy。**

## 1. 结论与实施边界

本轮完成了：

- 以 `/redesign.html#/projects` 为默认入口的 Project-first 全局壳。
- 黑红 `p5` 与蓝白/克莱因蓝 `p3r` 两套同构主题，以及可选的既有壁纸接口接入。
- Project Catalog、Research Workspace、Research Task、Activity + Inbox、Workflow Studio、All Tasks、Search、Notifications。
- 统一 Learning 入口及 Interactive Learning Canvas。
- 课程要求、独立 Track、课程详情、Course Builder、Materials Library、Practice、Progress / Mastery、Learning Tutor 的完整前端状态。
- 讲义式 Notebook cells：解释、源摘录、PDF source、渐进数学推导、worked example、实时向量场、复平面乘法、受控代码 cell、选项级反馈 checkpoint、三题 Lesson Checkpoint、自动证据和恢复位置。
- 文档、截图、单测、真实 Chrome E2E 和旧 Workbench 兼容回归。

本轮没有实施：

- 完整 Project Workspace 重构 / 所有 Task Workspace 的统一重构。
- Code、Video、Documents 的真实领域数据建模或原生编辑器。
- 后端 Owner 写入、数据库 Schema、持久化迁移、Agent runtime、Calendar、Relay、Canvas 或 Task 2 transaction 改动。

这份实现是 **v1.3 规范前端壳与 Learning Canvas**。旧 `/workbench.html` 与 `/?classic=1` 仍保留，作为兼容与回归面；默认 `/` 已切换到新壳。

## 2. 权威设计与基线

已使用并核对：

- `task1-visual-product-design-spec.pdf`
  - 37 页
  - 1,995,777 bytes
  - SHA-256 `5411b09051b5346cd9a9e04d38abed5f966bf2536643a040da888f2f16ed6a1a`
  - 已逐页渲染检查
- 配套参考图 `a_dark_themed_desktop_application_ui_personal_os.png`
- 前序五份工作文档：
  - `docs/ui-redesign/as-is-frontend-audit.md`
  - `docs/ui-redesign/pdf-to-screen-traceability.md`
  - `docs/ui-redesign/frontend-implementation-plan.md`
  - `docs/ui-redesign/learning-domain-ux-spec.md`
  - `docs/ui-redesign/learning-page-state-matrix.md`

对当前工作树的审计结论是：基线本身已有 B0/B1、Learning Winter 与 University OS 的并发 dirty 改动；本轮没有清理、覆盖或提交这些改动。新壳使用独立静态资产，旧模块只调整了默认入口及对应兼容测试。

## 3. 已实现的前端结构与路由

新入口：

```text
/                         → /redesign.html#/projects
/redesign.html#/projects  → Project Catalog（默认）
/?classic=1               → 旧单页渲染器，保留
/?tab=calendar            → 旧 Calendar，保留
/?tab=learning            → /redesign.html#/projects?domain=learning
```

主要路由：

| Route | Surface | Completion |
|---|---|---|
| `#/projects` | Project Catalog | Canonical default |
| `#/projects?domain=research` / `learning` | Catalog domain lens | Filtering same Catalog |
| `#/projects/research_project:rproj_alpha` | Research Project Workspace | Research sample-backed surface |
| `#/projects/research_project:rproj_alpha/tasks/task_lit_alpha` | Literature Task Workspace | Sample evidence/reading surface |
| `#/projects/research_project:rproj_alpha/tasks/task_exp_alpha` | Experiment / Analysis Task | Sample result surface |
| `#/home` | Control Room | Auxiliary Home |
| `#/activity` | Activity + Inbox | Auxiliary global surface |
| `#/tasks` | All Tasks | Auxiliary cross-project index |
| `#/research` | Research Workspace | Same Project route |
| `#/workflow` | Workflow Studio | Explicit demo graph |
| `#/documents` / `#/code` / `#/video` | Proposed Companion Workspace | Illustrative + disabled writes |
| `#/domains/unconnected` | Domain availability contract | Unavailable / Not connected |
| `#/learning` | Learning Overview | Complete |
| `#/learning/courses` / `#/learning/courses/:id` | My Courses / Course Detail | Complete for local sample courses |
| `#/learning/requirements` | Course Requirements | Complete local checkbox state |
| `#/learning/tracks` | Independent Tracks | Complete |
| `#/learning/builder` | Course Builder | Deterministic demo adapter |
| `#/learning/materials` | Materials Library | Local metadata only |
| `#/learning/practice` | Practice & Assessment | Complete local evidence view |
| `#/learning/progress` | Progress & Mastery | Complete local evidence view |
| `#/learning/tutor` | Learning Tutor | Deterministic contextual demo |
| `#/learning/canvas?course=&lesson=&step=` | Interactive Learning Canvas | Core new surface |

`Search`、`Notifications`、`More destinations` 都是浮层或辅助入口，不形成第二个默认 Landing 或新的页面组织树。

## 4. Project Root Ref、Catalog View Model 与 Workspace Context

### 4.1 引用保持 Owner-native

前端没有把所有领域迁移成一个数据库实体：

- Research 保留 `research_project:rproj_alpha` 一类 Root Ref 与 `University OS · Research` Owner 标识。
- Learning 保留 `course:course_stats01` 一类 Course Offering Root Ref 与 `University OS · Learning` Owner 标识。
- Code / Video / Documents 无权威数据时不产生 mock Project；Catalog 中显示 Unavailable。

Catalog card 展示：

- 显示名称
- 领域与领域类型
- Owner 来源
- Owner-native kind + stable ID
- 项目状态、阶段、计数与来源新鲜度
- 样例/本地状态徽标

缺少 Project Ref 的记录只在 `Unassigned / Needs Context` 出现，并显示 `missing_project_ref` 或 `project_root_not_in_catalog`。没有按标题、标签或关键词自动归属。

### 4.2 导航上下文

- 新路由由 `routeFromHash()` 解析，不依赖隐式页面状态。
- Project → Task 先进入 Project context，再进入 Task Workspace。
- Task 页面保留 Project、Resources、Dependencies、Assignment、Activity/Receipt 上下文。
- 不存在对应 Task 细节的 route 会进入 `Task · Context Required`，不伪造执行状态。
- 旧 Workbench 的 typed `ProjectRef` / `TaskRef` 保留，兼容回归继续验证 refresh restore 和跨域 lens 不丢 context。

### 4.3 统一 Catalog 与真实 Owner 的边界

新壳的 Project Catalog 是 **View Model**，不是第二套持久化 Owner。当前 v1.3 页面使用 `personal-os.v13.state.v1` 中的显式 sample/local 状态：

- Research 卡片与 Research Workspace 为界面样本。
- `STAT1000J` / `ENGR1010J` Catalog 条目是界面样本，进入后连接已定义的前端示例课程/要求，不写 University OS。
- 现有 Phase 1 hierarchy API 仍由旧 Workbench 消费；新壳尚未替换成真实 hierarchy repository。

因此本轮实现了可靠的引用与导航**呈现契约**，但尚未完成新壳到全部真实 Owner API 的接线。

## 5. Theme 与 Shell

两套主题共用同一 DOM 与布局，不由两个分叉页面维护：

| 主题 | Tokens / 识别 |
|---|---|
| `p5` | Black / Red，深黑面板、红色主操作、紧凑/强标题几何 |
| `p3r` | Blue / White，深海军蓝、克莱因蓝/浅蓝高光、较柔和圆角 |

主题状态同时写入：

- `state.preferences.theme`
- `document.body.dataset.theme`
- `document.documentElement.dataset.theme`
- 兼容键 `planner-theme`
- URL 覆盖 `?theme=p5|p3r`，用于截图与可重复审查，不强制覆盖用户偏好

Shell 保留：

- Home / Project / Research / Learning / Workflow / Docs 一级导航
- More、Search、Notifications、Profile/Theme
- `/api/wallpapers` 存在且可用时叠加既有壁纸；接口不可用时回退主题渐变，不影响页面加载
- ≥1190px 三栏/多栏桌面布局
- 1024px Learning Canvas Tutor 抽屉
- ≤980px Outline 与 Tutor 抽屉
- ≤800px 顶栏精简 + 底部全局导航 + 单列内容
- 768px 与 1024px 已实测无页面级横向溢出

## 6. Learning Domain 与实际行为

### 6.1 数据层次

```text
Track
  → Course
    → Module
      → Unit
        → Lesson
          → Step
            → cell blocks
```

没有发明 Learning Topic / Objective / Assignment / Review / Exercise 作为新的 Owner 对象。页面上的 Objectives、Checkpoint、Requirements 都保留为当前前端课程内容和显式本地状态。

### 6.2 Interactive Learning Canvas

桌面为三栏：

```text
Course Outline | Source-aware Document / Notebook | Contextual Tutor + Progress
```

中央不是视频播放器，而是连续数字讲义。实际已实现的 cell：

1. `explanation`：正文解释。
2. `key_idea`：关键概念提示。
3. `source_excerpt`：原摘录与来源 locator，和生成/解释内容分离。
4. `pdf_source`：浏览器本地 PDF 文件选择、iframe 预览、页码、缩放、搜索输入、annotation note；文件字节不上传。
5. `math_derivation`：逐行揭示、全部显示、重置。
6. `worked_example`：分步 worked solution。
7. `interactive_visual / vector_field`：散度/旋度滑杆直接更新两张 SVG 场图与数值。
8. `interactive_visual / complex_multiplication`：模长/角度滑杆实时更新复平面向量、坐标、模长、角度。
9. `code_cell`：可编辑 textarea、行号、Run/Reset、输出与错误状态；只运行白名单教学子集，不执行任意代码。
10. `checkpoint`：单选、选项级反馈、hint、retry、attempt 计数。
11. 最后一步三题 `lesson_checkpoint`：分数、弱概念、历史 attempts、retry。

### 6.3 自动记录与恢复

`localStorage` 版本键：`personal-os.v13.state.v1`。

持久化内容：

- 当前主题与 last position
- Track / Course / Builder accepted course
- Requirements 状态与完成时间
- Materials 元数据
- step 的 Viewed / Practiced / Demonstrated / Needs Review evidence
- Interactive cell 参数、code、输出、checkpoint 选择与揭示进度
- 三题 checkpoint attempt、score、best、weak concepts
- scroll position
- PDF name/page/zoom/note/search
- lesson checkpoint lastResult

不持久化：

- `runtime.pdfUrls` 等 process-local blob URL
- transient Tutor reply / selected workflow node / live diagnostics

### 6.4 证据语义

- Viewed 只由进入 step 记录。
- Practiced 由 checkpoint/code run 等明确动作记录。
- Demonstrated 只在正确 checkpoint 或满足 checkpoint 条件时记录。
- Needs Review 由错误答案的 weak concept 或未完全演示产生。
- 错题 attempts 不清除；重试正确只清除当前 weak concept 显示，不删除历史。
- 没有把停留时间、打开页面或简单自评写成 Mastered。

### 6.5 Course Builder

实际行为：

- 输入 title / goal / level。
- 选择本地文件只登记 metadata，不上传。
- Generate 使用确定性 demo outline，页面明确写明 `no model/API call`。
- 允许在 Accept 前编辑 Module / Lesson 标题。
- Accept 后写入本地课程状态，加入 Track 与材料列表，跳转 Course Detail。
- 当前不是 LLM 生成、教材解析器或远程 Owner 写入器。

## 7. Research、Workflow 与 Companion 边界

### Research

- Project workspace 展示 Goal、Status/Stage、Freshness、Owner、Revision、Explicit Dependencies、Activity、Resources、Decisions。
- Literature Task 为 evidence notes / claim / interpretation 分离的 sample surface。
- Experiment Task 为 protocol / dataset / frozen result / interpretation 分离的 sample surface。
- 所有 Research 页面都带 sample/prototype/illustrative 标识；不写 Research Owner，不创建真实 Agent Run。

### Workflow Studio

- 显式演示 DAG：router、三分支 specialists、parallel join、human approval、verify、fallback、bounded retry。
- Node 选择会更新右侧 inspector。
- 页面明确声明 `no workflow definition is inferred from Run history`。
- 不执行、不持久化、不修改 Agent Relay。

### Documents / Code / Video

- Catalog 中仍是 Unavailable。
- 直接路由展示 Proposed Companion Workspace：
  - Documents：doc preview + Personal OS Sidebar
  - Code：editor/diff/test preview + Sidebar
  - Video：preview/timeline preview + Sidebar
- 原生写操作、导出/渲染均为 disabled，并标注 Not connected。
- 视觉样本不构成新增领域 Owner 或 mock Project。

## 8. 变更文件与理由

### 8.1 新增且属于本轮规范前端

| File | Rationale |
|---|---|
| `apps/cairn/public/redesign.html` | 新规范壳 HTML 入口；原生 ES module，无打包依赖 |
| `apps/cairn/public/v13.css` | 两主题同构样式、页面系统、Learning Canvas、响应式与可访问焦点 |
| `apps/cairn/public/v13/model.js` | routes、版本化 state、sample courses、evidence、interactive models、workflow、controlled interpreter |
| `apps/cairn/public/v13/shell.js` | 顶栏、主题、壁纸、Search/Notifications、toast/escape helpers |
| `apps/cairn/public/v13/pages.js` | Catalog、Research、Workflow、Companion、Learning 各页面 View Model |
| `apps/cairn/public/v13/learning-canvas.js` | Notebook cell renderers、SVG 交互、PDF/code/checkpoint、Tutor、DOM hydration |
| `apps/cairn/public/v13/app.js` | hash router、事件委托、local state persistence、builder/Tutor/checkpoint/PDF actions |
| `apps/cairn/tests/ui-redesign-v13.test.mjs` | 模型、状态、路由、契约、页面渲染单测 |
| `apps/cairn/tests/ui-redesign-v13-browser.mjs` | 隔离 Cairn + 真实 Chrome E2E，含双主题/响应式/截图 |
| `docs/ui-redesign/*.md` | 审计、映射、设计/状态规范与本实施报告 |

### 8.2 修改的兼容入口/测试

| File | 本轮具体变化 | 说明 |
|---|---|---|
| `apps/cairn/public/index.html` | `/` 与兼容 domain 入口的目标由 `/workbench.html#/projects` 改为 `/redesign.html#/projects` | 文件在任务开始前已有 B0/B1 dirty 改动；本轮只改 redirect target |
| `apps/cairn/tests/project-task-workbench-browser.mjs` | 旧 Workbench 回归改为显式打开 `/workbench.html#/projects`；`?tab=learning` 期望新 Catalog | 未降低断言；直连旧 Workbench 的 33 项仍全部执行并通过 |

### 8.3 明确未改动

- 未改 Calendar 实现。
- 未改 Agent runtime / Relay / Task 2 transaction contract。
- 未新增数据库或 Schema。
- 未写 University OS / Research / Learning Owner。
- 未向 3210 实例部署或重启。
- 未清理由其他任务留下的 dirty files。

工作树在任务开始时已有约 37 个 tracked modified 与 10 个 untracked 的 B0/B1、Learning Winter、University OS 并发改动；本轮没有把它们归为本轮修改或提交。

## 9. 实际运行截图

目录：

```text
<workspace>/work/reports/ui-redesign-v1.3/screenshots/after
<workspace>/work/reports/ui-redesign-v1.3/screenshots/before
```

`after` 为最终提交状态下，由隔离服务器 + 真实 Chrome 自动生成的 1440×1000 运行截图；窄屏为 1024×900 与 768×900。

### P5 Black / Red

- [p5-00-control-room.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-00-control-room.png>)
- [p5-01-project-catalog.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-01-project-catalog.png>)
- [p5-02-research-catalog.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-02-research-catalog.png>)
- [p5-03-learning-catalog.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-03-learning-catalog.png>)
- [p5-04-research-workspace.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-04-research-workspace.png>)
- [p5-05-research-task.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-05-research-task.png>)
- [p5-06-learning-overview.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-06-learning-overview.png>)
- [p5-07-course-requirements.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-07-course-requirements.png>)
- [p5-08-course-detail.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-08-course-detail.png>)
- [p5-09-learning-canvas.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-09-learning-canvas.png>)
- [p5-10-code-cell.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-10-code-cell.png>)
- [p5-11-complex-plane.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-11-complex-plane.png>)
- [p5-12-lesson-checkpoint.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-12-lesson-checkpoint.png>)
- [p5-13-course-builder.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-13-course-builder.png>)
- [p5-14-workflow-studio.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-14-workflow-studio.png>)
- [p5-15-documents-companion.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p5-15-documents-companion.png>)

### P3R Blue / White

- [p3r-01-code-canvas.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-01-code-canvas.png>)
- [p3r-02-project-catalog.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-02-project-catalog.png>)
- [p3r-03-learning-overview.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-03-learning-overview.png>)
- [p3r-04-course-requirements.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-04-course-requirements.png>)
- [p3r-05-learning-canvas.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-05-learning-canvas.png>)
- [p3r-06-workflow-studio.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-06-workflow-studio.png>)
- [p3r-07-documents-companion.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-07-documents-companion.png>)
- [p3r-08-canvas-tablet-drawer.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-08-canvas-tablet-drawer.png>)
- [p3r-09-canvas-mobile-outline.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-09-canvas-mobile-outline.png>)
- [p3r-10-project-catalog-mobile.png](<../../../../reports/ui-redesign-v1.3/screenshots/after/p3r-10-project-catalog-mobile.png>)

`before` 为本轮修改前已留存的真实运行截图副本，来源为前序审计的 `audit/current-workbench`、`audit/current-task-flow` 与 Winter Preparation 验收证据，共 5 张：

- `01-project-catalog.png`
- `02-research-catalog.png`
- `03-learning-catalog.png`
- `04-research-project.png`
- `05-learning-winter.png`

## 10. 实际执行的验证

### 10.1 语法检查

实际执行：

```text
node --check apps/cairn/public/v13/model.js
node --check apps/cairn/public/v13/shell.js
node --check apps/cairn/public/v13/pages.js
node --check apps/cairn/public/v13/learning-canvas.js
node --check apps/cairn/public/v13/app.js
node --check apps/cairn/tests/ui-redesign-v13.test.mjs
node --check apps/cairn/tests/ui-redesign-v13-browser.mjs
node --check apps/cairn/tests/project-task-workbench-browser.mjs
```

结果：全部 exit 0，无语法错误。

### 10.2 新 v1.3 模型/渲染单测

命令：

```text
node --test apps/cairn/tests/ui-redesign-v13.test.mjs
```

原始摘要：

```text
tests 14
suites 0
pass 14
fail 0
cancelled 0
skipped 0
todo 0
duration_ms 354.5974
```

### 10.3 核心前端/契约组合单测

命令：

```text
node --test apps/cairn/tests/ui-redesign-v13.test.mjs apps/cairn/tests/workbench-platform.test.mjs apps/cairn/tests/task-workbench-ui.test.mjs apps/cairn/tests/workspace-sdk.test.mjs
```

原始摘要：

```text
tests 38
suites 0
pass 38
fail 0
cancelled 0
skipped 0
todo 0
duration_ms 367.3379
```

其中包含新 v1.3 的 14 项，以及 Phase 1 ref parity、Project Catalog view model、route codec、Task Workbench、Workspace SDK 的 24 项。

### 10.4 邻近 Learning / Workbench 回归

命令：

```text
node --test apps/cairn/tests/learning-hub-fusion.test.mjs apps/cairn/tests/task-first-landing.test.mjs apps/cairn/tests/task-detail.test.mjs apps/cairn/tests/winter-preparation.test.mjs apps/cairn/tests/workspace-platform.test.mjs
```

原始结果：

```text
learning-hub-fusion: PASS
winter-preparation.test.mjs: all PASS
tests 19
pass 19
fail 0
cancelled 0
skipped 0
todo 0
process exit 0
```

其中 `workspace-platform.test.mjs` 只在 `mkdtemp` 临时目录读写并在 teardown 清理；`winter-preparation.test.mjs` 使用注入的纯 route/render stubs，虽然 URL 字符串含 3210，实际未连接运行中的 3210 服务。

### 10.5 新 v1.3 真实 Chrome E2E

命令：

```text
$env:UI_REDESIGN_SCREENSHOT_DIR='<workspace>/work/reports/ui-redesign-v1.3/screenshots/after'
node apps/cairn/tests/ui-redesign-v13-browser.mjs
```

环境：隔离 `server.mjs`、独立随机端口、临时 `PLANNER_DATA_DIR` / `UOS` / Chrome profile，真实 Chrome headless。

最终原始摘要：

```text
total 40
passed 40
failed 0
Runtime exceptions []
Failed module/API requests []
```

覆盖：

- 默认 redirect 与 Catalog
- Research / Learning lens
- Project → Research Workspace → Task Workspace
- Learning Overview / Requirements / Course Detail
- Learning Canvas 三栏、所有主要 cell、PDF 本地预览、代码运行、复平面、Tutor
- checkpoint wrong/correct/retry 与 3-question checkpoint
- Course Builder file metadata → generate → edit → accept
- Workflow node selection
- proposed Documents companion
- Search / Notifications
- reload persistence
- theme switch 与 P3R 结构 parity
- 1024px Tutor drawer、768px Outline drawer、mobile bottom nav、无横向溢出

### 10.6 旧 Workbench / Calendar 兼容浏览器回归

第一次直接运行：

```text
node apps/cairn/tests/project-task-workbench-browser.mjs
```

在浏览器尚未启动时因默认 `chrome.exe` 不在 PATH 失败：

```text
total 1
passed 0
failed 1
detail Chrome not found: chrome.exe
```

这是测试环境的浏览器路径问题，不是业务断言失败。随后显式传入本机 Chrome：

```text
$env:CHROME_PATH='C:\Program Files\Google\Chrome\Application\chrome.exe'
node apps/cairn/tests/project-task-workbench-browser.mjs
```

最终原始摘要：

```text
total 33
passed 33
failed 0
Runtime exceptions []
Failed module/API requests []
```

该轮覆盖旧 Workbench 的 Project Catalog、typed ProjectRef/TaskRef restore、Research/Learning adapter、independent Run/Receipt/Task axes、real Relay intent/approval、rollback、responsive、Calendar classic entry，以及 `?tab=learning` 到新 Catalog lens 的 redirect。

### 10.7 文档校验

命令：

```text
npm run verify:docs
```

原始摘要：

```text
status PASS
markdown_files 266
json_files 254
tracked_files 1604
components 9
errors []
warnings: 50 external URL(s) were counted but not checked for availability
```

### 10.8 未运行 / 不计为通过

- 未运行整个 Monorepo CI；本报告不宣称 CI 全绿。
- 仓库 `package.json` 没有前端 build 或 TypeScript 类型检查脚本；本实现为浏览器原生 ES modules，因此以 `node --check` + Chrome E2E 代替。
- 未运行 University OS 完整 Python suite。
- 未运行 Agent Relay、Calendar、Pencil/Canvas 的全量浏览器 suite；只运行了上述直接相关的旧 Workbench browser 回归及其中 Calendar classic 检查。
- 未对运行中的 3210 实例做 smoke、restart、写操作或部署。
- 上述已执行命令中 skipped 0、failed 0；唯一失败记录是旧回归第一次启动 Chrome 前的 PATH 错误，修正环境后完整重跑通过。

## 11. 当前限制与未接线项

### 11.1 已实现但仅为明确的 prototype / demo

- Tutor 是确定性本地文本，不是 LLM。
- Course Builder 是确定性模板生成，不是模型生成。
- Code cell 是白名单教学解释器，不是任意 JavaScript / Python 执行环境。
- Workflow graph 是可检查的前端演示图，不执行、不持久化、不读 Run 推断定义。
- Research、Activity、Inbox、Documents/Code/Video companion 有大量 illustrative 内容，界面均有显式标识。
- 壁纸只是可选增强；`/api/wallpapers` 失败时纯主题背景仍完整。

### 11.2 真实 Owner / 数据尚未接入

- 新 `redesign.html` 尚未消费现有 Phase 1 hierarchy endpoint 作为 Catalog 主数据源。
- Learning 的状态/证据目前仅写 `localStorage`，不写 University OS。
- Course requirements、course profiles、learning outcomes 没有绑定真实 UOS Owner 写路径。
- Materials 只保存本地文件 metadata；没有上传、持久对象存储、解析、索引或 citation extraction。
- PDF 搜索输入只保存 term；没有 PDF 文本提取/全文搜索。
- Research 页面不是 University OS Research 的实数据写界面。
- Code / Documents / Video 没有权威 Owner，因此只呈现 Proposed Companion，不提供 mock project 或 write action。

### 11.3 数据一致性边界

- v1.3 state 与旧 Workbench / UOS 真实状态是两套当前数据面，尚无双向同步。
- 主题 `state.preferences` 与 `planner-theme` 双写用于兼容；后续若统一 prefs API，应明确唯一 authority。
- `localStorage` 清理会丢失本地 builder/course/evidence/annotation 状态；这不是 durable owner record。
- PDF `blob:` URL 只在页面会话有效；刷新后保留 metadata/note，但不保留文件字节或预览。
- mobile drawers 有明确开关与响应式布局，但尚未加完整焦点陷阱；长列表键盘导航仍值得后续专项验收。

## 12. 需要 Owner 确认的问题与后续前置条件

### 进入 Project Workspace 重构前

1. 新 `redesign.html` 与旧 `workspace-hub` 谁是待替代的 canonical UI？上一阶段批准 `workspace-hub` 为 future canonical Task Workspace；本轮新壳是平行规范实现，需要确认迁移路径与最终收口位置。
2. Catalog 的真实主数据契约：直接复用 Phase 1 `/api/workspace/hierarchies`，还是先定义 UI read-model adapter 将现有 hierarchy response 映射进 `v13` View Model？
3. 默认 `/` 是否保持指向 `redesign.html` 直到真实 owner adapters 完成，还是限制为设计审查入口后再切回？

### 进入真实 Learning 接线前

1. Course Offering / Course Profile / Requirement 的 authoritative owner 与 write command。
2. Learning evidence（Viewed / Practiced / Demonstrated / Needs Review）是否由 UOS ledger 持久化，schema 与 revision/freshness 字段是什么。
3. 本地 PDF / Markdown 的 material owner、对象存储、解析器、citation locator 与 annotation owner。
4. Tutor 和 Course Builder 的 provider、scope、permission、receipt、provenance，以及 AI 生成内容与教材原文的显示规则。
5. Course Builder Accept 是否必须经过 Owner Proposal/HITL，还是可写用户私有 Learning draft。

### 进入 Workflow / Companion 前

1. Workflow Definition owner、执行队列、版本、invalid graph 规则与 publish path。
2. Code / Documents / Video 的权威 Owner 与最小 read contract；未连接前继续保持 Unavailable。
3. Companion Sidebar 是否就是最终方向，或某个领域需要原生编辑器；本轮按“优先 Companion Sidebar”实现 preview boundary。

## 13. 停止点

本轮停在 v1.3 前端实现与验证。没有 commit、push、merge 或 deploy；没有自动进入完整 Project Workspace、Task Workspace 统一、真实 Owner 接线或 Code/Video/Documents 数据建模。

等待 Owner 检查实际运行截图与新壳后，再决定是否接线、替换旧 Workbench、提交到 `frontend/task-first`，或进入下一阶段。
