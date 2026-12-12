"""TOEFL preparation pack inside the existing English and TOEFL domain."""
from __future__ import annotations

import copy
import hashlib
import re

from .learning import LearningNotFound, LearningValidationError, _text, find_by_id
from .store import now_iso, uid

PACK_KEY = "toefl_preparation_pack"
PACK_SCHEMA = "uos.learning.toefl-pack.v1"
SKILLS = ("reading", "listening", "speaking", "writing")
BASELINE_STATES = {
    "NOT_ASSESSED",
    "BASELINE_PENDING",
    "BASELINE_IN_PROGRESS",
    "BASELINE_RECORDED",
    "IMPROVEMENT_IN_PROGRESS",
    "NEEDS_REMEDIATION",
    "TARGET_EVIDENCE_PENDING",
    "TARGET_EVIDENCE_MET",
}


def _source_by_type(sources: list[dict], resource_type: str) -> dict | None:
    return next(
        (row for row in sources if row.get("resource_type") == resource_type),
        None,
    )


def _source_ref(source: dict | None) -> str:
    if not source:
        return "UNKNOWN"
    return source.get("snapshot_ref") or safe_source_url(source.get("url", ""))


def safe_source_url(url: str) -> str:
    value = str(url or "").strip()
    if not value:
        return ""
    return f"cairn:web:{hashlib.sha256(value.encode('utf-8')).hexdigest()[:16]}"


def _coverage(sources: list[dict]) -> dict:
    return {
        "total": len(sources),
        "inspected": sum(row.get("inspection_state") == "INSPECTED" for row in sources),
        "metadata_only": sum(row.get("inspection_state") != "INSPECTED" for row in sources),
        "official_ets": sum(row.get("authority") == "ETS_OFFICIAL" for row in sources),
        "public_educational": sum(
            row.get("authority") == "PUBLIC_EDUCATIONAL" for row in sources
        ),
    }


def _task_source(sources: list[dict], section: str) -> dict | None:
    return next(
        (
            row for row in sources
            if row.get("resource_type") == "section_guidance"
            and section in str(row.get("title", "")).lower()
        ),
        None,
    )


