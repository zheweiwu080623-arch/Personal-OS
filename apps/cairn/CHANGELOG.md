# 更新日志

应用内版本以 **Vol** 命名；对外发版从 v1.0.0 起同时用 `v1.0.x` 的 GitHub tag
（两者的对应关系每一条都写在标题里）。每次更新后在此记录，并在应用中同步版本号。

> **注意**：本仓库原名 **Planner**，**v1.0.0（2026-09-28）起对外统一叫 Cairn**。
> 下面的历史条目保留了当时使用的旧名，没有回改 —— 包括代码里的 `PLANNER_*` 环境变量、
> 数据文件 `codex-planner.db`、契约 `planner-*.v1`、macOS 的 LaunchAgent `com.cairn.planner`
> 与 Windows 外壳 `PlannerShell.exe`。
> 想知道"为什么还留着旧名"，看 [README.md](README.md) 开头「命名」那一段。

---

## 未发版（工作区）

### G2-R3 / G1-H：Research & Learning 日常可用性（2026-11-23）

- 研究页新增 Portfolio：一个正式 Project、RQ1–RQ4 中文方向卡，以及独立的
  `Task-Adaptive Evaluation for Agent Analysis` 候选想法；
- 新增中文 Research Guide 与 14 步 Start Research 路径；复用现有问题、文献、假设、协议、
  数据集和审批状态，不重复要求填写；
- 旧 G2-R0 v1 planned Run 保留为历史，另建 Protocol v3
  `WAITING_FOR_APPROVAL` Run Plan；Monitor 只显示真实阶段，Results Viewer 在真实 Run 前保持空；
- 13 篇已有论文全部增加中文阅读卡、Tier A/B/C、存证页/节、精读问题、RQ 关联与独立阅读状态；
- 第二研究方向增加 source-verified exploration brief；FairJudge 的 ICML 收录说法保持未核实，
  未把公开 preprint 元数据冒充正式发表；
- Learning 项目页将 Activity / Evidence / Mastery 分开，显示完成条件、掌握依据、不确定性、
  unknown/needs-review topics 与单条带 reason 的 next action；
- 修复遗留 OPEN Session 导致开始学习时弹出
  `another study session is already open; resume or end it first` 的 bug：学习项目页集中列出所有
  未结束会话，提供继续/结束入口；跨日超过 24 小时的会话标为 `CANCELLED`，不计入学习时长、
  不生成 Evidence；
- Evidence coverage 明示 Unit 分子/分母且 `not_mastery`；移除时间加权/任意掌握百分比展示；
- 新增 Learning 使用说明、Research 操作指南与 December 15 readiness checklist；
- 未写入演示 Activity/Evidence、未下载 LongMemEval-S、未启动实验、未调用付费模型或 DSH。

### G2-R2：RQ3 检索实验工程与运行准备（2026-11-22）

- 新增四种确定性检索方法：lossless-history BM25、structure-guided event/entity index、fixed
  equal-weight RRF hybrid 和只读取 query-text features 的 deterministic router；
- 四种方法共用 parser、`unicode-lexical-v1` tokenizer、8192 evidence-token budget、binary
  evidence-session NDCG@10 / Recall@5/@20、group-aware 5-fold 与 2,000-replicate bootstrap；
- router 显式拒绝 answer、evidence ID、question type、question ID 和 fold label，并把 features、
  选择与理由写入 trace；
- 新增可恢复、size/SHA-256 校验的 LongMemEval-S downloader；S/M/V2 大文件均未下载；
- Research Hub 显示 protocol freeze、download gate、approval gate、四种方法、dataset hash、git
  commit、artifact count 与 log ref，不把 TEST_ONLY fixture 或 PLANNED run 冒充结果；
- Run Readiness Memo v7 发布为 20 页 A4 PDF；协议仍 v3 DRAFT，Run 仍 PLANNED。

### G2-R1：文献深化、Benchmark 审计与问题收敛（2026-11-22）

- 修正 Research 计数语义：导入文献、已检查全文、仅元数据、搜索候选分别计数；浏览器隔离测试
  中出现的 8 篇记录已定位为“7 篇真实笔记 + 1 篇测试中导入的元数据”，不再与持久库混淆；
- 新增持久化 `literature_candidates`，搜索命中不再冒充已导入论文；
- 现有 7 篇论文补齐 preprint / under-review / accepted / peer-reviewed-published 状态；A-MEM
  的 PDF form extraction 警告写入该论文的 extraction limitation；
- 新检查 6 篇来源：Harness the Memory、Memora、Agent Zero Memory、StructMemEval、
  LongMemEval-V2 与 memory survey；13/13 文献记录均有结构化笔记和页码证据；
- LongMemEval 审计区分 Oracle / S / M：Oracle 只作 diagnostic/upper-bound，S 作为候选主 benchmark，
  M 作为后续 stress test；LongMemEval-V2 因 1.2 GB trajectories、5.9 GB screenshots 和
  9B reader / 8B embedding 要求，当前标记为 `NOT_FEASIBLE_CURRENTLY`；
- 三个原问题全部重评，保留版本历史并新增 workflow-state 方向；推荐 RQ3 的 reader-free、
  fixed-budget retrieval routing 小型 pilot，但协议仍为 DRAFT，未下载 S/M、未运行实验；
- 新增 Research Decision Brief 生成与 PDF 外部发布路径，继续保留 3 个既有 Memo 版本。

### G2-R0：Research Workspace、文献桌与可复现实验基础（2026-11-22）

- 新增独立 **研究** 页面，与 Learning 分离：研究总览 / 文献桌 / 问题实验室 / 实验工作室 /
  结果与写作；
- Cairn 继续拥有公开来源发现与原始 provenance，University OS 成为 Research Project、文献
  笔记、Claim、Research Question、Gap、Hypothesis、Dataset、Protocol、Run、Memo 与 publication
  的唯一 writer；
- 初始 `Agent Memory & Context Continuity` 项目读取 7 篇真实 arXiv 全文，保存稳定 ID/version、
  full-text hash 与精确页码/章节引用；
- 创建 3 个候选问题、2 个候选 gap、3 个竞争假设与 Claim–Evidence Matrix，全部保留待用户决定；
- 使用 MIT 授权的 LongMemEval cleaned oracle 数据集快照，记录 500 条记录、schema、snapshot date
  与 SHA-256；实验协议保持 DRAFT，未执行任何实验；
- Research Memo 从真实记录生成并复用 Markdown/KaTeX/PDF 管线，发布为版本化 Research PDF；
- 历史 Phase 3 research runner 保持 **BLOCKED / INVALID_EXPERIMENT**；新 Run Registry 复用其
  provenance 字段但不重用历史合成结果。

### G1-G：聚焦教学、TOEFL Pack、外部 PDF 与官方 QQ 资料接入（2026-11-21）

- Study Workspace 收敛为一个 contextual composer，自动路由 Tutor / Examiner / Mapper；
  Tutor 只返回当前问题相关教学，不再把整本 Handbook 塞进聊天区；
- Tutor 上下文包含当前 Unit、近期 Activity/Evidence、未解决问题、相关资源、Examiner 反馈和
  Handbook 段落；中文优先并保留英文术语、公式与代码标识；
- `加入讲义` 显式创建新 Handbook 版本，旧版本不覆盖；Examiner 反馈后显示一条带证据、
  理由、预期效果和审批要求的自适应下一步；
- `英语与 TOEFL` Domain 增加 source-first TOEFL Pack，四科状态独立，目标/日期/基线缺失时
  保持 UNKNOWN；官方来源实际检索与 inspection state 可在页面查看；
- Handbook 外部 PDF 发布采用原子版本文件、`latest.pdf` 和 SHA-256 回执，默认位置为桌面
  `Learning Exports`；
- 学习资料页增加官方 QQ Bot 接入状态、owner pairing 与 Pending Material Inbox；
  文件先进入 Cairn durable intake，再由用户显式归入 UOS 项目/单元；
- 新增 TOEFL Pack、外部资料、PDF publication 与 learning adaptation 的版本化契约。

### G1-E：Learning 日常记录、内容可靠性与统一公式渲染（2026-11-20）

- 任意 Learning 页面增加 `+ 快速记录` 与 `Ctrl+Shift+L`；一句话自动提取项目/单元、时长、
  Activity 类型、理解点、待复习点与下一步，一次确认持久化 Activity + Evidence；
- Quick Capture 支持修订、项目/单元纠正、revision history 和 Workflow 状态撤销；
- 本地 bundled KaTeX + marked + DOMPurify，统一渲染 Tutor、Examiner、Handbook、Evidence、
  Blueprint 与 PDF；HTML 被 sanitize，错误公式安全降级；
- 课程从通用占位 Unit 扩展为 4 个具体 Unit，Domain 也扩展为可执行路径；
- 资源状态区分 DISCOVERED / RETRIEVED / PARSED / INSPECTED / MAPPED；
- 16 份课程材料完成 bounded inspection；原有 GPT Handbook 幂等导入讲义库；
- Study Workspace 增加答案提交给 Examiner 的 Evidence → rubric feedback 闭环。

### G1-D：课程生命周期、八项目组合与 Learning UI 简化（2026-11-20）

- Learning 主导航收敛为：学习总览 / 我的课程 / 长期学习 / 学习资料 / 讲义库 / 学习评估；
- 新增 Course Profile、学期 Course Offering 与长期 Learning Domain；首轮幂等建立 4 门 FA26
  课程和 4 个长期领域；
- 新增单门/批量快速添加课程、资源匹配、同课程跨学期复用、结课检查与归档；
- 课程材料清单改为按课程轮转采样，避免前 80 条耗尽配额后整门课程消失；
- 课程详情拆为概览、计划、资料、讲义、评估、历史；学习工作区提供单元路径、阅读与上下文
  Tutor / Examiner；
- 正文改为高对比不透明面板，移除任意百分比进度和正常页面的内部 ID；
- 自动生成 GPT 项目关联到 ENGR1010J 与 AI 与 Agent，不作为第九张顶层课程卡。

### G1-B：自然语言 Learning Project 自动建项与 Study Handbook（2026-11-19）

- 意图路由区分普通 Tutor 问题、Examiner 考核、系统学习需求和项目修订；普通问题不会创建项目；
- 系统学习需求进入可恢复四阶段流水线：上下文 → Mapper 蓝图 → 实际课程资源检索 →
  Tutor lecture-style handbook；
- 蓝图包含过去/现在/未来连接、可观察结果、基线诊断、自适应轮次、实践、退出标准、
  workload 与 `UNKNOWN`；
- Cairn 使用现有课程资料接口返回稳定 source ref，并保存检索/审查状态与 round mapping；
- handbook 为版本化 Markdown/LaTeX artifact，按轮次组织教学内容、推导、代码/示例、练习与来源；
- 用户可以逐节查看、移除资源、修改标题/节奏、请求 Mapper 修订，只有批准后才创建正式
  UOS Project / Unit prerequisites；
- compiled prompt 与三套长期角色提示词不再出现在 Learning UI 或 Cairn API 响应；三套提示词
  保存在内部文件 `work/ops/prompts/LEARNING_ROLE_PROMPTS.json`；
- 生成阶段失败会持久化，资源失败恢复不会重复 Mapper；真实模型与隔离浏览器流程均完成验证。

### Learning Prompt Compiler：自然语言 → Tutor / Examiner / Mapper（2026-11-19）

- 统一 Learning 增加“学习对话”：用户直接提问，本地确定性编译任务类型、目标、深度、
  prerequisites、Evidence 引用与角色；不需要手选长篇 Prompt；
- Tutor / Examiner / Mapper 三套角色分别版本化；混合“先教后考”使用明确的两阶段角色，
  不把教学回答冒充独立评估；
- 编译器检索请求相关的 Project / Unit / prerequisites / Evidence / 资源引用；没有证据时
  一律 `UNKNOWN`，不编造 learner level；
- 最终请求由角色层、typed LearningTaskSpec、检索上下文、原始消息四层组成；内部保留完整
  trace 与修正历史，但 compiled prompt 不暴露在 UI 或 Cairn API 响应；
- “发送给 Agent”复用现有 University OS Agent Gateway，一次主模型调用；runtime 不可用时
  保留真实失败状态，不生成本地假答案；
- 原始消息与 compiled task trace 落入 University OS，Cairn 重启后仍可恢复。

### 学习区与课程辅助合并为统一 Learning 工作区（2026-11-19）

- Cairn 主菜单只保留一个 **学习** 入口；原 `course-assist-view` 使用
  `nav:false + merged_into:"learning-hub"` 隐藏，旧链接自动跳转，不删除原功能；
- 学习页现在有三段连续区域：**学习项目**（University OS 的真实 Project / Unit /
  Session / Evidence）、**学习地图**（原知识树、诊断、路线、资料地图、自检和 Prompt）、
  **课程与巩固**（原课程辅助整页）；
