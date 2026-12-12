# Personal University OS V1

一个**独立**的个人系统，长在 Cairn + Pigeon 之上，但**不依赖**它们才能运行。

```
Personal University OS          ← 本仓库：个人上下文 / 记忆 / 状态 / 决策 / 工作流
        ↓
Orchestrator                    ← 15 步推理流程 + Context Selection
        ↓
Capability Layer（Tool Registry + Permission + Audit）
        ↓
Cairn（capability / integration） ｜ Pigeon（communication / remote execution）
        ↓
外部工具 / 设备 / 服务
```

## 30 秒跑起来

```bash
python run.py init          # 建好个人数据目录
python run.py status        # 看状态（空系统也能跑）
python run.py selftest      # 用虚构学生跑完 14 项验收
python run.py morning       # 晨间简报（会读 Cairn 的日程/任务）
python run.py ask "本周该把注意力放在哪"
python run.py learning serve --dev   # 本地 Learning Workspace（隔离开发数据）
```

只想验证不影响任何东西的版本：`python tests/run_tests.py`（739 项测试，全离线）。

## 现在就能用的命令

| 组 | 命令 |
| --- | --- |
| 基础 | `init` · `status` · `selftest` · `export --to <目录>` · `purge --yes [--all]` |
| 学习工作台 | `learning serve --dev [--port 8765]` · `learning status --dev [--json]`（不传 `--dev` 时必须显式给 `--data-dir`） |
| 编排 | `ask "<你的请求>" [--execute]` |
| 上下文 | `ctx add <type> <内容> [--key K] [--domain D]` · `ctx list` · `ctx confirm <id>` · `ctx stale <id>` · `ctx conflicts` · `ctx import <file.json>` |
| 记忆 | `mem add <内容> [--tier semantic]` · `mem search <词>` · `mem get <id>` · `mem confirm/archive/delete <id>` · `mem export --to f.json` |
| 目标/项目/任务 | `goal add/list/outcome` · `project add/update/list` · `task add/done/list/duplicates` |
| 机会 | `opp add …` · `opp list` · `opp show <id>` |
| 工具与权限 | `tools list` · `tool <name> --payload '{...}'` · `perm pending/approve/deny <id>` |
| 审计 | `audit tail -n 20` · `audit explain` |
| 成本 | `cost [--session 文件] [--limit 50]` |
| 工作流 | `morning` · `evening [--commit-memory]` · `weekly` · `plan <目标>` · `review <目标>` · `decision "<问题>"` · `opportunity <id\|关键词>` |
| 证据与同步 | `source list\|show\|register\|enable\|disable\|doctor\|adapters` · `sync run [--source id] [--dry-run] [--retention]` · `sync status` |
| 世界观察 | `observe run\|list\|show\|transition\|summary\|device`（统一观察、相关性、候选与生命周期） |
| 排期提议 | `schedule propose\|list\|show\|confirm\|reject`（无日期任务；不改 Cairn） |
| 证据 | `evidence list\|show\|add\|why\|conflicts\|summary` |
| 设备与事件 | `device list\|register\|heartbeat\|sweep` · `event tail\|stats\|replay` |
| 完成判据 | `criteria set <task> --spec '<json>'` · `criteria show\|clear <task>` · `task evaluate <task> [--apply]` · `task why <task>` |
| 状态自检 | `state verify` · `state repair` · `state rebuild` |
| Agent 协议 | `agent "<请求>" [--execute] [--json]` · `context "<请求>" [--no-sync]` · `freshness` · `session list\|show\|tail` |
| 真实来源 | `source register --type FILESYSTEM\|GIT\|CALENDAR\|EMAIL --scope '<json>'` · `sync run` · `timeline "<关键词>"` |
| Agent 工具面 | `api --list` · `api <uos.工具名> [--payload '<json>']` · `api --batch`（stdin 逐行 JSON） |
| 多设备 | `device register\|list\|scope\|set-scope\|token\|revoke\|queues` · `queue push\|show\|pull` · `conflict list\|resolve` · `remote exec\|jobs` |
| 提议（Agent 不能直写的） | `propose fact\|preference\|goal\|constraint\|decision\|memory\|observation …` · `propose list\|pending\|confirm\|reject` |
| 插件：附件归档 | `attach rules\|plan\|apply\|pending\|resolve\|log` |
| 资源层 | `resource providers` · `resource search "<关键词>" [--provider id] [--category …] [--json]` · `resource show <provider> <id>` · `resource account [provider]` · `resource options <provider> <id>` · `resource bridge-ingest --kind … --url …` · `resource captures` |
| Agent 适配器 | `mcp manifest [--json]` · `mcp serve [--agent 名字] [--read-only]`（stdio 上的 MCP 服务端；`--read-only` 为服务端白名单边界） · `mcp smoke [--keep]`（端到端演练） |
| 显示层只读面 | `integration views` · `integration today_summary\|status_snapshot\|projects_overview\|evidence_list\|evidence_detail\|sessions_summary\|health_snapshot [--json]` · `integration install-cairn\|uninstall-cairn [--apply]` |
| 研究线 ④ 的前置件 | `integration snapshot-tasks`（每天一次任务快照，幂等）· `integration postponements`（从快照算真·顺延次数） |
| 工作流运行器 | `workflow list` · `workflow run <名字> [--scheduled-at …] [--isolate] [--timeout N]` · `workflow runs [-n N]` · `workflow show <job_id>` · `workflow runtime [名字]` · `workflow receipts [名字]` · `workflow recover [名字]` |
| 睡眠（第一版） | `sleep add --start "<时间>" --wake "<时间>" [--estimated]` · `sleep import <file.json\|csv>` · `sleep list` · `sleep baseline [--days 7]` · `sleep plan` |
| 任务监督（2.6） | `supervise [--limit N] [--days N]` · `contract set <ref> --done "…" --evidence tests_passed [--policy …]` · `contract show\|list\|rm` |
| 专注复盘（2.5） | `focus sessions` · `focus capture` · `focus show <ref>` · `focus checkin <ref> --note "…"` |
| 兴趣推荐（2.7 只读一半） | `interests list\|add\|mute\|unmute\|rm\|seed` · `library list\|status\|stats` · `recommend [--week W] [--music-cap N] [--video-cap N] [--no-write]` |
| 对外写入（2.7 第 5/6 步） | `playlist plan\|list\|show\|approve <id> [--allow-network]\|reject\|credentials` · `download policy [--auto on\|off] [--network on\|off]\|plan` |
| Apple Music 接入 | `playlist howto`（怎么拿令牌）· `playlist login --dev-token … --user-token …`（存令牌 + 立刻自检）· `playlist status`（凭据 / 店面 / 歌单总览） |
| 自动执行（第 5/6 步） | `playlist verify` · `playlist auto <id> [--allow-network]` · `grant create\|list\|show\|revoke` · `download backends\|run [--yes]` · `recommend [--no-catalog]` |
| 我的资料（离线底账） | `music playlists\|export <歌单>\|find <曲名>\|cache` · `bangumi import\|show <名字>\|list [--status …]` |
| 《每周推荐》与需求 | `yici import\|weeks\|playlist [--week W]\|anime [--register-tv]\|anime-source <名字> --url …` · `watch add\|list\|check [名字]\|show\|rm` |
| 晨报（2.3） | `daily yesterday [--day D]` · `daily today` · `daily brief` · `workflow run morning_review` |
| 简报产物与调度 | `briefing show MORNING\|EVENING [--date D]` · `briefing generate ...` · `briefing status` · `api uos.briefing.get` |
| 自主观察回路 | `workflow run world_observation_loop`（同步已注册来源 + 候选 + 排期提议 + 主动结论） |
| 晚报（2.4） | `workflow run evening_review` · `workflow run evening_opportunity_review` · `draft list\|show\|new\|edit\|status\|export` · `notify status\|prepare morning\|evening` |