def _handbook_markdown(pack: dict) -> str:
    sources = pack.get("sources") or []
    format_source = next(
        (
            row for row in sources
            if row.get("resource_type") == "format"
        ),
        None,
    )
    score_source = _source_by_type(sources, "score_guidance")
    reading_source = _task_source(sources, "reading")
    listening_source = _task_source(sources, "listening")
    speaking_source = _task_source(sources, "speaking")
    writing_source = _task_source(sources, "writing")
    prep_source = _source_by_type(sources, "preparation_index")
    refs = {
        "format": _source_ref(format_source),
        "score": _source_ref(score_source),
        "reading": _source_ref(reading_source),
        "listening": _source_ref(listening_source),
        "speaking": _source_ref(speaking_source),
        "writing": _source_ref(writing_source),
        "prep": _source_ref(prep_source),
    }
    profile = pack.get("profile") or {}
    skills = pack.get("skills") or {}
    source_rows = "\n".join(
        "| {authority} | {title} | {state} | `{ref}` |".format(
            authority=row.get("authority", "UNKNOWN"),
            title=str(row.get("title", "")).replace("|", "\\|"),
            state=row.get("inspection_state", "UNKNOWN"),
            ref=row.get("snapshot_ref") or safe_source_url(row.get("url", "")),
        )
        for row in sources
    )
    return f"""# TOEFL Preparation Handbook（2026 改革后 · 中文优先）

> 生成日期：2026-11-21  
> 适用格式：TOEFL iBT，2026-01-21 之后  
> 当前资料来源：{_coverage(sources)["inspected"]} / {len(sources)} 个页面已实际读取并检查  
> 旧版 0–120 分数只作为历史/过渡参考，不用于冒充当前四科 1–6 基线。

## 0. 使用边界

**OFFICIAL FACT**：ETS 说明，自 2026-01-21 起 TOEFL iBT 使用 1–6 分制，四科和总分均以
0.5 分递增；改革后的两年过渡期内还会提供可比的 0–120 总分参考。[source: {refs['score']}]

**LEARNING RECOMMENDATION**：备考记录必须区分 *官方历史成绩*、*当前诊断*、*练习估计*。
没有实际作答时，四科状态保持 `NOT_ASSESSED`，不得用旧总分推算新分制能力。

本工作包属于现有「英语与 TOEFL」长期领域，不是第九个 Learning Project。

## 1. 当前考试结构

| Section | Task types | Items | Approx. base time |
| --- | --- | ---: | ---: |
| Reading | Complete the Words / Read in Daily Life / Read an Academic Passage | 50 | 30 min |
| Listening | Listen and Choose a Response / Listen to a Conversation / Listen to an Announcement / Listen to an Academic Talk | 47 | 29 min |
| Writing | Build a Sentence / Write an Email / Write for an Academic Discussion | 12 | 23 min |
| Speaking | Listen and Repeat / Take an Interview | 11 | 8 min |

**OFFICIAL FACT**：上表来自 ETS 2026 改革后 Test Content 页面。[source: {refs['format']}]

ETS 同时说明该考试是自适应测试，实际题量与时间可能变化，并建议为完整考试预留约两小时。
因此上表是 **approx. base time**，不是每次考试的固定倒计时。

## 2. Reading（阅读）

### 2.1 任务目标

- **Complete the Words**：在短文中补全部分缺失单词，考词汇量与语境推断。
- **Read in Daily Life**：阅读通知、消息、简短信息文本，考主旨、关键细节与隐含意义。
- **Read an Academic Passage**：阅读大学课程风格的短学术文章，考主旨、支持细节与重要词汇。

**OFFICIAL FACT**：三类任务定义来自 ETS Reading 页面；文章所需信息应在文内，不要求先验学科知识。
[source: {refs['reading']}]

### 2.2 练习方法

**LEARNING RECOMMENDATION**

1. 每日先做 10 分钟词汇语境补全，再做一篇短阅读。
2. 每篇只记录三类错误：定位错误、句子关系错误、词汇误解。
3. 订正时写出“答案在原文哪一句、为什么其他选项不成立”。
4. 下一轮复习只重做错因相同的题，不重复刷已经稳定的题。

### 2.3 常见失误

- 用背景知识替代原文证据。
- 只抓关键词，不判断转折、指代和因果。
- 把“文中提到”误当成“回答问题所需”。

## 3. Listening（听力）

### 3.1 任务目标

- **Listen and Choose a Response**：听 spoken prompt 后选最合适回应，考意图、含义和口语模式。
- **Listen to a Conversation**：校园生活对话，考主旨、细节、说话者意图和隐含意义。
- **Listen to an Announcement**：学术或校园通知，考目的、关键信息和下一步动作。
- **Listen to an Academic Talk**：教授或专家短讲座，考主旨、支持细节、组织、推断和习语。

**OFFICIAL FACT**：音频较短；可记笔记；可能出现北美、英国、新西兰或澳大利亚口音。
[source: {refs['listening']}]

### 3.2 练习方法

**LEARNING RECOMMENDATION**

1. 第一遍不暂停，只记“人物/目的/结构/数字/转折”。
2. 第二遍补全漏掉的逻辑关系，不逐字听写。
3. 对 Announcement 固定写出“谁需要做什么、何时、例外是什么”。
4. 对 Academic Talk 固定画三层结构：主题 → 两个支持点 → 例子/结论。
5. 错误日志记录漏听原因是语速、连读、词汇、注意力还是逻辑。

## 4. Writing（写作）

### 4.1 任务目标

- **Build a Sentence**：排列词或短语，形成语法完整、语义自然的句子或问题。
- **Write an Email**：在学术或社交情境中提出请求、提供信息或提出方案。
- **Write for an Academic Discussion**：在在线课堂讨论中表达并支持观点，回应他人观点，保持学术语气。

**OFFICIAL FACT**：写作在电脑键盘完成；评分关注沟通是否清楚有效，而不是一次写出完美初稿。
[source: {refs['writing']}]

### 4.2 写作流程

**LEARNING RECOMMENDATION**

1. 先写一句 purpose statement：这封邮件/讨论帖要让读者知道什么、做什么。
2. Email 使用四段：目的 → 必要背景 → 明确请求/方案 → 礼貌收尾。
3. Academic Discussion 使用“立场 → 理由 → 具体例子 → 回应另一观点 → 收束”。
4. 交卷前只检查四类问题：任务覆盖、句子边界、指代、重复。
5. 每次保存初稿、修改稿和错误标签，不覆盖旧稿。

## 5. Speaking（口语）

### 5.1 任务目标

- **Listen and Repeat**：听短句并准确复述，考语音加工与清晰可懂度。
- **Take an Interview**：回答学术/校园情境的模拟访谈问题，考清晰度、自然节奏、词汇和语法。

**OFFICIAL FACT**：Speaking 通过麦克风录音；情景以学术和校园生活为主，不要求专业背景。
[source: {refs['speaking']}]

### 5.2 练习方法

**LEARNING RECOMMENDATION**

1. Listen and Repeat 每次 5 句，先抓意群，再录音对比。
2. Interview 使用 30 秒提纲：立场 → 一个理由 → 一个例子。
3. 复盘优先顺序：能否听懂 > 是否表达完整 > 语法词汇 > 口音细节。
4. 保存转写和录音引用；没有录音时不要标记“已练口语”。

## 6. 2026 改革后的备考路线

### Phase A — Source orientation

- 读官方结构、评分说明和四科任务定义。
- 确认考试日期与报名状态；未报名时日期不是 committed deadline。

### Phase B — 分科基线

一次只做一个 skill。每科至少保存一条真实输出：

- Reading：答案 + 错因；
- Listening：答案 + 笔记/音频引用；
- Speaking：录音或转写；
- Writing：初稿 + rubric 自评。

### Phase C — 定向训练

按基线证据分配时间，不平均切四份。若尚无可比较分数，先做等量小样本诊断，再重排。

### Phase D — 综合与模考

- 每周最多一次完整模拟，避免把大量时间花在“测试”而不是“学习”。
- 模考后 24 小时内完成错因归类和下一周计划调整。

### Phase E — 保持与考前

- 用延迟回忆而不是连续重读。
- 考前一天只做口语热身和流程检查，不刷整套。

## 7. 当前个人准备状态

| Field | Value |
| --- | --- |
| Exam type | {profile.get('exam_type', 'TOEFL iBT')} |
| Format | {profile.get('exam_format', '2026-01-21+')} |
| Intended date | {profile.get('intended_test_date') or 'UNKNOWN'} |
| Date status | {profile.get('test_date_status', 'UNKNOWN')} |
| Target overall | {profile.get('target_overall') or 'UNKNOWN'} |
| Target sections | {profile.get('target_sections') or 'UNKNOWN'} |
| Prior official score | {profile.get('prior_official_score_summary', 'UNKNOWN')} |
| Current baseline | {profile.get('baseline_state', 'NOT_ASSESSED')} |
| Preparation stage | {profile.get('preparation_stage', 'SOURCE_ORIENTED')} |

四科当前状态：

| Skill | Baseline state | Next action |
| --- | --- | --- |
""" + "\n".join(
        f"| {skill.title()} | {skills.get(skill, {}).get('baseline_state', 'NOT_ASSESSED')} | "
        f"{skills.get(skill, {}).get('next_action', '安排一次短基线')} |"
        for skill in SKILLS
    ) + f"""

## 8. 当前可用资料

| Authority | Source | Inspection | Ref |
| --- | --- | --- | --- |
{source_rows}

**来源说明**：`INSPECTED` 表示本次已取得并检查正文；`METADATA_ONLY` 表示官方入口已确认，
但仍需要交互浏览器或登录态，不能把其中的具体题目冒充已作答或已核验题库。

## 9. 2026 后真实考试题目研究状态

- SJTU 葡萄本地桥当前只有默认列表和账号页，没有取得可作为证据的 TOEFL 搜索页；
  因此实际检查到的葡萄 post-2026 题目数为 **0**，这不等于站内全站结果数为零。
- 不把旧版托福题当成新版真题。
- 不把普通社区练习标成 `REPORTED_REAL_EXAM`。
- 后续通过 Cairn 葡萄桥导入页面后，只记录：发布日、实际考试日（若明确）、任务类型、
  证据类别、置信度、来源链接和必要的短摘录。

**COMMUNITY OBSERVATION**：当前没有足够样本，不能给新版题型频率或“必考趋势”下结论。

## 10. 来源映射

| Handbook section | Supporting sources | Evidence type |
| --- | --- | --- |
| Exam structure / timing | ETS Test Content | OFFICIAL FACT |
| Score interpretation | ETS Understand Scores + Score Scale Update | OFFICIAL FACT |
| Reading tasks | ETS Reading + EAP Foundation Reading | Official + learning recommendation |
| Listening tasks | ETS Listening + EAP Foundation Listening/Note-taking | Official + learning recommendation |
| Writing tasks | ETS Writing + Purdue OWL / EAP Foundation Writing | Official + public educational |
| Speaking tasks | ETS Speaking + EAP Foundation Speaking | Official + learning recommendation |
| Practice routine | ETS preparation index + learning design | LEARNING RECOMMENDATION |

## 11. 下一步

{pack.get('plan', {}).get('next_action', '从四科中选择一科完成第一条真实基线。')}
"""