- 新增 `/api/learning/*` 受限桥：前端不提供路径或任意命令，Cairn 只用固定 argv +
  stdin 调 University OS 的 `learning api`；Learning 数据唯一 writer 仍是 University OS；
- 项目、单元、前置关系、学习会话、原始回答/笔记、Evidence、暂停/继续/完成与重启持久化
  均通过真实浏览器验收；课程目录与命名设置仍在统一页右上角「⚙ 功能设置」；
- 内部执行提示词保存在 `work/ops/prompts/`，不进入 Cairn UI、API 响应或前端模块。

### 课表核对：平台上有这门课、课表里没有 → 主动报出来（2026-10-12）

> 用户报的问题：「大学生心理健康与形势与政策课从没出现在 Cairn 上」。
> 两条原因，都不是"没连上"，而是**课表是手工导入的静态表、没有任何机制去比对**：
> ① 学校 09-21 给 2026 级**配课**了 PSY1202 大学生心理健康（Canvas 当天就有），
> 课表里一条都没有，一个多月没人发现；
> ② MARX1205 形势与政策的周次被写成了**另一个教学班**的（S1 的 5/8/11/14，而本人是 S2 的
> 6/9/12/14）—— 因为当时拿学院总表里"1 班"那一行覆盖了本人选课网的数据。

- `lib/schedule-audit.mjs`：把「Canvas 上有课的课程代码」与「课表里出现过的课程代码」对一遍。
  **只读**：不猜时间、不改课表（时间只能以学校课表 / 选课网「我的课表」为准）；
  线上课（`PUM1201`）在跳过清单里；教室缩写（`DXY311`）不会被误认成课程代码；
- 后台心跳新增 `schedule-audit` 作业：启动 3 分钟后先查一次，之后**每 24 小时**一次；
  缺课就写一条通知（同一批课只报一次，不推手机、不弹窗）；补上了会记一行"课表已补齐"；
- `GET /api/schedule-audit`：随时只看一次核对结果（只读接口，不写任何东西）；
- `tests/schedule-audit.test.mjs`：用真实课程代码复现 PSY1202 那个场景 + 边界（跳过清单 / 多 section / 取数失败如实返回）。

---

## v1.2.0（应用内显示 Vol.2.6）· 2026-10-11 · 平板连不上能自查自修 / 不插线传文件 / lab 截止时间进任务 / 壁纸按风格轮换 / 新增「学习区」

> 编号说明：这一版是**功能版**，对外从 v1.1.0 走到 **v1.2.0**，应用内显示对应
> **Vol.2.6**（上一版 v1.1.0 = Vol.2.5，2026-10-02 的能力搭建）。
> 下面五块按"用户先遇到什么"排：先解决"平板连不上"，再是"跟平板传东西"，
> 然后是"截止时间没进任务"，再是"壁纸排序"，最后是新加的一整页。

> 公开发布修订：学习区改为不含个人计划与私人项目名的通用模板，并补充
> v1.2.0 发布说明。功能边界不变，仍为只读模块。

### 一、平板/手机连不上 Cairn：能自查、能一键修、还能让电脑开热点（10-08）

> 真实处境：服务在跑、端口也在听，可平板就是打不开，界面上一点提示都没有。
> 根因（实测）：Windows 把每个 Wi-Fi 判成「专用 / 公用」，而防火墙规则**只在它覆盖到的
> 网络类型上生效** —— 校园网（实测 SJTU WLAN）被判成**公用**，于是包在防火墙那层就被丢了。

- `lib/net-check.mjs`：读出"当前网络是什么类型""那条放行规则覆盖哪些类型"，
  用一句人话说明**能不能连、为什么不能、下一步做什么**；
- `GET /api/mobile/network` 看判定，`POST /api/mobile/network/fix` 需要时用**一次管理员确认（UAC）**
  把规则扩到所有网络类型（**只动这一条规则、只开 3211**，别的一律不碰）；
- `lib/hotspot.mjs` + `GET|POST /api/mobile/hotspot`：**让电脑自己开一个热点**给平板连。
  校园网会把同一 Wi-Fi 里的设备互相隔离，绕开它最省事的办法就是不经校园网的 AP：
  电脑连校园网 → 开移动热点（ICS/NAT，平板照样能上网）→ 平板连电脑的热点，
  地址固定在 ICS 网段（通常 `192.168.137.1`），平板那条链接加一次主屏幕就不用再改；
- 实测（本机当前环境）：`/api/mobile/network` 判「放行规则覆盖到位（SJTU 公用网络）」、
  3211 在听；热点 `supported: true`、当前 `state: off`（按需再开）。

### 二、跟平板互传文件，不用插线、不受邮件 20 MB 限制（10-08）

- `lib/mobile-files.mjs` + `/f/<token>/`：平板浏览器打开就能**下载电脑目录里的文件**、
  **把平板的文件传回电脑**、看列表（中文/空格文件名用 URL 编码也认）；
- 边界写死在这一层：token 不对**一律 404**（连"这个路径存在"都不告诉外面）；
  **只在一个目录里读写**，不递归、出不了目录；隐藏文件（`.` 开头）既不列、也不许传
  （免得碰到 `.git`、凭据文件）；单文件默认 ≤ **50 MB**（硬上限 200 MB），超了回 **413 且不落盘**。

### 三、lab 的截止时间终于进了任务（10-05）

> 用户报的问题：「大部分 assignment 的 deadline 完全没有显示在我的 cairn 上」。
> 两条原因：① Canvas 上**有** `due_at` 的作业被"通知类来源"那条分支提前吞掉了；
> ② ENGR1010J 的 lab 在 Canvas 上**根本没有** `due_at`，截止时间只写在每份讲义 PDF 正文里。

- `lib/lab-deadlines.mjs`：从讲义里摘截止时间。三条纪律 ——
  **要有语义词**（"截止/到期/提交"与**完整日期**出现在同一小段里才认）、
  **抽不到就说抽不到**（返回 `ok:false` + 原因，绝不猜）、**没有年份的 `10/16` 一律不认**；
- `lib/lab-stack.mjs` + `GET /api/lab-deadlines`（上次结果）+ `POST /api/lab-deadlines/run`
  （立刻扫一次，`{"force":true}` 跳过 6 小时节流）：扫讲义 → 建/更新任务，幂等，DDL 倒计时与提醒自动接上；
- 顺手改掉主程序里**一行顺序**：Canvas 上确实有 `due_at` 的作业现在会正常进任务。

### 四、壁纸按颜色风格分成 P5R / P3R 两类轮换（10-09）

> 用户原话：「把壁纸按颜色风格分类为 P5R 与 P3R 风格，并分类轮换。」

- `lib/wallpaper-style.mjs`：**不靠文件名猜，真的去看图** —— 静态图与 Wallpaper Engine 的
  preview 交给 ImageMagick 取主色直方图；只有视频的先 ffmpeg 抽第 1 秒一帧再取色；
- 判定按**主色加权投票**（饱和的颜色说话更响）：红系（色相 330°–360°/0°–25°）→ `p5`，
  蓝系（180°–265°）→ `p3r`，两边都不明显 → `other`；
- **手工标注永远优先**：格子上点一下就能改，改完不再被自动分析覆盖。

### 五、新增「学习区」页（learning-hub，10-05）

> 触发（用户原话）：「以此为基础补全我的学习框架并将其添加到我的 cairn 中，
> 查看应该添加到哪个区域，如果哪里都不合适就新增一个学习区…（目前除了技术方面、
> 视频剪辑、电吉他、羽毛球都是重要的学习内容）」。

### 判定：现有区域都装不下

- `养成`页管"每天做没做"（打卡 / 连续天数 / 里程碑）；`课程辅助`页管"这个学期的课件"；
- 两者都装不下**跨年份的知识树、学习路线、资料地图与自检机制** ⇒ 新增一整页。

### 新增「学习区」

- `modules/learning-hub/`（`kind: view`，导航名「🧭 学习区」）：知识树 / 能力诊断 /
  学习路线 / 资料地图 / 项目驱动 / 每周计划 / 学习循环与检验 / 三个可复用 Prompt / 非技术线，
  共 9 个标签页；**只读**，不写库、不碰文件、不联网、不发通知。
- `docs/LEARNING_FRAMEWORK.md`：同一份内容的长文版（可复制、可打印），页面上有直达按钮。
- 非技术线单列：视频剪辑(MAD) · 电吉他 · 羽毛球 · 新事物探索 · 坚持学习——同样按"一个最小闭环"要求。

### 工程与验证

- 新增 5 套测试：`tests/hotspot.test.mjs`（热点状态机，不真开热点）、
  `tests/mobile-files.test.mjs`（上传/下载/越界/超限）、`tests/net-check.test.mjs`
  （网络类型 × 规则覆盖的判定表）、`tests/wallpaper-style.test.mjs`（色相投票）、
  `tests/lab-deadlines.test.mjs`（讲义摘句：认哪些、拒哪些），另外补强了
  `tests/wallpapers.test.mjs` 与 `tests/calendar-dayweek.test.mjs`；
  **跨平台子集（CI 入口）从 121 套涨到 126 套**；
- 全套 **122/122 通过**；CI 在 ubuntu / macOS / Windows × Node 22/24 上全绿
  （外加三个"真的把服务起起来打接口"的 job）；
- **顺手修掉一条测试自身的毛病**：`tests/mobile-files.test.mjs` 的临时目录以前直接用系统目录、
  忽略 `PLANNER_TEST_TMP` —— 在"系统临时目录只读"的受限环境里它必红（本机复现，
  125/126）。现在按仓库统一约定走 `PLANNER_TEST_TMP || 系统临时目录`，126/126。

---

## v1.1.0（应用内显示 Vol.2.5）· 2026-10-02 · 能力搭建的三条路：不用"在平台上写代码"也能加能力

> 编号说明：这一版是**功能版**（新增能力搭建的一整套路），所以对外从 `v1.0.x` 跳到 **`v1.1.0`**，
> 应用内显示对应 **Vol.2.5**。上一版是 v1.0.1（Vol.2.4）。

> **触发**（用户原话）：「关于 cairn 的能力搭建模块，有没有什么更简单的能力搭建方式可以尝试的，
> 感觉现在的状态——直接在平台上写代码还是有点折磨」。
> 诊断下来的结论：难的从来不是"写代码"，而是**它被放在唯一的入口上** ——
> 素材栏只有 10 条能力且全挤在课程域，图上没有"如果…就…"，
> 编辑器只是一个没有高亮、没有补全的文本框。所以这一版不改进编辑器，改入口。

### 台阶 0：能力就是文件 —— 别在浏览器里写

- 「能力搭建 → 🛠 开发 · 能力」新增「**打开能力目录**」与「**重新扫描**」，并把完整路径写在页面上；
- 明说清楚：平台**每次读取都会重扫**这个目录，用 VS Code / Codex 改完文件回来点一下即可生效，**不用重启服务**；
- 浏览器里的代码框从"唯一入口"降级为"兜底入口"。
  新增 [docs/WRITING_A_CAPABILITY.md](docs/WRITING_A_CAPABILITY.md)（三条路怎么选、契约、边界）。

### 台阶 1：能力也能由能力拼出来（复合能力）

- 新增 `<数据目录>/capabilities/<id>.json`：`{ meta, flow }` —— **一条能力 = 一张小图**，
  一行 JS 都没有（`lib/capabilities/user.mjs` 的 `validateComposite` / `normalizeComposite` /
  `saveUserCapabilityFlow` / `runUserCapability`，执行复用 `lib/flow.mjs`）；
- 「能力搭建」的保存区多一个「**存成新能力**」：**同一张图**既能存成功能，也能存成能力，
  存出来的能力当场进素材栏，可以像自带能力一样被拼进别的图（也可以嵌套，复合能力调复合能力）；
- 安全线：id 不许和自带能力重名、图里引用的能力必须真存在、**不许直接调自己**，
  两条互相调用时靠宿主的**层数护栏**（第 8 层）停下并明确报错
  —— 校验不过的能力**不会留在盘上**（否则能力清单里会一直挂一条坏的）；
- `permissions` 可以不用手写：一律**从图里引用的能力推导**。

### 台阶 2：七条通用原子 + 图上的"如果…就…"

- 新增 7 条**通用原子能力**（登记表 10 → **17** 条）：`http.get`（只认 http/https、有超时与大小上限、
  失败如实返回而不是抛）、`json.pick`（`a.b[0].c`）、`text.template`（`{{路径}}`）、
  `text.split`、`text.extract`（正则捞内容）、`csv.parse`、`logic.each`（逐条调用另一条能力，
  有 200 条上限、不许调自己；`$item` / `$item.字段` / `$index` 会在每一条上换掉，
  路径"能对上多长就对多长、对不上就退回来"，所以 `file-$item.title.md` 这种写法是对的）；