## 三条设计底线

1. **代码与个人数据分开**：代码在 `university_os/`，你的全部数据在 `personal/`（一个目录 = 可整包带走 / 可一次删掉）。
2. **没有 LLM、没有 Cairn、没有 Pigeon 也能跑**：三者都是**可选**输入，缺了会如实降级并说明，不假装成功。
3. **影响现实世界的动作必须过权限层**：GREEN 自动、YELLOW 要确认、RED（付款 / 删除 / 提交 / 发布 / 发送 / 不可逆）必须逐次人工确认，且批准**一次一用**。

## Learning Workspace（G1-A）

`learning serve --dev` 启动仅监听 `127.0.0.1` 的本地网页。开发数据落在仓库内被忽略的
`.scratch/learning-workspace-dev/`，不读写 `personal/`：

```bash
python run.py learning serve --dev
```

实际操作链是：建立 Learning Project → 添加 Learning Unit 与前置关系 → 开始 Study Session →
保存原始回答/笔记和 Evidence → 返回项目或重启后继续。自评最高只到 `UNDERSTOOD`；在真正接入
独立评估器前，不会伪造 `VERIFIED` 或 `RETAINED`。契约见
[`contracts/learning_workspace.v1.schema.json`](contracts/learning_workspace.v1.schema.json)。