class TOEFLPackService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def _domain(self, state: dict):
        domain = next(
            (
                row for row in state.get("learning_domains", [])
                if row.get("key") == "english_toefl"
            ),
            None,
        )
        if not domain:
            raise LearningNotFound("English and TOEFL domain is missing")
        project = find_by_id(state.get("projects", []), domain.get("project_id"))
        if not project:
            raise LearningValidationError("TOEFL domain project is missing")
        return domain, project

    def _find_pack(self, state: dict):
        return next(
            (
                row for row in state.get("preparation_packs", [])
                if row.get("key") == PACK_KEY
            ),
            None,
        )

    def get(self) -> dict | None:
        state = self.storage.load()
        row = self._find_pack(state)
        return copy.deepcopy(row) if row else None

    def bootstrap(self, payload: dict) -> dict:
        existing = self.get()
        if existing:
            return existing
        state = self.storage.load()
        domain, project = self._domain(state)
        units = [
            row for row in state.get("units", [])
            if row.get("project_id") == project["id"]
        ]
        by_title = {str(row.get("title", "")).lower(): row for row in units}
        skill_map = {
            "reading": by_title.get("阅读"),
            "listening": by_title.get("听力"),
            "speaking": by_title.get("口语"),
            "writing": by_title.get("学术写作"),
        }
        sources = []
        for row in payload.get("sources") or []:
            source = copy.deepcopy(row)
            source["source_ref"] = (
                source.get("snapshot_ref")
                or safe_source_url(source.get("url", ""))
            )
            sources.append(source)
        profile = {
            "exam_type": "TOEFL iBT",
            "exam_format": "after-2026-01-21",
            "target_overall": payload.get("target_overall") or "UNKNOWN",
            "target_sections": payload.get("target_sections") or "UNKNOWN",
            "intended_test_date": payload.get("intended_test_date") or "UNKNOWN",
            "test_date_status": payload.get("test_date_status") or "UNKNOWN",
            "test_location_mode": payload.get("test_location_mode") or "UNKNOWN",
            "registration_status": payload.get("registration_status") or "UNKNOWN",
            "prior_official_scores": copy.deepcopy(
                payload.get("prior_official_scores") or []
            ),
            "prior_official_score_summary": payload.get(
                "prior_official_score_summary", "UNKNOWN"
            ),
            "baseline_state": "NOT_ASSESSED",
            "preparation_stage": "SOURCE_ORIENTED_BASELINE_PENDING",
            "academic_application_requirements": copy.deepcopy(
                payload.get("academic_application_requirements") or []
            ),
            "constraints": copy.deepcopy(payload.get("constraints") or []),
            "updated_at": now_iso(),
        }
        skill_rows = {}
        for skill in SKILLS:
            unit = skill_map.get(skill)
            skill_rows[skill] = {
                "unit_id": unit.get("id") if unit else "",
                "baseline_state": "NOT_ASSESSED",
                "practice_history": [],
                "weaknesses": [],
                "next_action": f"安排一次 TOEFL {skill} 短基线",
                "target_status": "UNKNOWN",
            }
        plan = {
            "phases": [
                {"id": "source_orientation", "status": "COMPLETED", "label": "资料与格式校准"},
                {"id": "baseline", "status": "PENDING", "label": "四科分次基线"},
                {"id": "targeted_training", "status": "PENDING", "label": "按证据定向训练"},
                {"id": "integrated_practice", "status": "PENDING", "label": "综合练习"},
                {"id": "mock_test", "status": "PENDING", "label": "模考检查点"},
                {"id": "test_ready", "status": "PENDING", "label": "考前流程与保持"},
            ],
            "weekly_template": {
                "diagnostic_phase": "Reading / Listening / Speaking / Writing 各 45 分钟，分四天完成",
                "after_baseline": "根据真实错误重排；不假设四科等权",
                "mock_frequency": "每 7-10 天至多一次完整模考",
                "calendar_write": "NONE",
            },
            "next_action": "先完成 Reading 或 Listening 的一次 15–20 分钟短基线，并保存一条真实答案。",
            "unknowns": [
                "目标总分",
                "目标四科分数",
                "确认报名状态",
                "当前四科真实基线",
                "本次考试地点/模式",
                "实际每周可用学习时长",
            ],
        }
        artifacts = {
            "vocabulary_collocations": [],
            "speaking_practice_records": [],
            "writing_samples_revisions": [],
            "reading_listening_error_log": [],
            "mock_test_results": [],
            "repeated_mistakes": [],
            "next_recommended_practice": plan["next_action"],
        }
        pack_id = uid("ltp")
        seed = {
            "id": pack_id,
            "schema": PACK_SCHEMA,
            "key": PACK_KEY,
            "domain_id": domain["id"],
            "project_id": project["id"],
            "profile": profile,
            "skills": skill_rows,
            "sources": sources,
            "source_coverage": _coverage(sources),
            "question_bank": {
                "records": [],
                "post_2026_grape_records": 0,
                "limitation": "No verified 葡萄 post-2026 record was accessible in this run.",
            },
            "plan": plan,
            "artifacts": artifacts,
            "stage": "SOURCE_ORIENTED_BASELINE_PENDING",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        markdown = _handbook_markdown(seed)
        handbook = self.workspace.record_handbook({
            "family_id": f"toefl-pack:{pack_id}",
            "proposal_id": "",
            "project_id": project["id"],
            "title": "TOEFL Preparation Handbook（2026 改革后 · 中文优先）",
            "markdown": markdown,
            "resources": [row["source_ref"] for row in sources],
            "metadata": {
                "pack_id": pack_id,
                "format_baseline": "TOEFL iBT after 2026-01-21",
                "source_coverage": seed["source_coverage"],
                "research_date": "2026-11-21",
                "official_source_count": seed["source_coverage"]["official_ets"],
                "community_records_inspected": 0,
            },
        })
        seed["handbook_id"] = handbook["id"]
        seed["handbook_version"] = handbook["version"]

        def mutate(current):
            if self._find_pack(current):
                return copy.deepcopy(self._find_pack(current))
            current["preparation_packs"].append(copy.deepcopy(seed))
            project_row = find_by_id(current["projects"], project["id"])
            for ref in [row["source_ref"] for row in sources]:
                if ref not in project_row.setdefault("resource_refs", []):
                    project_row["resource_refs"].append(ref)
            project_row["updated_at"] = now_iso()
            return copy.deepcopy(seed)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.toefl_pack.created",
                "project_id": row["project_id"],
                "payload": {
                    "pack_id": row["id"],
                    "handbook_id": row["handbook_id"],
                    "sources": len(row["sources"]),
                },
            },
        )
        return result

    def refresh_sources(self, payload: dict) -> dict:
        incoming = payload.get("sources") or []
        if not isinstance(incoming, list) or not incoming:
            raise LearningValidationError("sources must be a non-empty list")
        sources = []
        for row in incoming:
            if not isinstance(row, dict):
                raise LearningValidationError("each source must be an object")
            source = copy.deepcopy(row)
            source["source_ref"] = (
                source.get("snapshot_ref")
                or safe_source_url(source.get("url", ""))
            )
            sources.append(source)
        coverage = _coverage(sources)

        def mutate(state):
            pack = self._find_pack(state)
            if not pack:
                raise LearningNotFound("TOEFL preparation pack is missing")
            pack["sources"] = copy.deepcopy(sources)
            pack["source_coverage"] = coverage
            pack["updated_at"] = now_iso()
            project = find_by_id(state.get("projects", []), pack["project_id"])
            if project:
                for ref in [row["source_ref"] for row in sources]:
                    if ref not in project.setdefault("resource_refs", []):
                        project["resource_refs"].append(ref)
                project["updated_at"] = now_iso()
            return copy.deepcopy(pack)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.toefl_pack.sources_refreshed",
                "project_id": row["project_id"],
                "payload": {
                    "pack_id": row["id"],
                    "sources": len(row["sources"]),
                    "coverage": row["source_coverage"],
                },
            },
        )
        return result

    def update_profile(self, patch: dict) -> dict:
        allowed = {
            "target_overall", "target_sections", "intended_test_date",
            "test_date_status", "test_location_mode", "registration_status",
            "prior_official_scores", "academic_application_requirements",
            "constraints",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown TOEFL profile fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            pack = self._find_pack(state)
            if not pack:
                raise LearningNotFound("TOEFL preparation pack not found")
            pack["profile"].update(copy.deepcopy(patch))
            pack["profile"]["updated_at"] = now_iso()
            pack["updated_at"] = now_iso()
            return copy.deepcopy(pack)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.toefl_pack.profile_updated",
                "project_id": row["project_id"],
                "payload": {"fields": sorted(patch)},
            },
        )
        return result

    def set_skill_baseline(self, skill: str, patch: dict) -> dict:
        value = str(skill or "").lower()
        if value not in SKILLS:
            raise LearningValidationError("unknown TOEFL skill")
        state_value = str(patch.get("baseline_state") or "").upper()
        if state_value not in BASELINE_STATES:
            raise LearningValidationError("invalid TOEFL baseline state")

        def mutate(state):
            pack = self._find_pack(state)
            if not pack:
                raise LearningNotFound("TOEFL preparation pack not found")
            row = pack["skills"].setdefault(value, {})
            row["baseline_state"] = state_value
            row["next_action"] = _text(
                patch.get("next_action") or row.get("next_action", ""),
                "next_action",
                max_length=500,
            )
            row["updated_at"] = now_iso()
            if "evidence_ref" in patch:
                row.setdefault("practice_history", []).append({
                    "evidence_ref": str(patch.get("evidence_ref") or ""),
                    "recorded_at": now_iso(),
                })
            pack["updated_at"] = now_iso()
            return copy.deepcopy(pack)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.toefl_pack.skill_updated",
                "project_id": row["project_id"],
                "payload": {"skill": value, "baseline_state": state_value},
            },
        )
        return result

    def dashboard(self) -> dict:
        pack = self.get()
        if not pack:
            return {
                "schema": "uos.learning.toefl-dashboard.v1",
                "exists": False,
                "message": "TOEFL Preparation Pack is not initialized.",
            }
        return {
            "schema": "uos.learning.toefl-dashboard.v1",
            "exists": True,
            "pack": pack,
            "source_coverage": pack.get("source_coverage"),
            "question_bank_count": len(
                pack.get("question_bank", {}).get("records", [])
            ),
            "grape_post_2026_count": pack.get(
                "question_bank", {}
            ).get("post_2026_grape_records", 0),
            "next_action": pack.get("plan", {}).get("next_action", ""),
        }