- **节点条件**（`when`）进了能力图：`$pick.count`、`$pick.count > 0`（`>= < <= == != contains matches`）
  或完整 JSON。**条件不成立 = 安静跳过**（标 `⏭`、不产生动作），而且
  **"上游没跑 ⇒ 下游自动也不跑"**会传下去，不用给每个下游重写条件；
  坏正则在运行时明确失败并点出是哪个节点（坏 op 在保存前就被 `validateFlow` 拦下）；
- 界面上每个节点多一个条件输入框（虚线 = 没条件，写了变实线）；试跑结果里显示谁被跳过、为什么；
- **示例模块** `modules/web-fetch-flow/`（取接口 → 取字段 → 拼一句话 → 条件通知），
  四个节点、零 JS，顺便当"换成你自己的接口"的模板。

### 工程与验证

- 新增三套测试：`tests/capability-atoms.test.mjs`（七条通用原子，`http.get` 打**本机临时服务**，不联网）、
  `tests/flow-conditions.test.mjs`（条件求值 + 跳过传播 + "运行期才发现的坏正则"）、
  `tests/composite-capability.test.mjs`（复合能力：校验 / 存读 / 嵌套 / 互相调用不死循环 / 四个接口）；
  并把界面守卫补进 `tests/flow-builder.test.mjs`（条件框、存成能力、打开目录、条件语法解析）；
- **顺手补掉一个早于本次改动的问题**：重打体验包时隐私体检抓出 4 个文件里有另一个项目的名字
  （`server.mjs` / `docs/MAIL_BRIDGE.md` / `lib/routes/local-drop.mjs` / `tests/local-drop.test.mjs`）。
  「本机备用投递口」的来源标识从旧名改成中性的 **`mail-bridge`**（这个值会显示在通知页的"来源"上），
  注释与文档一律改说"外部邮件桥"；那条**跨项目的接线守卫**改成读环境变量 `CAIRN_MAIL_BRIDGE_DIR`
  （指不到就如实 SKIP），不再把对侧路径与名字写死在仓库里。
- 顺手把四处**钉死数字**的守卫改成"按关系断言"（`capability-host` / `capabilities` /
  `settings-dev` / `function-capability-split`），因为登记表从 10 条长到 17 条 ——
  改的是断言口径，不是放宽标准：该拦的（id 规则、一对一文件、权限词表）一条没动；
- 跨平台子集 **112/112 通过**；整体回归 **120/121**（唯一一条是桌面体验包还没重打，与代码无关）。

### 下午追加（台阶 A/C）：能力登记表**同时就是"给模型的工具表"**

> 起因：观察 jAide 的插件能力（22 个插件 / **63 个工具**，公开接口全量抓取）。
> 它的长处不是架构，而是**插件直接把工具声明给模型调**（`tools[]` = name + description + inputSchema）
> 与"一次校园统一登录打通 63 个校园服务"的分发面；而它的写操作只是靠描述里一句
> "请先与用户确认"兜底 —— 那正是 Cairn 不打算学的地方。
> 结论：**只借它的"能力=工具"这一层，不借它的"把写操作交给模型"**。

- `capability.v1` 新增可选 **`model: { description, expose }`**：
  `description` 按"**什么时候该用它**"写（像 skill 的触发条件，不是"它是什么"）；
  `expose` 三档 —— `none` / `tool` / `tool_with_confirm`，**不写就按 kind 推**：
  `read`/`compute` → 可直接调，`write`/`outbound` → 只能拿计划（17 条能力各写了描述，
  `logic.each` 显式 `none`：它只能用在图里）；
- 注册表新增 `modelTools()` / `exposeOf()` / `modelDescriptionOf()` / 工具名与能力 id 的双向映射
  （能力 id 里不许有下划线 ⇒ 点分与下划线别名**一一对应**，不会撞）；
- 两个新接口：`GET /api/capabilities/model-tools`（自动生成的工具表）、
  `POST /api/capabilities/invoke`（调一条能力；**写类只回 `requires_confirmation` + 计划**，
  `expose=none` 直接 403）—— 这条"只给计划"由服务端保证，不靠提示词；
- MCP 服务器（`bin/cairn-mcp.mjs`）现在 `tools/list` = 五个固定只读工具 + `cairn_cap_*` 能力工具
  （**从运行中的 Cairn 现取**，服务没起就只给五个固定工具，不编造）；`tools/call` 走上面那个接口，
  写类会回一句"这一步是写操作，现在只产出计划、还没有执行"；
- 自写 / 复合能力也自动进工具表（说明取自它的 `notes`，想细分就在文件里写 `model`）；
- 文档：`docs/CONNECT_AGENTS.md` 补了"能力=工具表"与三档口径；
- 测试：新增 `tests/capability-model-tools.test.mjs`（26 条：默认推导 / 显式覆盖 / 工具表 / 双向映射 /
  读类直回产出 / 写类只回计划 / `none` 被 403 / 自写能力也进表 / MCP 两端的列表与调用 / 服务没起时的降级）；
- **顺手把主程序拉回护栏内**：能力层与能力搭建的接线搬进新增的 `lib/capability-stack.mjs`
  （`server.mjs` 2102 → **2097** 行，重新进 `<2100` 闸门）；
- 三处**守卫按新语义更新**（不是放宽）：MCP 那条从"工具里不许出现写操作字样"改成
  "MCP 层自己不写 + 只允许一个 POST 出口（正是那条只给计划的口）"；
  "路由层不许写死能力 id"改成**不看注释**（注释里举例子不算）；
  能力搭建/复合能力那两条从"查主程序"改成"查主程序 + 新 stack 各一处"；
- 跨平台子集 **119/119 通过**（套件数从 112 涨到 119：同时包含另一个会话新加的 anki / dashboard / job-runs 等）。

### 下午追加（台阶 B/D/E）：知情同意、本机停用、包内清单

- **B 知情同意**：`module.json` 新增可选 `privacy`；不写就由权限 + 数据面**自动生成一句人话**
  （`这个功能会：要访问互联网、发本机通知。`），在**安装预览**、**`/api/modules`**、
  **设置 → 功能页**（那条 `🧾 …`）三处显示 —— 以前只有 `fs:write:data` 这种代号可看；
- **D 本机停用/隔离**：`<数据目录>/capabilities/_disabled.json` 记停用清单
  （**不做远端黑名单** —— Cairn 本地优先、没有账号，远端开关没必要）。
  停用后：不进素材栏、**不进给模型的工具表**、图执行与直接调用都会**明确报"已被停用"**
  （不是静默不跑）；界面上在「🛠 开发 · 能力」里一键停用/启用；
- **E 包内清单**：新增 `lib/module-package.mjs`；`mod pack` 往包里塞 `MANIFEST.json`
  （每个文件的 sha256 + 字节数 + 能力 + 权限 + 那句人话），`mod install` **逐文件核对**，
  对不上就**拒绝安装**（要装得显式 `--force`）；老包没有清单也照装，只是会如实说一句；
- **顺手修掉一个 CLI 老问题**：`bin/cairn.mjs` 的 `bad()` 以前只打印、**不改退出码** ——
  任何失败都以 0 退出（脚本里 `mod install ... && next` 会误判成装成功了）。现在失败一律退出码 1；
- 文档：`docs/CONNECT_AGENTS.md` 与 `docs/WRITING_A_MODULE.md` 补了对应说明；
- 测试：新增 `tests/privacy-disable-manifest.test.mjs`（B/D/E 三块，含 CLI 的
  pack→install 往返、篡改包被拒、`--force` 才放行、老包提示）；
  顺带把 `tests/cli-mod.test.mjs` 里"包里三个文件"改成"三个文件 + 清单"；
- 跨平台子集 **120/120 通过**；真机复验（`work/verify_bde.mjs`）全部通过：
  停用 `push.phone` → 工具表 16→15、直接调用 403 且说清怎么恢复、别的能力不受影响 → 再启用回到 16。

### 晚上追加（把"信息 → 理解 → 行动"这条链补完）

- **两条新能力**（登记表 17 → **19**）：
  * `llm.ask` —— 问一次模型。`kind=compute`、`cost=tokens`、要 `llm:ask` 权限、**不可重放**
    （同样的问法不一定同样的话，而且再问一次还要花钱）；走的是用户自己在「数据源 → Agent 接入」
    里配的那一个（CLI 或 HTTP 由它决定）；**失败不抛**，回 `{ok:false}` 让图自己用 `when` 决定；
  * `task.create` —— 在本机建一条任务。`kind=write`、要 `data:write:tasks`（词表新增）、**只给计划**；
    只建一条、只建不改（不改/不删用户已有的任务、不替他勾完成），靠 `idempotency_key` 防重复建。
- **`task` 动作真的会执行了**：`IMPLEMENTED_TYPES` 加入 `task`，`lib/processor-executors.mjs` 新增
  建任务执行器（幂等靠 `notes` 里那行 `[幂等键]`）。README / `docs/WRITING_A_PROCESSOR.md` 的动作清单同步；
- **能力图支持"句子里的引用"`${节点.字段}`**（真机跑出来的 bug 修出来的）：以前只有"整串是一个引用"
  才会取值，所以想拼一句提示词就得先插一个 `text.template` 节点。现在字符串里出现 `${read.text}`
  会就地替换（取不到填空串），旧写法行为不变；`refsIn` 也把它算作上游依赖
  （不然"引用了排在自己后面的节点"会漏检）；
- 素材栏上标出"给不给模型调"：写类带 ⚠️（调它只给计划）、只用于拼图的能力带 🔒；
- 测试：新增 `tests/capability-llm-task.test.mjs`（两条能力的身份证 / llm.ask 的四条边界 /
  task.create 的动作形状 / 执行器真的建任务且不重复建 / 一张真图"邮件 → 问模型 → 建任务"
  以及**模型不可用时安静跳过**），`tests/flow.test.mjs` 补 `${…}` 插值的 5 条断言；
- **真机端到端跑过一次并清理干净**：一张临时图（`llm.ask` → `task.create`）真跑一次，
  模型用**用户自己配的 DeepSeek** 回了一句"待办：在下周三（10月7日）之前提交 MATH1860J 第三次作业…"，
  **任务真的进了清单**（125 → 126），同一个幂等键再跑一次**没有重复建**；随后把验证任务与临时模块都删掉，
  任务数回到 125；
- **代价**：为了把模型接成能力，主程序的能力提供者从两个变成三个（新增 `llm`）——
  `tests/capability-host.test.mjs` 那条"装配结果与手写合并逐键一致"的守卫**同步把第三个提供者算进去**
  （这正是它该干的事：加提供者就必须两边一起加，不然守卫会红）；
- 跨平台子集 **121/121 通过**。

### 这一版**没有**做的（如实记）

- `llm.ask`（让图里能直接问模型）与 `task.create`（图里能建任务）**没做** ——
  它们要给主程序加新的能力提供者（改内核接线），而这一版刻意守住"不动内核"；
- 没做完整的可视化编程语言（端口类型、子图、循环体内的多步）：那与"不再无限扩展功能"冲突，
  收益主要在演示。**"如果…就…"用的是节点条件，不是新增一个 branch 节点** ——
  两者都能表达 if/else，但条件写在节点上更容易看见"哪一步是有条件的"。

---

## v1.0.1（应用内显示 Vol.2.4）· 2026-09-30 · 托盘那三个坑修好了 + 设置页补成「该能改的都能改」

> 编号说明：对外发版从 **v1.0.0** 起用 `v1.0.x`（GitHub tag），应用内显示沿用一直以来的 `Vol.x.y`；
> 这一版对应 **Vol.2.4**。下面更早的条目保留当时的 `Vol.x.y` 标题，没有回改。

### 修掉的真问题（都是"日常用着不对劲"那一类）

- **托盘图标越攒越多**（实测攒到 3 个）：单实例只看心跳，而心跳又只由 UI 线程的定时器写 ——
  托盘一卡在"向通知区域登记图标"上心跳就停（实测停过 32 分钟），服务端看门狗据此判定"托盘死了"
  再拉一个新的，而新托盘接管时**不碰旧进程**。现在：接管时**真的收掉**更早的托盘进程；
  看门狗说的是"**换一个**"（不再"再加一个"）；心跳交给**独立线程**（UI 卡住也不停跳）；
  接管原因（进程没了 / 心跳文件没了 / 标了退出 / 心跳过期）与心跳异常都会留日志。
- **睡一觉醒来托盘"没了"再冒出来**（实测一天 5 次）：休眠时所有线程一起冻住、谁都写不了心跳，
  醒来第一次 tick 看到"过期很久"就把还活着的托盘误杀掉。现在要求**连续两次确认**（同一段心跳没动）
  才换 —— 这一类"心跳被休眠/卡顿冻住"的假死，判据必须要求连续确认，单次判定一定会误杀。
- **同名不同内容互相覆盖**：不同 TA 各发一份 `rc1.pdf` 时，以前会被统一命名成同一个名字互相顶掉；
  现在改成加 Canvas 文件号后缀并存（用户 2026-09-29 报的问题）。