Cairn 的统一“学习”页是同一份 UOS Learning 数据的日常入口。Cairn 的
`/api/learning/*` 只能用固定 argv + stdin 调
`python run.py --data-dir <UOS 目录> learning api --stdin`，不直接读写 UOS JSON；
学习数据唯一 writer 仍是 University OS。

### Learning Prompt Compiler

统一学习页的“学习对话”先把自然语言在本地编译为版本化 `LearningTaskSpec`：

```text
原始问题 → 任务类型 → 相关 UOS Learning 上下文 → Tutor/Examiner/Mapper
→ typed task + role prompt + context + original message
→ 现有 Agent Gateway（单次主模型调用）
```

编译器本身不调用模型、不产生费用，也不会虚构 learner level、完成单元或 Evidence。
角色定义在 `university_os/learning_roles/`，任务契约在
`contracts/learning_task_spec.v1.schema.json`，交互 trace 在
`contracts/learning_interaction.v1.schema.json`。

### Learning Project Auto-Builder

系统性学习需求会进入可恢复的四阶段生产线：

```text
自然语言需求
→ 上下文组装
→ Mapper 蓝图（Learning outcomes / diagnosis / adaptive rounds / workload）
→ Cairn 实际课程资源检索与 provenance
→ Tutor 版本化 lecture-style handbook
→ 用户逐节审阅与修订
→ 用户批准
→ 创建 UOS Project + Path/Unit prerequisites + handbook association
```

契约：

- `contracts/learning_project_proposal.v1.schema.json`
- `contracts/learning_handbook.v1.schema.json`

阶段和失败状态持久化；资源或手册失败可从最后完成阶段继续，不重复已完成 Mapper/资源。
`learning_test_fixture.py` 只在显式 `UNIVERSITY_OS_TEST_MODE=1` 时用于隔离浏览器测试，
正常运行时直接使用现有 Agent Gateway。

### Learning Portfolio and Course Lifecycle

Learning 数据在原有单一 JSON Collection 中增量增加三类对象：

- `course_profiles`：不绑定学期的课程身份、别名、通用主题与历史 Offering；
- `course_offerings`：某一学期的材料、项目、状态、评估摘要与归档信息；
- `learning_domains`：跨学期长期领域，以及其关联课程与生成项目。

初始组合为四门 FA26 Offering 加四个长期领域。bootstrap 幂等；快速添加单门/批量课程会
复用相同 Course Profile，并按 `(profile_id, semester)` 防止重复 Offering。课程资源只保存
Cairn stable ref，不复制文件本体。归档不删除任何历史记录。

契约：