### 新能力

- **设置页新增「本机」页签**：本机目录（壁纸 / 课程资料）、**本机工具**（pdftotext / pdftoppm，
  **可选**）、**计划导出格式**（Markdown / JSON / ICS 日历 / CSV 表格）。"现在用的是哪一份、
  是环境变量还是设置里配的、还是应用自己找到的"都会如实写出来；改完立刻生效、不用重启。
- **页头「⚙ 功能设置」推广到所有功能**：一页上只要功能声明了"有设置"，右上角就出现齿轮，
  抽屉按功能分段；DDL 提醒的档位 / 推手机、上课前检查的提前分钟 / 时间窗 / 推手机都搬了进去
  （卡片只留一览，**同一项设置只写一处**）。
- **PDF 读取可选接上 Poppler 的 `pdftotext`**：同一批 54 份课程 PDF，能读出来的从 **20 份 → 51 份**；
  没装这个工具时保持原样（自研抽取 + 如实标注"需要 OCR"），"零第三方依赖"的承诺不变。
- **课程材料按周进 `WeekNN` 文件夹**：新的一周下载下来自动建当周文件夹；Cairn 自己生成的
  周总结 / 学习包不进统一命名；「统一命名」也覆盖已有的 `WeekNN` 子目录。

### 工程与验证

- 新增 `tests/local-tools.test.mjs`（本机工具与导出格式）、`tests/page-gear.test.mjs`（页头齿轮），
  并改掉两处钉旧界面契约的测试（DDL / 课前检查的细项搬进抽屉之后）；
- 全套 **119/119 通过**；跨平台子集（CI 入口）**106/106 通过**（ubuntu / macOS / windows × Node 22/24）；
- 真机复验：托盘 3 → 1、接管收掉更早进程、看门狗"换一个"、心跳每 20 秒前进、
  四种导出格式都 200、课程材料 80 份 / 53 份 PDF / 标记可读 69 份（未退步）。

---

## Vol.2.3 · 2026-09-23 · 改名、入门体验，以及一份给审阅者的开发者文档

这一版做的是"**第一次用它的人**"和"**要审它的人**"两件事，外加把发布前体检清零。

### 新能力①：应用改名（在界面里改，不碰代码）

- 位置：「今日」页最上面「🚀 从这里开始」卡片的第 1 步；
- 写入 `<数据目录>/brand.json`（**`data/` 不进仓库 ⇒ 名字是本机的**，别人 clone 仍是默认名）；
- 名字清洗：去控制字符、压空白、限长 24 字；留空 = 恢复默认名（写空值而不是删文件）；
- 解析优先级不变：环境变量 > `brand.json` > 默认 —— 老的自定义方式照旧可用。

### 新能力②：入门体验（会自己打勾的清单）

- 四步：**起名字 → 连一个数据源 → 接模型（可选）→ 看一遍《它是怎么运作的》**；
- 打勾**不是"点过就算"**：前两步由服务端从真实状态推导（名字是否自定义、是否配过数据源、
  模型是否就绪）；"看过文档"只能人自己点；
- 点「不再显示」记进本机偏好，之后不再出现；接口是 `GET|POST /api/prefs`；
- 新增模块 `modules/getting-started/`（第 7 个可插拔模块，挂「今日」页最上面），
  并给模块系统补了一个"切页出口" `nav`，模块现在能正规地跳到其它页。

### 新文档③：给审阅开发者的两份文档

- **`docs/DEVELOPER_GUIDE.md`**：技术栈与选型理由、运行时组成、分层规矩、
  **九个核心环节**（连接器 / 相关度 / 重要性 / 投递 / 模块 / 凭据 / 迁移 / 契约 / 验证）、
  **逐文件代码地图**、三条主流程走查、扩展指南、失败降级与历史教训、术语表；
- **`docs/MAIL_BRIDGE.md`**：邮件桥的定位、三条接触面（发信 / 取数 / 健康状态）、
  生命周期与存活保障、数据落点、安全模型、五个离线验证脚本、冻结与边界；
- 两份文档都在应用内可读（`/docs/` 目录页加入口）；`lib/codex.mjs`、`lib/store.mjs`
  补上了文件头注释（现在 `lib/` 与 `modules/` 下每个文件都有"这是什么、为什么这么写"）。

### 发布前体检清零

隐私体检从 **8 条阻断 → 0 条**：把文档与测试夹具里的占位符改成不会误判的形状
（掩码写成"`••••` 加末四位"、示例路径写成 `C:\Users\<你的用户名>\...`、
夹具值改成 `example_* / *_0000`），**没有削弱任何真实检查规则**。

### 工程与验证

- 偏好接口从主程序搬进 `lib/routes/prefs.mjs`（主程序腾出空间，也顺带让
  "偏好"这一类读写只有一个入口）；顺手把两段接线压紧，主程序回到 **2305 行**（护栏 2320）；
- 新增 `tests/onboarding.test.mjs`（改名 / 清单 / 接口 / 模块 / 接线，共 49 条断言）：
  全套 68 → **69 套**，跨平台子集 54 → **55 套**；
- 版本号 `Vol.2.2` → **`Vol.2.3`**（README / 界面 / 契约样例同步）。

---

## Vol.2.2 · 2026-09-23 · 重要信息自动推送 + 早报/晚报邮件

主题：前三步（排序 → 日报/晚报 → 建议）都还是"**你去看**"；这一版补上"**它来找你**"，
但仍然把开关交在你手里。

### 新能力①：重要信息自动推送（**默认关**）

- 设置位置：「今日」页 → **重要信息**卡片底部的「⚡ 自动推送」；
- 规则（`lib/autopush.mjs`，纯函数）：**≥阈值**（默认 70 分）→ 进通知 / 推手机；
  一次最多 3 条；同一件事 24 小时内不重复；太远（>7 天）与已过期的不推；
- **先预览再开**：不管开关状态都给出"按当前设置下一次会推哪几条"；
- 「现在跑一次」可以立刻执行（`{"dry":true}` 只预览）；
- 执行侧独立成 `lib/autopush-run.mjs`（要碰数据库与网络），心跳里每 10 分钟才看一次；
- **自己推出去的通知不再进榜**（`source=priority`），否则会自己喂自己。

### 新能力②：早报 / 晚报邮件（各自开关，默认关）

- 每天默认 07:00 早报、21:00 晚报，把 **日程清单 + 最值得先看的 3 条 + 建议** 发到手机 / 办公本邮箱；
- 两档**各自独立**的开关、时间与发送记录（`mobile_digest_evening_*`）；
- 附件同步更新：晚报带 `evening-plan-日期.txt`；
- 界面在「数据源 → 手机与办公本 → ③ 早报 / 晚报邮件」，可分别「保存」与「立即发一封」。

### 真库踩到的坑（已修）

**通知太多会把"今天的"整段挤掉。** 库里有 295 条通知，而 `listNotifications()` 按时间**从旧到新**返回；
`collectItems()` 收满 150 条就 break ⇒ 装进去的全是 9/12 的旧邮件，
**"选 ENGR1010J Lab 组（周五 23:59 截止）"这种当天的条目根本没进榜单**（界面显示 `重要 0 / 一般 58 / 低 92`，看起来"没有重要的事"）。

修法：**先按"离现在多近"排序，再截断**，并把上限提到 200。修完同一个真实库：
`重要 2 / 一般 43 / 低 155`，榜首变成 **100 分**的「选 ENGR1010J Lab 组」，
第二位是 81 分的「Honors Mathematics II · Assignment 1」。

### 顺手做的

- 写进「未来规划」第一批 11 条（来自你自己的长期决策：TOEFL 两场、致远 ACM、密大 DD、交换窗口、
  Modular AI Agent 科研主线、MATH1860J/ENGR1010J/ENGL1000J 课程主线、证明训练节奏）；
  写完立刻见效：榜单第一名从"某封 Google 邮件"变成"选 ENGR1010J Lab 组"；
- 新增两份只读取证工具：`course_aid_probe.py`（本地课程资料）、`canvas_scope_probe.mjs`（交我学接口可达性），
  并产出一份课程辅助可行性分析（见工作区 outputs）；
- 版本号 `Vol.2.1` → **`Vol.2.2`**；
- 新增 2 套验证（`autopush` / `email-digest`）：全套 66 → **68 套**，可移植子集 52 → **54 套**。

---

## Vol.2.1 · 2026-09-22 · 日报 / 晚报（最值得先看的 3 条 + 建议）

这一版补上「重要信息」的下半段：**光排序不够，还得有人替你挑出"现在先看哪三条"。**

### 新功能：日报 / 晚报（挂在「今日」页）

| | 什么时候看 | 里面有什么 |
| --- | --- | --- |
| 🌅 **早报** | 早上（16:00 之前打开默认给早报） | 最值得先看的 3 条（带"为什么"）→ **今天的安排** → 建议 |
| 🌙 **晚报** | 傍晚之后 | 今天做完 / 没做完 → **明天的安排** → 最值得先看的 3 条 → 建议 |

- **`lib/digest.mjs`（纯函数）**：`buildBrief()` 负责"挑哪三条、怎么说人话"，
  `buildPushBody()` 出手机推送用的短正文，`buildBriefPrompt()` 给 agent 写建议；
- **`lib/routes/digest.mjs`**：`GET /api/digest`（`?kind=auto|morning|evening|both`）、
  `POST /api/digest/push`（推手机）、`POST /api/digest/advice`（agent 版建议，**只在非高峰**）；
- **`modules/daily-brief/`**：挂在「今日」页的模块（早报 / 晚报切换、刷新、推到手机、让 agent 写建议）；
  这是第 2 个挂到 `today` 的模块，也再次证明"加一个功能 = 加一个目录"。

### 三条设计约束

1. **排序只有一个定义**：日报直接复用 `lib/routes/priority.mjs` 的 `computePriority()`，
   所以「重要信息」卡片和日报不会出现两种说法；
2. **不改变任何现有推送**：定时邮件（`buildDigestText`）、日常通知、Canvas 巡检一行没动 ——
   日报/晚报要么你点开看，要么你按「推到手机」，**不会自己发**；
3. **没依据就说没有**：过期的旧公告不进"最值得先看"；没有内容就写
   "未来几天没有明确要优先处理的信息"，没有建议就写"没有需要特别提醒的"，**不硬编重要**。
   （真库实测又补了一条：**分档是"低"、又不是今明两天到期的条目不进榜** ——
   否则"GitHub 验证码"这类邮件会被当成第 2 条，榜单就废了；低分但今明到期的仍然保留。）

### 顺手做的事

- 版本号 `Vol.2.0` → **`Vol.2.1`**（README / 界面 / 契约样例同步）；
- 新增 `docs/DIGEST.md`（应用内可读），文档目录页补上入口；
- 新增 3 套验证：`digest-brief` / `digest-routes` / `daily-brief-module`；
- 跨平台 CI 从 49 套扩到 **52 套**，全套验证从 63 套到 **66 套**。

---

## Vol.2.0 · 2026-09-21 · 通用数据源适配器（RSS / ICS / JSON 接口 / 本地文件）+ 模块化收尾

这一版的主题是**"从只能接我写好的那几个来源，变成什么都能接"**，
以及为"上 GitHub、给别人用"补上必要的工程件。

### 新能力：通用数据源适配器

| 类型 | 用户要提供什么 | 说明 |
| --- | --- | --- |
| **RSS / Atom** | 一个网址 | 博客、新闻、校园公告、GitHub 更新都能接 |
| **ICS 日历订阅** | 一个 `.ics` 链接 | Google / Outlook / 教务 / 课程表工具导出的都能接 |
| **通用 JSON 接口** | 一个地址（+ 可选 Token） | 字段名可填可猜；支持列表自动定位、时间归一化、类型自动降级 |
| **本地文件导入** | 一个文件路径 | `.csv` / `.json` / `.ics`；中英文表头都会自动认列 |

- `lib/feed.mjs` / `lib/ical.mjs` / `lib/jsonmap.mjs` / `lib/localfile.mjs`：四个**纯函数解析器**（无第三方依赖）；
- `lib/connectors/{rss,ical,jsonapi,localfile}.mjs`：四个连接器，各自带**离线示例**；
- 连接器现在可以在 `meta` 里声明 `notify: true`，抓回来的内容就会进「通知」——
  **以后加新适配器不用再改主程序**；
- 数据源页从 5 个变成 **9 个**。

### 数据结构：数据版本迁移台账

- 新增 `lib/migrations.mjs`：每次改动数据库结构都有**编号、只跑一次、跑过留痕**；
- 老库启动时能自己补齐缺的列（自愈），**不用删库重来**；
- `/api/status` 增加「数据」（`数据版本 N（M/M 项已应用）`）一节，升级成功与否一眼可见；
- 迁移失败**不会让程序起不来**，但会在状态里标成警告并留下错误原因。

### 模块化（W2 续 / R4）

- 显示层（`public/viewmodel.js`）补齐 **首页 / 养成 / 统计 / 音乐 / 数据源** 五个视图的取数：
  `hubSelection` / `habitsSelection` / `statsSelection` / `musicSelection` / `codexSelection`；
- 每个视图都保留一份等价旧实现，`?vm=0` 或模块加载失败时自动回退；
- **十个视图全部走显示层**，HTML 级逐字节比对通过（外观零变化）。
- **第二个模块挂载点 `today`**：可插拔模块现在能挂到「今日」页，不再只能挂「数据源」页
  （第一个用它的模块见下）。

### 新功能：按「未来规划」排重要信息（2026-09-22）

用户要的是"根据个人未来规划与搜集信息的具体内容给出重要信息的推送"。

- **`lib/priority.mjs`（纯函数引擎）**：把「未来规划」拼成一份可比对的上下文 ——
  ① 自己写的规划文本（`sync_state.plan_goals_json`）② 里程碑 ③ 校历/考试 ④ 未来 14 天的任务与日程；
  再给每条信息打分（0–100 → 重要 / 一般 / 低），**每一项加减分都带理由**，界面能回答"为什么它重要"。
- **`lib/routes/priority.mjs`**：`GET /api/priority`（上下文 + 排序 + 规则版建议）、
  `GET|POST /api/plan/goals`（读写规划）、`POST /api/priority/advice`
  （让 agent 写分析与建议，**只在非高峰调用**，高峰或失败时回落规则版并说人话）。
- **`modules/priority-feed/`**：挂在「今日」页的模块 —— 汇总数字、"为什么重要"的理由、
  规则版/agent 版建议、以及"我的未来规划"编辑框。
- **三条判据在真实数据上修正过**（写测试 + 跑真库才发现的）：
  ① 长正文（如每日简报）会把关键词命中刷到 85~181 个 → 改成**标题×1、正文×0.4**，措辞判断**只看标题**；
  ② "逾期"一律扣 15 分是错的 → **没做完的任务逾期要加分**，纯提醒过期几天才扣分；
  ③ 历史提醒会把榜单刷满 → 只收「启用中 + 时间窗口内」的提醒（重点来源不受时间限制）。
- **不改变现有行为**：这条链路只读 + 排序 + 解释，不改推送、不动通知（`priority` 是独立开关式的下一步）。

### 新增接入方式：**沿用本机 Codex 的模型配置**（2026-09-22）

背景：用户的"agent"其实是**DeepSeek 的模型跑在 Codex 壳子里** ——
`~/.codex/config.toml` 里写着 `model_provider = "deepseek"`，指向**本机一个中转地址**，
`wire_api = "responses"`，令牌也在那份配置里。这种情况下本机**没有** `codex` 命令行，
原来的 `codex-cli` 通道只会报 `spawn codex ENOENT`。

- 新增 `lib/codex-config.mjs`：极简 TOML 解析 + 找到当前 provider（地址 / 模型 / 接口类型 / 令牌）；
- `lib/llm.mjs` 新增 provider **`codex-config`**（支持 `wire_api = responses | chat`）；
- **令牌不落库**：只在每次调用那一刻从 `config.toml` 读出来用；对外的只有掩码（`••••` 加末四位）；
- 「数据源 → Agent 接入」里可以直接选它，**不用再粘一次 Key**；
- 顺手修掉两个真问题（都是实测踩出来的）：
  ① `/api/agent/test` 原来没走"取本机令牌"的分支 → 测试报"API Key 无效"而实际能用（现在与 `askAgent` 共用同一个判断）；
  ② **推理模型的 Responses 返回是 `reasoning` + `message` 两个并列项**，早先的解析把思考过程也拼进正文，
     用户看到的是一堵"思考墙" → 现在**只取 `message` 项里的 `output_text`**，并额外加了一道
     「只取结论」的兜底（`extractAdviceText`）。
- 实测：同一份数据下，DeepSeek 经本机中转给出的建议是
  「今天先定 Canvas/邮箱连接器只自己用还是任何人可配…」「明天 09:00 前确认国家安全教育计分班并检查第三轮选课…」
  「今天打开邮件核查四、六级报名…」——**都是基于你真实数据的、能直接执行的下一步**。

### 结构：主程序开始拆分（R2，只搬位置不改行为）

`server.mjs` 从 **2654 行 → 2224 行**，拆出的三组各自单独成文件、各自有验证：

| 拆出什么 | 新文件 | 为什么先拆它 |
| --- | --- | --- |
| 壁纸与本地音乐 | `lib/media.mjs` | 自成一块；含**音乐文件的目录穿越防护**（安全边界） |
| 养成与课表校历 | `lib/routes/study.mjs` | 纯业务读写，不碰文件/网络/窗口 |
| 凭据脱敏 | `lib/credential-mask.mjs` | **安全边界**：读一律给掩码、写时带掩码回来要沿用真值、密码框留空也算没改 |
| 数据源接口（含测试连接） | `lib/routes/connectors.mjs` | 六条路径集中一处，"测试连接走的就是导入那条路径"写在文件头 |

配套：`docs/HOW_IT_WORKS.md`（**写给非程序员的技术说明**：一次点击走了哪四步、目录干嘛、
加功能要动哪、数据存在哪、怎么验证、常见改动怎么做、术语表）。

### 工程件（为发布）

- **README 首屏重写**：三分钟能看懂"这是什么、怎么跑、能接什么"；历史说明原文保留在下面；
- **数据源配置教程**（`docs/CONNECT_SOURCES.md`）：九种数据源逐个写清「要准备什么 → 去哪拿凭据 →
  每个字段怎么填 → 常见报错怎么办」，还包含"三个按钮的区别"、CSV 表头约定、JSON 字段映射怎么填、
  报错对照表、安全说明与常见问题；
- **应用内可读文档**：新增 `lib/md-lite.mjs`（零依赖的极简 Markdown → HTML，**先转义再套标签**）
  与 `lib/routes/docs.mjs`（只读 `docs/*.md`、只认 `^[A-Za-z0-9._-]+\.md$`、挡目录穿越），
  `/docs/` 是文档目录页；「数据源」页第一张卡片与连接向导里都有入口 —— **不用去翻文件夹**；
- 新增 **LICENSE**（MIT）；
- 跨平台 CI 从 30 套扩到 **39 套**（原来漏掉了通用适配器与数据迁移的测试）；
- 新增 5 套验证：`feed` / `rss-connector` / `ical` / `ical-connector` / `jsonmap` / `jsonapi-connector` / `localfile` /
  `migrations` / `r4-html`。

### 修掉的真 bug

- `lib/ical.mjs`：**带毫秒的 ICS 时间戳**（`20260922T120000.000Z`）解析失败 —— 别家日历工具会这么吐，已容忍；
- RSS 超时 20 秒太短会让慢 feed 假超时 → 30 秒；底层错误码现在会透出并配人话；
- ICS 时区处理统一为"保留文件里写的墙上时间"，跨时区结果稳定；
- 重复日程的展开终止条件、`COUNT` 语义修正。
- **习惯"连续打卡天数"永远是 0**：原实现按 `lastN(365)` 从**最旧**一天开始数，
  第一天没打卡就 `break`，所以真实用户永远看到 `连续 0 天`。改成**从今天往回数**。
  （这是拆 `lib/routes/study.mjs` 时写测试发现的 —— 拆结构顺带把 bug 钓出来了。）
- 音乐文件路径现在**只认文件**：空文件名会解到目录本身，之前会把目录当文件返回，现在直接当没有。

### 版本

- 应用版本 `Vol.1.9` → **`Vol.2.0`**（README / 界面 / 契约样例同步）。

---

## Vol.1.9 · 2026-09-17 · 课表可以像任务一样直接增改 + 新增「上课平台」字段

背景：用户要求「增添一个 planner 课程基本信息自主修改的方式，使之与任务系统一样可以便利地添加一些信息」。
此前「课表/校历管理」只能**粘贴 JSON 导入**或**逐行删除**，想改一门课的地点 / 教师 / 时间无处下手。

### 改动

- `lib/store.mjs`：`course_schedule` 新增 **`platform`（上课平台）** 列
  （含启动时的 `ALTER TABLE` 迁移，老库自动补列）；`createCourse()` / `updateCourse()` 一并带上该字段。
- `public/app.js`：
  - 课程表单化：`openModal('course')` / `buildForm('course')` / `saveModal()` 支持课程类型 —— 课程名 / 星期 /
    周次 / 开始 / 结束 / **上课地点** / **上课平台**（带 Zoom、Teams、腾讯会议、Canvas、线下教室 候选项）/
    教师 / 颜色，和任务表单同一套弹窗（新建 = POST `/api/courses`，编辑 = PATCH，删除 = DELETE）。
  - 四处入口：① 课表/校历管理里「＋ 新建课程」；② 每行「编辑」；③ 今日视图「📚 今日课程」区块的「+ 添加课程」；
    ④ 周视图/日视图时间轴里**点课程块直接编辑**（周视图课程块此前点不动）。
  - 课表管理表格新增「平台」列；今日视图与周视图的课程块也显示平台（Zoom 等）。
  - 顺手修掉两个老问题：① 颜色色块 `.color-chip` 之前**点了没反应**（表单里颜色永远存默认值），现在可点选；
    ② 课表里导入的颜色（`#e74c3c`/`#3498db` 等不在预设色板里的）在编辑保存时会被**悄悄改回默认蓝**，
    现在表单会把它作为第一个色块带出来，保存不再丢颜色。
- `public/styles.css`：编辑弹窗 `#modal-backdrop` 提到 `z-index:55`，从管理弹窗里点「编辑」时表单不会再被压在下面；
  表格操作列加 `.nowrap`。

### 版本

- 应用版本 `Vol.1.8` → `Vol.1.9`（README / 界面同步）。

---

## Vol.1.8 · 2026-09-17 · 邮件桥发信的附件改用标准文件名

背景：用户指出「邮件桥发出去的文件名是原文件名，不是标准名」。课程资料在电脑上、办公本上
都已经是 `FA26_<课程代码>_Week<n>_<原名>.<ext>`，但没连办公本时发的那封「Canvas 新课件」邮件，
附件和正文还在用 Canvas 的原始文件名（如 `Lecture02.pdf`）。

### 改动（`lib/naming.mjs` / `lib/course-sync.mjs`）

- `lib/naming.mjs` 新增 `standardFileNameFor(row)`：优先取台账的 `local_name`（落盘时的标准名），
  没有或不是 `FA26_` 开头时，按 `buildCourseFileName()` + `semesterWeek(file_date || created_at)` 现算。
- `lib/course-sync.mjs` 的 `syncToWorkbookOrMail()`：邮件附件名从 `r.filename` 改成 `standardFileNameFor(r)`；
  邮件正文「【新材料】」清单也显示标准名 —— 附件、正文、电脑、办公本四处名字一致。
- 只影响此后新发的邮件；`emailed_signature` 去重逻辑不变，不会把已经发过的材料重发一遍。

### 版本

- 应用版本 `Vol.1.7` → `Vol.1.8`（README / 界面同步）。

---

## Vol.1.7 · 2026-09-16 · 课程资料命名加 `Week<n>` 段 + 改名不再触发重复邮件

背景：用户定稿命名规则——「`FA26_<课程代码>_Week<n>_<去掉手动加上的课程代码后的原文件名>`，
例：ENGR1010J 第 1 周的 `lec_1` → `FA26_ENGR1010J_Week1_lec_1`」。

### 命名（`lib/naming.mjs`）

- 新增 `SEMESTER_START = '2026-09-14'`（学期第 1 周周一，与校历 `kind=term` 一致）、`SEMESTER_WEEKS = 14`、
  `semesterWeek(dateLike)`（算第几周，开学前算 Week1，超过 14 周截断）、`weekTag(n)`。
- `buildCourseFileName({courseCode, filename, week})` → `FA26_<课程号>_Week<n>_<清理后的原名>.<ext>`；
  `week` 缺失时不加 Week 段；`学院文件`（学院口径材料）恒不加 Week 段。
- `cleanStem()` 增加「吃掉自己加过的 `Week<n>` 段」，保证改名**幂等**（`FA26_X_Week1_lec` 再跑还是它）。
- `isCanonical(filename, code, week)` 同步支持两种形态。

### 台账与同步（`lib/store.mjs` / `lib/course-sync.mjs` / `server.mjs`）

- `course_files` 新增 `file_date`（Canvas 侧日期，毫秒）+ 自动迁移与写入白名单；Canvas 连接器给出的
  `due_at` 随入队写入（`server.mjs` 的 `queueCanvasFile({…, when})`）。
- `downloadOne()` 落盘时按 `file_date || created_at` 算周次；`planDesktopRenames()` 按台账日期算周次，
  台账里没有的文件回退用文件修改时间；台账修复路径（canonical 比对）同步带上周次。