- `contracts/learning_portfolio.v1.schema.json`
- `contracts/learning_workspace.v1.schema.json`（增量扩展）

### Daily Quick Capture and Assessment

`university_os/learning_daily.py` 提供纯本地、确定性的 Quick Learning Capture：

- 从明确中文/英文语句提取时长、学习动词、活动类型、理解点、疑问、实践输出与完成意图；
- 使用页面 Project/Unit context；明显无法关联时不阻塞保存，原文进入 Learning Inbox，
  不伪造 project/unit/session/evidence，之后可修正关联；
- 已关联记录一次确认后原子写入 Activity、Session、Evidence，并更新 Activity workflow；
- `VERIFIED / RETAINED` 不能由自述或 Quick Capture 产生；
- 支持活动修正、Learning Inbox 归类、revision history 和 workflow 状态撤销。
- Study Session 记录真实开始/结束时间与经过时长；结束计时不等于 Unit 完成或 mastery。
- Examiner 答案先按稳定 operation id 保存一次 Evidence；反馈具备
  `PENDING / COMPLETED / FAILED`、安全重试、历史 feedback version 与 rubric/evaluator version。

活动契约：`contracts/learning_activity.v1.schema.json`。

### Evidence-Derived Operational Progress (G1-H)

`LearningWorkspace.home/get_project` now derives a presentation layer from the existing
Session/Activity/Evidence records without adding a progress database:

- Activity state, Learning Evidence and Knowledge Mastery remain separate.
- Each Unit exposes completion conditions, evidence refs, basis labels
  (`SYSTEM_OBSERVED / USER_REPORTED / ASSESSMENT_DERIVED / AGENT_PROPOSED / HUMAN_CONFIRMED`)
  and remaining uncertainty.
- Evidence coverage is reported as `Units with saved output / Units with explicit exit criteria`;
  `percent` remains only a compatibility projection and is not a mastery measure.
- A completed session records real elapsed time but cannot award mastery.
- Legacy OPEN sessions are shown in a recovery panel. Users may resume them, or explicitly close
  them; a session older than 24 hours is recorded as `CANCELLED` with zero credited duration and
  no fabricated Evidence.
- Quick Capture remains `USER_REPORTED`; Examiner-linked output is `ASSESSMENT_DERIVED`.
- The single next action includes its reason, evidence basis and `changes_calendar=false`.
- Reader page telemetry is not fabricated. External PDFs, paper notes and other apps remain
  unobservable unless the user explicitly captures them.

### Contextual Teaching, TOEFL Pack, Publishing and External Materials

`university_os/learning_experience.py`、`learning_toefl.py`、`learning_materials.py`
和 `learning_publishing.py` extend the existing Learning aggregate without creating a second
Learning database or a ninth top-level project.

- Study Workspace uses one contextual composer. Auto routing selects Tutor, Examiner or Mapper,
  with a compact manual override; a focused Tutor answer does not return the complete Handbook.
- Tutor context is bounded to the current project/unit, recent Activity/Evidence, unresolved
  topics, reviewed resources, Examiner feedback and relevant Handbook sections. Chinese-first
  teaching preserves standard English technical terms.
- Tutor answers can be deliberately appended to a Handbook section. The old version remains
  intact and the operation creates a new version.
- Examiner feedback produces one deterministic, evidence-triggered learning adaptation at a time.
  Accept/reject is user-controlled; calendar, course and mastery state are never silently changed.
- The TOEFL Preparation Pack belongs to `英语与 TOEFL`. Unknown target scores, actual exam dates,
  four-skill baselines and weekly availability remain explicit `UNKNOWN` values.
- External materials arrive through a Pending Material Inbox. Transport receipt, byte retrieval,
  inspection and user classification are separate states.
- Handbook publishing writes versioned PDFs and a `latest.pdf` pointer outside the application,
  with SHA-256 receipts and atomic replacement.

Contracts:

- `contracts/learning_toefl_pack.v1.schema.json`
- `contracts/learning_external_material.v1.schema.json`
- `contracts/learning_handbook_publication.v1.schema.json`
- `contracts/learning_adaptation.v1.schema.json`

## Research Workspace (G2-R1 / G2-R2 / G2-R3)

Research is a separate domain and UI from Learning. `python run.py research status` reads the same
local JSON/JSONL conventions without creating another database.

The Research Workspace supports:

- research projects and lifecycle stages;
- paper identity, source state and version relations;
- separate imported-literature, inspected-paper, metadata-only and search-candidate counts;
- preprint / under-review / accepted / peer-reviewed publication status;
- structured notes with exact page/section references;
- claims with supporting/contradicting literature and explicit uncertainty;
- research questions, candidate gaps and competing hypotheses;
- user decisions with preserved reasons;
- public dataset provenance and protocol drafts;
- benchmark roles and feasibility assessments distinct from dataset license;
- immutable run records with environment, seed, command, logs, artifacts, metrics, deviations and
  reproduction status;
- versioned Research Memos and external PDF receipts.

The `Agent Memory & Context Continuity` project remains a bounded exploration and not an approved
question or novelty claim. G2-R1 deepens the literature and benchmark audit, recommends one
retrieval-only pilot, and keeps the riskiest direction as a future extension. The protocol remains
`DRAFT`; no LongMemEval-S download, experiment or paid reader call occurs until the user approves the
question, dataset download, metrics and resource budget.

G2-R2 adds the executable retrieval-preparation layer:

- `python run.py research retrieval --help` exposes `test-fixtures`, `preflight`, `download-plan`,
  `download-s` and `run`;
- BM25 lossless history, deterministic structure-guided event/entity retrieval, fixed equal-weight
  RRF hybrid and a deterministic query-text-feature router share one parser, tokenizer, 8192-token
  evidence budget, metric implementation and immutable manifest writer;
- grouping uses history hashes, the evaluator reports binary evidence-session Recall@5/@20 and
  NDCG@10, and bootstrap resamples whole history groups;
- `download-s` requires the exact approval token and verifies snapshot, size and SHA-256 before
  accepting the file; `run` requires both the verified dataset and the exact CPU-only run token;
- TEST_ONLY synthetic fixtures are visibly non-scientific and cannot be presented as benchmark
  results.

The live state remains `IMPLEMENTATION_READY / WAITING_FOR_DATASET_APPROVAL`. No S/M/V2 large file,
reader model, paid API, GPU or external compute is used.

G2-R3 adds the operational Research layer:

- `research_ideas` stores candidate directions separately from formal Projects; the current
  `Task-Adaptive Evaluation for Agent Analysis` remains `QUESTION_CANDIDATE`.
- Project detail derives a four-question Portfolio, a 14-step Start Research path, a current
  Protocol v3 Run Plan, a phase-based Monitor and an empty Results Viewer.
- The historical v1 planned Run remains preserved and separate from the current v3 plan.
- Dataset and experiment approval require exact tokens and user decisions; neither starts a
  download or run.
- All 13 literature records have versioned reading cards with Chinese summaries, Tier A/B/C
  priority, exact stored page/section refs, reading questions and RQ links.

Contract:

- `contracts/research_workspace.v1.schema.json`

## 文档地图