- **行为变化**：统一命名把已 `synced` 的条目保持 `synced`（原来是统一改成 `pending`），
  避免改名后把同一批 PDF 再发一封邮件；办公本侧改名仍走「删旧条目 + 导新条目」，需要插线后再点一次。

### 界面

- 课程资料卡片上的规则说明与二次确认弹窗改为新格式；版本号 `Vol.1.6` → `Vol.1.7`。

### 验证（真库副本 + 真实桌面目录，未碰真库）

- 用例：`ENGR1010J` + `lec_1.pdf` + Week1 → `FA26_ENGR1010J_Week1_lec_1.pdf`（与用户举例逐字一致）。
- 幂等：`FA26_ENGR1010J_Week1_Lecture01.pdf` 不变；旧格式 `FA26_ENGR1010J_Lecture01.pdf` 补成 `…_Week1_…`。
- 桌面改名计划：43 个文件 → 36 个待改、0 冲突；`normalizeCourseNames({dryRun:true})` 结果一致，
  台账 33 条会同步改名。
- 周次抽查：`09-13 → Week1`、`09-14 → Week1`、`09-21 → Week2`、`10-05 → Week4`、`12-14 → Week14`。

---

## Vol.1.6 · 2026-09-15 · 课程资料统一命名 `FA26_<课程号>_<文件名>`（桌面 + 办公本一次性改名）

背景：用户要求「每一个课程的文件以 `FA26_课程代码_文件名`（删去教授自己给出的课程代码，如 `math186`）作为文件名，
更新所有在桌面上与办公本上的文件的文件名」。

### 命名规则（`lib/naming.mjs`）
- 目标名 = `FA26_<课程号>_<清理后的原名>.<原扩展名>`，课程号取学院口径（`MATH1860J` / `STAT1000J` / `ENGR1010J` /
  `ENGL1000J` / `PUM1201` …）；「Undergraduate Students」这类口径课材料用 `学院文件` 作为 tag。
- 文件名里**教授自己写的课程号会被删掉**：`MATH1860J` 会匹配到 `math1860j` / `math1860` / **`math186`** 三种写法，
  所以 `math186_all_lecture_slides.pdf` → `FA26_MATH1860J_all_lecture_slides.pdf`、
  `Syllabus_26FA_STAT1000J.pdf` → `FA26_STAT1000J_Syllabus.pdf`、
  `ENGL1000J_Christina Cui_FA26_Syllabus.pdf` → `FA26_ENGL1000J_Christina Cui_Syllabus.pdf`。
- 同时去掉重复的 `FA26_` 前缀、独立的学期标记（`FA26` / `26FA`）与我们自己的 `学院文件_` tag，**规则可重复执行**
  （再跑一次是 0 改动，不会变成 `FA26_学院文件_学院文件_…`）。
- 原有文件名里的空格、大小写、括号等**保持原样**（只删多余的那一段），不强行把空格换成下划线。
- 下载流程（`downloadOne`）已改用同一套规则：以后 Canvas 新文件落盘就是统一命名，台账新增 `local_name` 列记本机名。

### 一次性迁移（`normalizeCourseNames()` + `POST /api/course-sync/rename`）
- **桌面**：逐课程文件夹改名；重名会撞车的（本次是 STAT 的两份 `Lec 01 - Introduction.pdf`，内容哈希一致）
  只留一份，多出来的那份**不删除**，挪到 `FA26课程资料\_重名或重复（可删）\<课程>\`；
  解压出来的代码目录（`FA_STAT1000J_Lec1 code\…`，含 `.ipynb`）与目录说明 `说明.md` 不动。
- **办公本**：MTP 设备**不支持改名**（Shell 的 `MoveHere` 被静默忽略，本机也没注册 WPD 自动化 COM），
  所以改名 = **按新名字重新导入 + 删掉旧条目**。删除 `InvokeVerb('delete')` 会弹确认框并阻塞线程，
  实现方式是后台 runspace 用 `EnumWindows` 找到 explorer.exe / 本进程拥有的 `#32770` 标准对话框，
  `PostMessage(WM_COMMAND, IDOK)` 点掉它（只动这两类对话框，不碰其它程序）；主流程结束写一个 stop 文件让该线程提前退出，
  每个条目从 2 分钟降到约 7 秒。
- **幂等 + 自愈**：设备上已有同名条目时**比对字节大小**，一致才算「已在设备上」，不一致（上次中断留下的半个文件）先删再重导；
  台账指不到现存文件时，会按统一命名重新指回（本次修好了一条指向隔离目录的记录）；
  非 PDF 一律标 `skipped`，不再挂在「待进办公本」里。
- **界面**：课程资料卡片新增「统一命名（预览）」「统一命名（执行）」两个按钮，预览会给出改动清单。

### 实测结果（2026-09-15，真实设备）
- 桌面 **39 个**文件改名完成、1 份重复文件挪进隔离目录；办公本 **27 个**条目改名完成（书架 25 + office 中心 2），失败 0。
- 收尾核对：**28/28** 个设备条目的字节大小与本地一致（`FA26_学院文件_Placement Test Announcement 2026`、
  `FA26_MATH1860J_all_lecture_slides`、`FA26_ENGL1000J_Christina Cui_Syllabus` 等都在）。
- 台账 35 条：27 条 PDF 标记为已进办公本、8 条非 PDF 标记 skipped，**0 条失败 / 0 条待处理**；35 条的通知文案也同步换成了新名字。
- 复盘坑：① 第一版规则把「学院文件」tag 也当成名字的一部分，第二次执行时生出 `FA26_学院文件_学院文件_…`（已改成幂等清洗）；
  ② 设备条目匹配原先只看「原始文件名」，一旦本地已改名就匹配不上（现在还会比对「去掉课程号之后的名字」）。

---

## Vol.1.5 · 2026-09-15 · 课程资料自动同步（Canvas → 桌面 → 办公本 / 邮件桥发信）+ 每日清理 10 天前历史

背景：Canvas 巡检此前只是「发现新文件 → 写通知 + 推 Bark」。用户要的是**把材料真的拿到手里**：
新课件自动落到桌面的课程文件夹；办公本（讯飞 X5）插着就自动进「书架」；没插着就交给本机的邮件桥发一封邮件；
另外 Planner 里超过 10 天的历史记录要每天自己清掉。

### 新增
- **课程资料自动同步**（`lib/course-sync.mjs` + `lib/workbook.mjs` + `lib/mail-bridge.mjs` + `course_files` 表）：
  1. **新文件 → 桌面课程文件夹**：Canvas 巡检到的文件（含「页面里链出去的隐藏文件」和模块资料里的文件）按课程号
     映射到 `桌面\FA26课程资料\<课程>`；课程号从 Canvas `course_code` 里抠（`(2026-2027-1)-ENGR1010J-03-...` → `ENGR1010J`），
     「Undergraduate Students」这类口径课归到 `00 学院文件与课程表`，没见过的课程号会新建文件夹。
     下载走 Canvas 的 verifier 直链（**不带 Authorization 头**，否则跳转后 400），先写 `.part` 再原子改名；
     本地已有同名同大小文件时跳过重下。**新文件不再发 Bark 推送**（`pushItemToNotification` 支持 `no_bark`）。
  2. **办公本 X5 自动同步 PDF**：设备连着时把台账里「已下载但还没进办公本」的 **PDF** 推进「书架」
     （`.ipynb / .py / .m / .zip / .xlsx / .docx / .png / .svg` 等一律不同步）。
     设备是 MTP 无盘符，只能走 `Shell.Application.CopyHere`：脚本用 `-EncodedCommand`(UTF-16LE) 传入避免中文乱码，
     输出前设 `[Console]::OutputEncoding = UTF8`（否则设备上的中文书名回来会变成 `?`）；
     拷完轮询容器列表判断「新出现的条目」并把设备实际书名记回台账；一次只推 4 份，大文件最多等 150 秒。
     **同一份材料不会重复推**：先看台账（设备上还在就跳过），再看书名宽松匹配（设备会把
     《Course Syllabus ENGR1010J Fall26.pdf》这类书重命名成自己的书名，如 `FA26_ENGR1010J_课程大纲`）。
3. **没连办公本 → 交给邮件桥发信**：`lib/mail-bridge.mjs` 把一张 `mail-job.v1` 契约递给本机的外部邮件桥
（凭据由桥自己管，Cairn 不读、不存、不记日志），由桥把「新下载了哪些材料、在哪、PDF 附在邮件里」
发给它自己白名单里的收件人（办公本邮箱）。
     附件默认只在总大小 ≤ 15 MB 时附带；**同一个材料集合不重复发**（`emailed_signature`）。
收件人由桥自己决定；回信会发生什么取决于桥怎么实现 —— Cairn 不参与、也不知道。
- **每日清理历史记录**（`store.purgeHistory` + `course_sync.history`）：默认保留 **10 天**、每天 04:00 跑一次，
  删除「已触发的通知 / 数据源导入的历史条目 / 被删通知的标记 / 专注记录」，可选连「已完成任务」一起删。
  **未来的提醒与未完成任务绝不删**（按 `trigger_at <= 现在` 判定）。
- **界面**：「数据源」页新增 **📥 课程资料自动同步** 卡片——开关、桌面根目录、设备名匹配、容器名、
邮件桥目录、收件人、附件上限、「立即执行一次 / 检测办公本 / 测试邮件通道」、最近材料台账（状态徽标），
  外加「🧹 每日清理历史记录」区块（天数 / 时间 / 清理范围 / 立即清理一次）。
- **接口**：`GET|POST /api/course-sync`、`POST /api/course-sync/run`、`POST /api/course-sync/device`、
  `POST /api/course-sync/folder`、`POST /api/course-sync/mail-bridge-test`、`POST /api/history/purge`；
  `/api/state` 增加 `course_sync`（配置 + 计数 + 台账前 30 条）。

### 工程要点
- **长任务不阻塞提醒循环**：下载 + MTP 拷贝可能要好几分钟，统一走 `kickCourseSync()` 丢到后台（带「上一轮还在跑」保护），
  4 秒一次的提醒 tick 不会被卡住；跑完由 `updateCourseNotifications()` 把「📥 已下载到…／📖 已同步到办公本…」补回对应通知。
- **凭据不外泄**：SMTP 凭据只由邮件桥自己管；Cairn 只递一张不含凭据的契约，**也不给任何发信客户端传 log 回调**
  （它会把 `AUTH LOGIN` 的 base64 账号密码打进日志）。
- PowerShell 5.1 的坑：`ConvertFrom-Json` 返回的数组**不会自动展开**，必须 `foreach` 逐个取出，
  否则整批文件会被当成"一个对象"（表现为 `You cannot call a method on a null-valued expression`）。

### 验证（真实账号 + 真实设备，非样例）
- **下载**：一次巡检入队 35 份材料 → 全部落盘到桌面课程资料（含 57 MB 的 `Writing_Academic_English_4th_Edition.pdf`、
  7 MB 的 `math186_all_lecture_slides.pdf`），失败 0；第二次运行「已存在，跳过下载」。
- **办公本**：设备（`iFlytek AiNote X5`）在线时把 20 份 PDF 推进「书架」（0 失败），6 份因设备上已有而跳过；
  书架复查：FA26 相关 26 个条目，**无重复**（含原已存在的 ENGR/STAT/ENGL 三份大纲与 Lecture01）。
- **邮件桥发信**：经本机邮件桥投递成功（`250 Mail OK queued`），收件人 `user@example.com`，附 1 份 PDF。
- **清理**：把保留天数临时设为 1 跑一次 → 删 27 条通知 / 30 条导入条目 / 4 条删除标记，**10 条未来提醒一条没动**。
- **接口**：隔离实例（PORT=3219，独立 data 目录）跑通 `GET/POST /api/course-sync`、`POST /api/course-sync/device`（40 条目）、
`mail-bridge-test`、`POST /api/canvas-watch/run`（35 份入队 → 后台同步完成 → 35 条通知补上结果）。

### 说明 / 首次运行
- 需要**重启 Planner** 才会加载新代码。
- 重启后的第一轮巡检会把 Canvas 里最近 30 天内的课程材料**一次性补齐**（这批会全部下载到桌面、PDF 推进办公本；
  设备上已有的会被识别并跳过）。之后再出现的新材料才走日常增量。
- 默认设置：自动下载开、办公本同步开、邮件桥发信开（收件人留空 = 用桥自己的白名单）、附件上限 15 MB、历史保留 10 天。

---

## Vol.1.4 · 2026-09-14 · Canvas 巡检覆盖「课程文件 / 资源 / 大纲」