| 文件 | 回答什么问题 |
| --- | --- |
| [先看这个.md](先看这个.md) | 30 秒版：怎么跑、成果在哪、哪些还是桩、下一步做什么 |
| [REVIEW_GUIDE.md](REVIEW_GUIDE.md) | **审阅者入口**：按顺序看什么、怎么验证、完成度总表、隐私与边界说明 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Phase 0 侦察结果：Cairn / Pigeon 各能干什么、哪些必须别动、本机还有哪些能借力的东西 |
| [FINAL_ARCHITECTURE.md](FINAL_ARCHITECTURE.md) | 做完之后系统长什么样、每个模块负责什么 |
| [BUILD_DECISIONS.md](BUILD_DECISIONS.md) | 关键取舍与理由（包括"为什么不引入 X"） |
| [BUILD_LOG.md](BUILD_LOG.md) | 按时间线做了什么、验证了什么、token 花了多少 |
| [TEST_REPORT.md](TEST_REPORT.md) | 历史阶段测试；当前基线以 `python tests/run_tests.py` 的 825/825 为准 |
| [BRIEFING_LOOP.md](BRIEFING_LOOP.md) | 简报契约、自动调度、观察阶段、回执边界与开源组件取舍 |
| [FUTURE_IMPROVEMENTS.md](FUTURE_IMPROVEMENTS.md) | Red Team 复查的 MEDIUM / LOW 问题清单 |
| [PERSONAL_CONTEXT_IMPORT.md](PERSONAL_CONTEXT_IMPORT.md) | 之后怎么把你的真实 Personal Context 导进来 |
| `personal/reports/` | **你的**个人基线与决策上下文（Phase 4 生成；在个人数据目录里，不随 zip 分发） |
| [EVIDENCE_ARCHITECTURE.md](EVIDENCE_ARCHITECTURE.md) | Phase 16：证据模型、置信度策略、为什么"证据 ≠ 完成" |
| [SYNC_ARCHITECTURE.md](SYNC_ARCHITECTURE.md) | 同步流水线、七种异常情况、只读保证、状态重建 |
| [SOURCE_REGISTRY.md](SOURCE_REGISTRY.md) | 怎么注册一个来源（含可复制的命令）、隐私边界 |
| [EVENT_MODEL.md](EVENT_MODEL.md) | 事件日志为什么只追加、replay 与状态重算 |
| [COMPLETION_MODEL.md](COMPLETION_MODEL.md) | 完成判据、四档结论、`task why` 能回答什么 |
| [EVIDENCE_TEST_REPORT.md](EVIDENCE_TEST_REPORT.md) | Phase 16 的 39 项测试与真实来源实测结果 |
| [REAL_SOURCE_TEST_REPORT.md](REAL_SOURCE_TEST_REPORT.md) | Phase 5：4 类真实来源（Filesystem/Git/Calendar/Email）的测试、实测与验收 |
| [MULTI_DEVICE_TEST_REPORT.md](MULTI_DEVICE_TEST_REPORT.md) | Phase 6：多设备（PC/平板/手机）、离线队列、冲突、远程执行与十项验收 |
| [AGENT_CONTRACT.md](AGENT_CONTRACT.md) | Phase 17：Agent 与 University OS 的契约（能读什么、只能提议什么、14 步流水线、21 个 `uos.*` 工具） |
| [AGENT_CONTEXT_PACKET.md](AGENT_CONTEXT_PACKET.md) | `uos.agent_context()`：Agent 进门拿到的那一包（含 Context Selection 规格） |
| [AGENT_SESSION_MODEL.md](AGENT_SESSION_MODEL.md) | Agent Session：回答"刚才到底做了什么" |
| [AGENT_INTEGRATION_TEST_REPORT.md](AGENT_INTEGRATION_TEST_REPORT.md) | Phase 17 的 38 项测试（Test A–J 对照表） |
| [AGENT_ADAPTER_REPORT.md](AGENT_ADAPTER_REPORT.md) | Phase 8：Agent Adapter / MCP —— 清单生成、stdio 服务端、官方 SDK 联调结果、以及"真实 LLM 仍未验证"的说明 |
| [ATTACHMENT_ROUTER.md](ATTACHMENT_ROUTER.md) | 插件：邮件附件按名称自动归位（含平板侧要做什么） |
| [docs/resource-layer/sjtu-grape-research.md](docs/resource-layer/sjtu-grape-research.md) | Phase 7 研究：葡萄的登录/API/RSS/NexusPHP 结构、Browser Adapter 与桥的可行性、安全与账号风险模型（每条结论带 `[OFFICIAL]`…`[UNKNOWN]` 标注） |
| [RESOURCE_LAYER_TEST_REPORT.md](RESOURCE_LAYER_TEST_REPORT.md) | Phase 7：资源层的 31 项测试、本地库实测、葡萄侧的"诚实拒绝"与未验证项 |
| [PHASE9_RELIABILITY_REPORT.md](PHASE9_RELIABILITY_REPORT.md) | Phase 9：审批绑定、事件来源、标准 MCP 会话、Cairn 待办、成本闸门 —— 修了什么、怎么验的、还差什么 |
| [PERSONAL_OS_WORKFLOW_BLUEPRINT.md](PERSONAL_OS_WORKFLOW_BLUEPRINT.md) | 三项目 + Agent 的工作流蓝图：架构图、逐项审计（五档）、七个 workflow 契约、定时策略、Agent Runtime 限制、权限矩阵、分阶段计划 |
| [PERSONAL_OS_DATA_CONTRACT.md](PERSONAL_OS_DATA_CONTRACT.md) | 三方的字段级权威契约：谁是谁的真相、跨项目引用格式（`ext:<system>:<kind>:<id>`）、`uos.workflow_run.v1`、写入边界、降级语义 |
| [WORKFLOW_RUNNER_REPORT.md](WORKFLOW_RUNNER_REPORT.md) | Phase B1「立轴」：run 契约、幂等/超时/失败留痕、证据与会话、触发器现状（等 A14） |
| [SLEEP_ADAPTIVE_PLANNING_REPORT.md](SLEEP_ADAPTIVE_PLANNING_REPORT.md) | 睡眠第一版（Prompt 1）：手动/文件导入、7 天稳健基线、只出建议不改日历、三条禁令怎么落的 |
| [FOCUS_TASK_SUPERVISION_REPORT.md](FOCUS_TASK_SUPERVISION_REPORT.md) | §2.5/§2.6：专注复盘 + 任务监督 —— 五档结论、完成条件（只有人能写）、延期归因、无数据时的诚实降级 |
| [WEEKLY_INTEREST_REPORT.md](WEEKLY_INTEREST_REPORT.md) | §2.7（Prompt 5 的只读一半）：兴趣标签、统一资料库、去重与每周上限、Apple Music **只给搜索链接**、葡萄"待验证来源"、两个实测 bug 的修法 |
| [AUTOMATION_REPORT.md](AUTOMATION_REPORT.md) | §2.7 的执行面：**三把钥匙**（凭据 / 常设授权 / 网络开关）、MusicKit 客户端、目录搜索把标签变成真实曲目、三个下载通道、五道前置条件、空歌单等实测 bug |
| [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) | 三个验收指标的实测：① 导出「Example Playlist」25 首为 markdown ② 每周推荐歌单**只差凭据**（4 首 id 已备好）③ Example Series 下载的**缺口逐条列出**（来源 + 下载器） |
| [MORNING_EVENING_REPORT.md](MORNING_EVENING_REPORT.md) | §2.3/§2.4：晨报的**跨日对比**（含真·顺延次数）与**调整建议**；晚报的**机会汇总**与**可编辑回复草稿**（永远不代发）；通知通道现状 |
| [WORLD_OBSERVATION.md](WORLD_OBSERVATION.md) | 统一世界观察、生命周期、无日期任务排期、ADB/StarNote 与导出消息边界 |
| [APPLE_MUSIC_SETUP.md](APPLE_MUSIC_SETUP.md) | 让系统直接读写你的 Apple Music 账号：**2 分钟**拿到两串令牌（一条控制台指令）→ 读歌单 / 监测「Example Playlist」/ 建每周推荐歌单 / 加曲目 |
| [PERSONAL_OS_MODULE_CONTRACT.md](PERSONAL_OS_MODULE_CONTRACT.md) | **Phase 12 模块契约**：Cairn / UOS / Pigeon / Agent Runtime 的职责边界、字段级数据权威、接口与失败语义、权限矩阵、验收场景、已验证/未验证清单 |

MIT。零第三方依赖（只用 Python 标准库）。