背景：开学第一天（9/14）的日常查看**漏掉了两个课程的三份关键材料**——ENGR1010J 的 `Course Syllabus ENGR1010J Fall26.pdf` 与 `Lecture01.pdf`、STAT1000J 的 `Syllabus_26FA_STAT1000J.pdf`。原因是旧巡检只拉「作业 + 日历事件」：作业当时是 0 条，课件与大纲则完全不在采集范围内；而 STAT 的教学大纲还是一个 **`hidden` 文件**，在课程 Files 页里根本看不到，只挂在课程首页的链接上。

### 新增
- **`lib/connectors/canvas.mjs` 巡检扩容**（同一份代码同时服务「每日自动同步」与「三小时后台巡检」）：
  - **课程文件**：`/courses/:id/files` 顶层文件 + `/courses/:id/folders` 逐层下钻（最多 3 层）读取每个文件夹的 `/folders/:id/files`，按文件号去重。
  - **页面 / 资源页**：`/courses/:id/pages`（按更新时间倒序）逐页取正文，转纯文本做摘要；标出首页。
  - **页面里链出去的文件**：从页面 HTML 抽 `/files/<id>`（含 `files%2F` 编码形式）再回查文件对象 —— **这是发现隐藏大纲的唯一途径**。一页链接超过 12 份材料时判定为「目录页」，不逐个展开，只在页面备注里写「页面含 N 个文件链接」。
  - **教学大纲**：`/courses/:id?include[]=syllabus_body`（有内容才产生条目）。
  - **模块资料**：`/courses/:id/modules?include[]=items&include[]=content_details`，覆盖 File / Page / Quiz / Assignment / ExternalUrl / Discussion；文件类会回查文件获得上传时间。**文件接口对学生会返回 401 的课程（如「国家安全教育」），模块条目仍然可见**，能兜住《学习指南2026秋季.docx》这类材料。
  - **时间过滤**：只有一个新配置项 `lookback_days`（默认 **30** 天，界面可改）；窗口外的老材料只进「数据源」导入列表，不推通知。单门课另设上限（120 条 / 页面正文 25 页 / 模块条目 40 条）。
  - **隐藏文件用下载直链**：`hidden_for_user` 的文件在 Files 页打开是空白，条目的 `url` 自动换成带 verifier 的下载直链。
  - **单接口失败不再拖垮整轮**：新增 `getJsonSafe()`，401 / 404 / 超时都跳过继续；`fetch` 加 20 秒超时。
- **界面**：「数据源 → 🛰️ 后台常驻」卡片的上次巡检明细补上 `文件 / 页面 / 大纲 / 模块` 计数（`bgHtml()`）。

### 验证（真实账号实测，非样例数据）
- 直接跑连接器：`RAW {courses:4, files:10, pages:2, module_items:1, skipped_old:54, lookback_days:30}`，共 **13 条**；三份漏掉的材料全部命中（含只能从首页链接拿到的 `Syllabus_26FA_STAT1000J.pdf`）。
- 隔离测试实例（`PORT=3219`，独立 data 目录）端到端：`POST /api/connectors/canvas/import` → `inserted=13`；`POST /api/connectors/canvas/push` → **13 条全部进「通知」且都带可点击链接**；再跑 `POST /api/canvas-watch/run` → `added=0`（去重生效）；`GET /api/health` 的 `canvas_watch.last_result.raw` 已带新字段。
- 全量巡检一轮约 20 秒（主要是「Undergraduate Students」这门口径课的多层文件夹），对 3 小时一次的巡检无压力。

### 说明
- 旧版本实例需**重启 Planner** 才会用上新连接器；重启后第一次巡检会把这批「最近 30 天里的课程材料」一次性补成通知（Bark 有 5 分钟 5 条限流，会分批到手机）。
- 另外配套了一个可脱离 Planner 单独运行的巡检脚本：`work/tools/canvas_files.py`（`--days 7` / `--all` / `--json`），供 Codex 日常查看时直接调用。

---

## Vol.1.3 · 2026-09-14 · iCloud 日历直推（CalDAV）+ Bark 密钥容错

背景：用户问「日历推送能否换一个方式」。局域网订阅要求手机与电脑在同一 Wi-Fi（校园网常隔离设备），于是新增一条不需要同网络的通道：把课程 / DDL 直接写进 iCloud 日历。

### 新增
- **iCloud 日历直推**（`lib/caldav.mjs`，零依赖 CalDAV 客户端）：`PROPFIND` 发现用户主目录与 `calendar-home-set` → 找不到就 `MKCALENDAR` 新建一个名为 **Planner** 的日历 → 逐条 `PUT` 事件（每条自带 `VTIMEZONE`，UID 稳定）。
  - **增量同步**：以内容 SHA1 指纹判断变化，第二次同步实测「244 条全部未变、0 次上传」；改动 1 条时只推 1 条、并把已删除的来源事件 `DELETE` 掉。
  - **换账号/换日历自动全量**：指纹缓存绑定「服务器 + Apple ID + 日历名」，避免新日历因「内容没变」而空白。
  - **限流退避**：429 / 503 自动重试两次；并发 4 条上传，244 条约 2-5 秒。
  - **友好错误**：401 → 「Apple ID 或 App 专用密码不正确」；403 → 提示必须用 App 专用密码；网络被拦 / 域名解析失败 / 超时都有中文解释（沙箱内实测 `EACCES` 路径）。
  - 新增接口：`POST /api/mobile/icloud/test`（只发现与列日历，不写入）、`POST /api/mobile/icloud/sync`（立即同步）；每天 07:00（可改）自动同步一次，随原有 4 秒调度器运行。
- **界面**：📱 卡片新增 **⑤ iCloud 日历直推**：Apple ID、App 专用密码、账号区域（中国区 `caldav.icloud.com.cn` / 国际版 `caldav.icloud.com`）、日历名称、每日同步开关与时间、测试连接、立即同步、上次结果（更新/未变/删除条数）。
- **Bark 密钥容错**：粘贴聊天软件里的 `[链接](链接)` 形式（用户实际遇到）也能正确解析出密钥；解析后再做一次清洗，`[` `]` `<` `>` 一并去掉。

### 验证
- 用本地假 iCloud CalDAV 服务器跑通：发现 → 新建日历 → 244 条全部上传 → 再同步 0 条（增量）→ 改动 1 条 + 删除 3 条 → 已有同名日历时不再新建；认证失败返回明确中文错误。
- 通过 Planner 自身 HTTP 接口端到端复跑一次（`POST /api/mobile/icloud/sync`）：首次 `pushed=244 / created=true`，第二次 `pushed=0 / unchanged=244`。
- Bark 真实推送：用用户密钥经 `POST /api/mobile/bark/test` 实测返回 `ok:true`。

### 说明
- 沙箱内进程无外网，**真实 iCloud 账号与真实邮件**仍需用户在桌面会话中点按钮验证；升级后需重启一次 Planner。
- 沙箱内 `taskkill` 被拒，测试实例（3212/3213 端口）与假 iCloud 服务器（9100）无法由我关闭，随会话结束释放。

### 补充（同日实测真实账号后的修正）
- **真实 Apple ID 实测结论（中国区账号）**：`caldav.icloud.com.cn` 可读可写；国际版 `caldav.icloud.com` 在本机网络直接被重置（`ECONNRESET`）。
- **iCloud 拒绝第三方客户端新建日历**：`MKCALENDAR` 恒返回 403（试过 4 种请求体、`Depth: 0`、`Prefer: return=minimal`、`If-None-Match: *`、Apple 风格 User-Agent，全部 403），而写入已有日历的 `PUT` 返回 201、`DELETE` 返回 204 — 说明读写通道正常，只有「建日历」这一步被策略拦住。
  - 因此 `ensureCalendar` 在 403 时改回一条可照做的中文指引（在 iPhone「日历」App 里手动新建同名日历），并在结果里带 `needs_manual_calendar` 标记；日历名匹配也从「完全相等」放宽为「完全相等或包含」。
  - UI 的 ⑤ 区块补上同样的提示文案。

### 再补充（真实账号全量写入 244 条后的两处修复）
- **增量失效的真凶：`DTSTAMP`**。首次全量推送成功后再同步，居然又是 `pushed=243`：因为每次生成 ICS 都会写入新的 `DTSTAMP`，SHA1 指纹必然变化。现在指纹改为**剔除 `DTSTAMP` 行后**再算，实测第二次同步 `pushed=0 / unchanged=244`。
- **部分失败会把整个批次拖成"永远全量"**：原来只有 `failed===0` 才保存指纹，于是 2 条被 iCloud 偶发 `HTTP 500` 拒掉后，下次又全量重推 244 条。现在**成功的条目立即记账**，失败的留在指纹缺失状态等下次重试；`500/502/503/429` 都进入退避重试，批量超过 30 条时每条之间让 20ms。
- **防重复调度**：`icloud_last` 改为「无论成败都记当天」，否则 4 秒一次的调度器会在失败后不停重试同一件事（例如缺日历的 403 状态会被反复触发）。

---

## Vol.1.2 · 2026-09-13 · 手机与办公本同步（Bark 推送 / 日历订阅 / 每日摘要 / X5）

背景：Planner 的通知此前只在本机弹 Windows 气泡，手机拿不到；课表与 DDL 也只在应用里看得到。本轮把「推到手机」和「推给办公本」两条通道做进应用。

### 新增
- **Bark 即时推送**（`lib/bark.mjs`）：把 iPhone 上的 Bark 密钥（或完整推送地址）粘进设置即可。到点提醒、交大邮箱新邮件、Canvas 新动态自动推到手机；`POST /api/mobile/bark/test` 可一键测试。带**防刷屏**（5 分钟内最多 5 条）、**来源过滤**（默认 `email_sjtu,canvas`，可加 `email`）、支持点击跳转原文链接与 `timeSensitive` 级别。
- **日历订阅 .ics**（`lib/ics.mjs`）：把课表、校历、考试、DDL、里程碑、日程生成 iCalendar。课程按**周次展开**（支持 `1-14`、`1,3,5` 这类写法）、**假期自动跳过**、单双周正确处理、作息块默认不进日历、每个正式课带提前 20 分钟提醒。当前实测 244 个事件 / 约 100 KB。
- **局域网只读订阅端口**（默认 3211，`GET /cal/<密钥>.ics`、`/cal/<密钥>.txt`、`/cal/<密钥>` 说明页）：主应用仍只监听 `127.0.0.1`，手机端单独开一个小服务，**只暴露日历与今日文本**，密钥 16 位随机串（`POST /api/mobile/calendar/reset` 可作废重发）。
- **每日摘要邮件**（`lib/smtp.mjs` 无依赖 SMTP 客户端）：每天定时（默认 07:00，电脑开着才发）把「今日 + 明日安排 + 逾期任务」发到指定邮箱，附件含 `today-plan-日期.txt`（办公本可进书架）与 `planner-calendar.ics`（可直接导入日历）。发信账号复用「数据源」里已配置的交大邮箱或 Gmail。
- **办公本文件中转**：`POST /api/mobile/files` 生成上述两个文件到 `data/mobile/`，另可指定一个网盘同步目录（百度网盘 / OneDrive），供讯飞 X5 用数据线或网盘取用。
- **应用内新卡片**：「连接 Codex」页新增 **📱 手机与办公本**，包含 Bark 设置与测试、日历订阅链接（含复制/重置/下载）、每日摘要设置与立即发送、办公本目录与生成按钮。`/api/state` 新增 `mobile` 字段。

### 验证
- ICS 结构校验通过：折行还原、属性语法、BEGIN/END 配对、UID 唯一、时间抽查（开学第一天三门课齐全、国庆假期无课程）全部正常。
- 局域网订阅实测：正确密钥 200（约 100 KB），错误密钥 404。
- 发信客户端用本地 mock SMTP 跑通 EHLO / AUTH LOGIN / MAIL / RCPT / DATA / QUIT，MIME 主题编码与附件边界正确。
- Bark 请求用本地 mock 服务器验证 `POST /push` 的 JSON 字段正确。

### 说明
- 沙箱内进程无外网（`EACCES`），因此**真实 Bark 推送与真实发信**需要在你的桌面会话里点按钮验证；升级后请重启一次 Planner。
- 手机与电脑需在同一 Wi-Fi（校园网可能隔离设备，用手机热点最稳）；首次监听非回环端口时 Windows 防火墙可能弹窗，需允许 `node.exe` 的「专用网络」。

---

## Vol.1.1 · 2026-09-13 · 后台常驻增强（看门狗 / 开机自启 / 运行日志）

背景：后台模式此前只有「启动时拉起一次服务」，**服务中途挂掉就一直是挂的**（提醒不弹、Canvas 不再巡检，界面上也看不出来）；且没有开机自启、没有后端日志。

### 新增
- **看门狗自动重启**：桌面外壳 `shell/PlannerShell.cs` 与脚本版 `tray.ps1` 都新增探活循环——**每 20 秒探测 `/api/health`，连续 2 次失败即自动重启后台 node**，并弹气泡提示；实测杀掉后端后 **34 秒内自动恢复**（`shell/dist/host.log` 有「健康检查失败 2 次 → 自动重启」记录）。
- **开机自启**：`%APPDATA%\...\Startup\Codex Planner 后台.lnk` 指向桌面外壳。三种开启方式：托盘菜单「开机自启」、应用内「数据源 → 🛰️ 后台常驻」按钮、双击 `开机自启.cmd`（取消 `取消开机自启.cmd`）。新增接口 `GET/POST /api/autostart`，写入失败会明确报错（不再假装成功）。
- **后端日志 `data/server.log`**：后台模式没有控制台，现在 `console.log/error` 全部落盘并带时间戳（超过 2MB 自动滚成 `server.log.1`），启动横幅记录 pid 与日志路径；新增**每小时心跳**一行，事后能确认「整晚到底有没有在跑」。
- **`GET /api/health`**：pid、运行时长、日志路径、Canvas 巡检上次/下次/上次结果、开机自启状态、任务与通知条数。`/api/state` 也带上同一份 `health`。
- **应用内可见**：「数据源」页新增「🛰️ 后台常驻」卡片——服务 pid 与运行时长、巡检开关/间隔（可直接保存）、上次与下次巡检、上次新增条数与课程/作业/事件明细、开机自启开关、立即巡检按钮。
- **菜单与工具**：托盘新增「后台状态」「重启后台服务」「开机自启」；`后台状态.cmd` 双击即打印状态；`tray.ps1 -Action start|stop|status` 可在不影响已运行托盘时切换自启。

### 修复
- **进程静默退出**：`server.mjs` 增加 `uncaughtException` / `unhandledRejection` 处理（记日志后主循环继续，提醒调度不中断）；端口被占用（EADDRINUSE）时干净退出并说明「已有实例在跑」，不再抛栈。
- **重复托盘**：`tray.ps1` 新增单实例互斥体，并检测到桌面外壳 `PlannerShell.exe` 在跑时自动退出，避免两个托盘图标抢同一端口。
- **日志无限增长**：`server.log`（2MB）与 `tray.log`（256KB）自动轮转。
- **Canvas 巡检静默为 0**：巡检结果新增 `raw`（课程/作业/事件条数）并写入日志，一眼能分辨「拉取失败 / 拉到了但没新内容」。

### 说明
- 交付时沙箱会话里启动的后端**不能**代表正常桌面环境（沙箱用户无外网、托盘气泡不在你的桌面）——升级后请在**你自己的桌面会话**双击一次桌面快捷方式或 `启动后台.cmd`，之后由看门狗接管。

---

## Vol.1 · 2026-09-08

**OS Contributors的Planner** 第一版。一个面向大学生(SJTU)个人规划的桌面应用，风格为 Persona 系列(P5 黑红 / P3R 克莱因蓝与镜子)。

### 新增
- **日程(月·周·日三级钻取)**：月历(左侧第 x 周 → 点击进周历)→ 周历课表(点星期 x → 进每日)；每日**任务栏 / 纵向时间轴**两种模式。
- **课表 / 校历预留导入**：支持 JSON 批量导入课表与校历(校历 term 参与周数计算)。
- **任务 与 通知/提醒**：优先级、截止时间、重复提醒、到点横幅 + 系统通知。
- **养成**：习惯打卡(连续天数)、番茄专注(25/45/60)、倒计时/里程碑。
- **统计洞察**：学期周数、倒计时、任务完成率、今日/本周专注、习惯连击、近 7 日任务/专注柱状图。
- **外部数据接入**：飞书 / Canvas / 邮箱(IMAP)导入器 + **每日自动同步(08:00)+ 自动批准并推送**；从 agent 存储的凭据导入连接配置。
- **Codex 连接**：读取 Codex 自动化(RRULE 下次运行时间)与会话；应用内一键清理“长于 5 行”的历史(先备份)。
- **Codex 问答(应用内窗口)**：在「数据源」模块新增「💬 Codex 问答」聊天窗——输入问题→调用本地 **Codex CLI**(`codex exec`)→直接在应用内显示回答；对话历史本地记忆。
- **网易云音乐模块**：主菜单新增「音乐」——粘贴网易云 歌曲/歌单 链接或ID,用官方**外链播放器**在应用内直接播放(无需登录、无 DRM/嵌入限制);含“打开网易云”与搜索。
- **界面**：P5 战斗式竖排主菜单(单击选中/再点进入)、环形导览、头像小人、约 5 秒全屏切换动画(P5 戴面具 / P3R 自射蓝碎片)、高透明动态壁纸(Wallpaper Engine 自动收录)、中/英语言、P5/P3R 双主题、自绘窗口标题栏与窗口控制、自定义桌面图标。
- **主题匹配壁纸**：新增 Wallpaper Engine 收录并自动匹配主题——**P5 → P5R 雨宫莲(黑红,视频流式播放)**、**P3R → P3R 4K 日夜(克莱因蓝,图片+慢速缩放)**；壁纸库自动扫描你订阅/下载的 Persona 壁纸。
- **封面/内页双壁纸 + 交叉淡入**：**主菜单用主题封面壁纸**(P5=P5R雨宫莲、P3R=P3R日夜),**进入模块内部换成更静谧的另一张**(P5=双狼、P3R=序列03);主菜单↔内部切换时**两层背景交叉淡入淡出**(0.8s)。
- **P5 内页换黑红**：P5 内部背景由「双狼(蓝调)」换成 **P5R 雨宫莲(黑红)**——P5 主题全为黑红氛围(封面=红黑视频、内页=黑红图片)。
- **P5 内页高清化**：将糊的 `3502410956`(预览仅 192×192)换成 **`1939503607`(1080×1080 高清黑红海报)**,消除像素点/模糊。
- **删除 Codex 会话历史列表 & P3R 高清化**：「数据源」里**移除「Codex 会话」历史记录列表**(保留自动化/清理/问答);**P3R 背景换高清源**——封面=序列03(高清视频)、内页=双狼(高清视频),不再放大模糊。
- **重选 Persona 高清壁纸**：P5 封面=P5R雨宫莲(红黑视频)/内页=**Joker&Arsène(1024 黑红)**;P3R 封面=**Persona3 月相(1024 克莱因蓝)**/内页=seq03(蓝视频)——全部 Persona 主题且高清。
- **头像可自由拖拽**：左下角头像**可按住拖到任意位置**(不遮挡内容),轻点仍呼出环形导览;拖动与点击自动区分,**位置本地记忆**;也可在小人设置里选“左下/右下”复位。
- **周历去冗余滚动条**：周历时间轴由写死 800px 改为**随视口自适应**(`min(800px, 100vh-345px)`),并去掉时间轴的固定高度——周历贴满可视区,不再多出纵向滚动条,主界面直接滑动即可。
- **P3R 内页换图**：将 `seq03`(明日方舟 ED 视频)换成 **`3777482877`(酸橙主题 · 1024×1024 蓝天空高清图)**——P3R 内页为蓝色高清背景(封面仍为 P3R 月相 1024)。
- **P3R 全 P3R 壁纸**：P3R 主题的**封面与内页都设为 `3210179384`(Persona 3 Reload 月相 + MP3 播放器,1024×1024)**——P3R 主题背景统一为 Persona 3(HD 克莱因蓝图)。
- **月历显示学期周数**：月历左侧周标签与顶部标题改为**学期对应的周数**(由校历 `term` 起点计算),起点前显示「学期前」,起点当周起显示「学期第N周」(如 9/14 起=第1周)。周历标题同理。
- **头像透明度自适应**：左下角头像**平时半透明(0.5)**(不遮挡左下角信息),鼠标悬停/按住拖动时**变清晰(1.0)**(0.3s 过渡)。

### 变更
- 应用标题定为「OS Contributors的Planner」。
- 版本命名改用 **Vol** 体系(此版为 Vol.1)。
- 2026-09-13：**通知管理顺序改为「越晚的越靠前」**——「通知」页列表由原来的**提醒时间正序**（越早的越靠前）改为**倒序**：提醒时间越晚排得越前，同一时刻按创建时间倒序；**「重点」（交大邮箱 / Canvas）来源仍置顶**。
  - 改动位置：`public/app.js` 的 `notifListOrdered()`（新增排序函数，`renderNotifications()` 改为按它渲染），只影响「通知」页的展示顺序。
  - 未改动：`lib/store.mjs` 的 `/api/state` 通知数组顺序、「今日」页「即将到来的提醒」、日程「每日」视图与 `daily-plan.md` 导出仍按时间正序（这些是时间轴式阅读，保持正序）。
- **对齐 P 系列 UI(可解项)**：加入**全局噪点/网点层**、**主菜单逐项错位旋转 + 多层海报描边**、**进入模块的“爆字”(bang)字幕 + 斜切揭示**、**环形导览用 P 系按钮符号(◇▦✓△◉▤✕)替换 emoji**。

### 修复
- 修复 `#view-hub` 因 `display:flex` 覆盖 `.view{display:none}` 导致主菜单常显的问题。
- 修复通知默认被存为“停用”、`RRULE:FREQ` 前缀解析错误。
- 2026-09-13：新增**后台常驻 + 托盘退出 + Canvas 三小时巡检**
  - `server.mjs`：新增 `canvas_watch` 配置（`enabled` / `interval_hours=3` / `last_run` / `last_result`）与 `runCanvasWatch()`、`canvasWatchDue()`；在原有的 4 秒 tick 循环里按需触发；新增接口 `GET/POST /api/canvas-watch`、`POST /api/canvas-watch/run`；`/api/state` 增加 `canvas_watch` 字段。
  - 发现新 Canvas 条目时：写入「通知」（沿用原有去重与"补录不弹"逻辑）→ SSE 广播 `{type:'canvas-new'}` → 调用 `showWindowsBalloon()` 用独立进程弹 Windows 通知气泡（中文经 `-EncodedCommand` 传参，避免编码问题）。
  - 新增 `tray.ps1`（WinForms 托盘图标 + 右键菜单：打开面板 / 立即检查 Canvas / 查看巡检状态 / 打开数据目录 / 查看运行日志 / **退出 Planner（后台）**）与 `start-tray.vbs`（隐藏窗口启动托盘）；日志写到 `data/tray.log`。
- 2026-09-13：**新增桌面外壳（阶段 A 第一版）** —— `shell/`
  - `shell/PlannerShell.cs`（约 300 行，C# / WinForms + WebView2）：单实例（命名互斥体）、独立窗口指向 `http://127.0.0.1:3210`、托盘菜单（打开面板 / 立即检查 Canvas / 查看巡检状态 / 打开数据目录 / 查看运行日志 / 退出）、**关窗即销毁 WebView**（进程归零、程序留在托盘）、启动前探测 `/api/state`（已运行则复用）、退出时**只结束由外壳启动的 node**。
  - `shell/build.cmd`：用系统自带 `csc.exe` 编译（**零新增依赖**），产物 `shell/dist/PlannerShell.exe`（16.5 KB）+ 3 个 WebView2 DLL + 图标，合计约 901 KB。
  - 实测：页面成功加载（`DocumentTitle = OS Contributors的Planner`）；冷启动到导航完成约 0.6 s；外壳自身 55 MB；**关窗后其 WebView2 子进程 7 → 0**；单实例与日志均验证通过。
  - 可选调试开关：`PLANNER_SHELL_DEBUG_ARGS=1` 才加 `--no-sandbox --disable-gpu`（仅沙箱环境需要）；`PLANNER_SHELL_SELFTEST=1` 为自动自检模式。
  - 原有 `start-tray.vbs` / `tray.ps1` / `launcher.mjs` **保留未删**，可随时回滚。
- 2026-09-13：**安全修复** —— `server.mjs` 的 `server.listen(PORT)` 改为 `server.listen(PORT, '127.0.0.1')`，只监听本机回环，避免同一局域网内其他设备访问本面板（实测：新端口上仅 `127.0.0.1` 监听，局域网地址访问被拒）。**注意：需要重启服务后才生效。**
- 2026-09-13：**动态壁纸恢复默认自动播放**（按用户要求）
  - 背景：此前为省内存做了"默认静态图"的改动（见下条），但用户希望**窗口打开时背景照常自动播放**。
  - 改动：`public/app.js` 的 `wpVideoAllowed` 默认值由 `false` 改为 **`true`**（未设置过 localStorage 时视为开）；保留 `planner-wp-video` 开关与 `setWpVideoAllowed()`，**手动关闭后会持久记住**。设置面板文案同步（"动态壁纸：开（默认）" / "关（省内存）"）。
  - 实测（外壳窗口打开）：**7 个 WebView2 进程 / 1070.6 MB**（视频在播放）；**关窗后 0 个 / 0 MB**。
  - 权衡：窗口打开时的内存回到改动前水平（约 1.07 GB）。想省内存时在「界面风格 → 动态壁纸」点一下切静态图，可降到约 525 MB；关窗则始终归零。
