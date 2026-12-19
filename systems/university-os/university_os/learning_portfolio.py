"""Course lifecycle and portfolio projection for the Learning workspace.

The portfolio is an additive view over the existing Learning JSON Collection.
Course profiles are reusable identities, course offerings are semester-bound
instances, and long-term domains are persistent learning roots.
"""
from __future__ import annotations

import copy
import hashlib
import re

from .learning import (
    LearningConflict,
    LearningNotFound,
    LearningValidationError,
    _refs,
    _text,
    find_by_id,
)
from .store import now_iso, uid


OFFERING_STATUSES = {
    "PLANNED",
    "ACTIVE",
    "AT_RISK",
    "COMPLETION_PENDING",
    "COMPLETED",
    "ARCHIVED",
}
RESOURCE_STATES = {
    "PENDING", "PARTIAL", "READY", "FAILED",
    "DISCOVERED", "RETRIEVED", "PARSED", "INSPECTED", "MAPPED",
}

DEFAULT_PROFILES = (
    {
        "code": "ENGL1000J",
        "canonical_name": "学术英语与写作",
        "aliases": ["ENGL1000J", "Academic English Writing"],
        "subject_area": "Academic English",
        "knowledge_topics": ["学术论证", "段落结构", "资料引用", "学术词汇", "修改与润色"],
        "learning_outcomes": ["完成结构清晰的学术写作", "能用证据支持论点", "能修订自己的论证"],
        "domain_keys": ["english_toefl"],
    },
    {
        "code": "STAT1000J",
        "canonical_name": "统计学基础",
        "aliases": ["STAT1000J", "Statistics"],
        "subject_area": "Statistics",
        "knowledge_topics": ["概率分布", "描述统计", "抽样", "参数估计", "假设检验", "回归"],
        "learning_outcomes": ["解释统计量", "选择合适检验", "读懂实验结果"],
        "domain_keys": ["basic_computing", "ai_agent"],
    },
    {
        "code": "ENGR1010J",
        "canonical_name": "工程导论与 GPT 项目",
        "aliases": ["ENGR1010J", "Engineering Introduction"],
        "subject_area": "Engineering",
        "knowledge_topics": ["工程问题定义", "Python", "Attention", "Transformer", "GPT", "团队协作"],
        "learning_outcomes": ["完成课程项目闭环", "解释项目技术选择", "交付可演示成果"],
        "domain_keys": ["programming", "ai_agent"],
    },
    {
        "code": "MATH1860",
        "canonical_name": "数学基础",
        "aliases": ["MATH1860", "MATH1860J", "Mathematics"],
        "subject_area": "Mathematics",
        "knowledge_topics": ["逻辑", "集合", "序列", "极限", "连续", "证明写作"],
        "learning_outcomes": ["写出规范证明", "解释极限与连续性", "识别论证漏洞"],
        "domain_keys": ["basic_computing", "ai_agent"],
    },
)

DEFAULT_DOMAINS = (
    {
        "key": "english_toefl",
        "title": "英语与 TOEFL",
        "purpose": "持续积累学术英语、词汇和考试能力，并把课程写作训练迁移到长期表达。",
        "current_focus": "学术写作与词汇复习",
        "knowledge_topics": ["学术写作", "阅读", "听力", "口语", "TOEFL"],
    },
    {
        "key": "programming",
        "title": "程序设计",
        "purpose": "把课程项目和真实系统开发沉淀为可迁移的编程、调试与工程能力。",
        "current_focus": "Python 工程与算法基础",
        "knowledge_topics": ["Python", "C/C++", "数据结构", "算法", "Git", "调试"],
    },
    {
        "key": "basic_computing",
        "title": "基本计算机知识",
        "purpose": "建立操作系统、网络、数据库与计算机结构的基础模型。",
        "current_focus": "系统与网络基础",
        "knowledge_topics": ["操作系统", "网络", "数据库", "计算机结构"],
    },
    {
        "key": "ai_agent",
        "title": "AI 与 Agent",
        "purpose": "从数学和机器学习基础走向 LLM、Agent、评测与安全研究。",
        "current_focus": "Transformer、Attention 与 Agent 基础",
        "knowledge_topics": ["机器学习", "深度学习", "Transformer", "LLM", "Agent", "Agent Security"],
    },
)


def _normalize_code(value: str) -> str:
    text = re.sub(r"\s+", "", str(value or "")).upper()
    text = re.sub(r"[^A-Z0-9._-]", "-", text).strip("-")
    return text[:80]


def _semester_label(value: str) -> str:
    semester = str(value or "UNKNOWN").strip().upper()
    match = re.fullmatch(r"(FA|SP)(\d{2})", semester)
    if match:
        return f"20{match.group(2)} {'Fall' if match.group(1) == 'FA' else 'Spring'}"
    return semester


def _safe_resource_refs(value) -> list[str]:
    rows = _refs(value, "resource_refs")
    for row in rows:
        if re.match(r"^[A-Za-z]:[\\/]", row) or row.startswith("\\\\"):
            raise LearningValidationError("resource_refs must not contain local absolute paths")
        if not row.startswith(("cairn:", "https://", "http://")):
            raise LearningValidationError(
                "resource_refs must be Cairn references or stable public URLs"
            )
    return rows


def _unique(values) -> list[str]:
    result = []
    for value in values:
        item = str(value or "").strip()
        if item and item not in result:
            result.append(item)
    return result


class LearningPortfolio:
    """Idempotent course/domain lifecycle service over LearningWorkspace."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def bootstrap(self) -> dict:
        existing = self.storage.load()
        expected_keys = {
            *(f"portfolio:course:{row['code']}:FA26" for row in DEFAULT_PROFILES),
            *(f"portfolio:domain:{row['key']}" for row in DEFAULT_DOMAINS),
        }
        project_by_key = {
            row.get("bootstrap_key"): row
            for row in existing["projects"]
            if row.get("bootstrap_key")
        }
        project_ids_with_units = {row.get("project_id") for row in existing["units"]}
        if (
            expected_keys.issubset(project_by_key)
            and all(
                project_by_key[key]["id"] in project_ids_with_units
                for key in expected_keys
            )
            and len(existing["course_profiles"]) >= 4
            and len(existing["course_offerings"]) >= 4
            and len(existing["learning_domains"]) >= 4
        ):
            return {"profiles": 0, "offerings": 0, "domains": 0, "projects": 0, "units": 0}

        def mutate(state):
            created = {"profiles": 0, "offerings": 0, "domains": 0, "projects": 0, "units": 0}
            projects = state["projects"]
            units = state["units"]
            profiles = state["course_profiles"]
            offerings = state["course_offerings"]
            domains = state["learning_domains"]
            timestamp = now_iso()
            domain_by_key = {}

            for spec in DEFAULT_DOMAINS:
                domain = next(
                    (row for row in domains if row.get("key") == spec["key"]),
                    None,
                )
                if domain is None:
                    project = next(
                        (
                            row for row in projects
                            if row.get("bootstrap_key") == f"portfolio:domain:{spec['key']}"
                        ),
                        None,
                    )
                    if project is None:
                        project = {
                            "id": uid("lp"),
                            "schema": "uos.learning.project.g1a.v1",
                            "title": spec["title"],
                            "objective": spec["purpose"],
                            "motivation": "长期学习领域，不随单个学期结束。",
                            "resource_refs": [],
                            "status": "ACTIVE",
                            "kind": "LEARNING_DOMAIN",
                            "portfolio_visible": True,
                            "bootstrap_key": f"portfolio:domain:{spec['key']}",
                            "created_at": timestamp,
                            "updated_at": timestamp,
                        }
                        projects.append(project)
                        created["projects"] += 1
                    domain = {
                        "id": uid("ldo"),
                        "schema": "uos.learning.domain.v1",
                        "key": spec["key"],
                        "title": spec["title"],
                        "purpose": spec["purpose"],
                        "current_focus": spec["current_focus"],
                        "knowledge_topics": list(spec["knowledge_topics"]),
                        "project_id": project["id"],
                        "related_offering_ids": [],
                        "related_project_ids": [],
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    }
                    domains.append(domain)
                    created["domains"] += 1
                else:
                    project = find_by_id(projects, domain.get("project_id"))
                    if project is None:
                        raise LearningValidationError("learning domain references a missing project")
                domain_by_key[spec["key"]] = domain
                if not any(unit.get("project_id") == project["id"] for unit in units):
                    units.append(self._launch_unit(
                        project["id"],
                        "领域诊断与下一步",
                        f"确认「{spec['title']}」当前真正需要推进的主题，并记录一次可验证输出。",
                        "写下当前重点、一个具体练习和完成证据。",
                        timestamp,
                        0,
                    ))
                    created["units"] += 1

            for spec in DEFAULT_PROFILES:
                profile = self._profile_by_identity(profiles, spec["code"], spec["aliases"])
                if profile is None:
                    profile = {
                        "id": uid("lcp"),
                        "schema": "uos.learning.course-profile.v1",
                        "code": spec["code"],
                        "canonical_name": spec["canonical_name"],
                        "aliases": list(spec["aliases"]),
                        "subject_area": spec["subject_area"],
                        "knowledge_topics": list(spec["knowledge_topics"]),
                        "learning_outcomes": list(spec["learning_outcomes"]),
                        "offering_ids": [],
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    }
                    profiles.append(profile)
                    created["profiles"] += 1
                offering = next(
                    (
                        row for row in offerings
                        if row.get("profile_id") == profile["id"]
                        and row.get("semester") == "FA26"
                    ),
                    None,
                )
                if offering is None:
                    project = next(
                        (
                            row for row in projects
                            if row.get("bootstrap_key")
                            == f"portfolio:course:{spec['code']}:FA26"
                        ),
                        None,
                    )
                    if project is None:
                        project = {
                            "id": uid("lp"),
                            "schema": "uos.learning.project.g1a.v1",
                            "title": f"{spec['code']} · {spec['canonical_name']}",
                            "objective": f"完成 {spec['code']} 本学期的课程目标并保存真实学习证据。",
                            "motivation": "FA26 学期课程；学期结束后归档，课程身份可复用于未来学期。",
                            "resource_refs": [],
                            "status": "ACTIVE",
                            "kind": "COURSE_OFFERING",
                            "portfolio_visible": True,
                            "bootstrap_key": f"portfolio:course:{spec['code']}:FA26",
                            "created_at": timestamp,
                            "updated_at": timestamp,
                        }
                        projects.append(project)
                        created["projects"] += 1
                    offering = {
                        "id": uid("lco"),
                        "schema": "uos.learning.course-offering.v1",
                        "profile_id": profile["id"],
                        "project_id": project["id"],
                        "course_code": spec["code"],
                        "semester": "FA26",
                        "semester_label": _semester_label("FA26"),
                        "status": "ACTIVE",
                        "resource_state": "PENDING",
                        "resource_refs": [],
                        "material_count": 0,
                        "related_domain_ids": [
                            domain_by_key[key]["id"]
                            for key in spec["domain_keys"]
                            if key in domain_by_key
                        ],
                        "related_project_ids": [],
                        "assessment_summary": "UNKNOWN",
                        "archive_summary": "",
                        "archived_at": None,
                        "created_at": timestamp,
                        "updated_at": timestamp,
                    }
                    offerings.append(offering)
                    created["offerings"] += 1
                if offering["id"] not in profile.setdefault("offering_ids", []):
                    profile["offering_ids"].append(offering["id"])
                if not any(unit.get("project_id") == project["id"] for unit in units):
                    units.append(self._launch_unit(
                        project["id"],
                        "课程启动：资料盘点与目标确认",
                        f"确认 {spec['code']} 本周资料、评估要求和第一项可执行学习任务。",
                        "打开课程资料，确定本周重点，并写下第一项要完成的输出。",
                        timestamp,
                        0,
                    ))
                    created["units"] += 1
                for domain_key in spec["domain_keys"]:
                    domain = domain_by_key.get(domain_key)
                    if domain and offering["id"] not in domain["related_offering_ids"]:
                        domain["related_offering_ids"].append(offering["id"])

            for proposal in state.get("project_proposals", []):
                project_id = proposal.get("approved_project_id")
                if proposal.get("status") == "APPROVED" and project_id:
                    self._associate_project_in_state(
                        state,
                        project_id,
                        proposal.get("original_demand", ""),
                        proposal.get("blueprint", {}).get("title", ""),
                    )
            return created

        result, _ = self.storage.mutate(
            mutate,
            lambda created, _state: {
                "event_type": "learning.portfolio.bootstrapped",
                "payload": created,
            },
        )
        return result

    @staticmethod
    def _launch_unit(project_id, title, objective, practice, timestamp, position):
        return {
            "id": uid("lu"),
            "schema": "uos.learning.unit.g1a.v1",
            "project_id": project_id,
            "title": title,
            "objective": objective,
            "materials": [],
            "practice": practice,
            "success_criteria": ["保存一次用户原始回答或笔记"],
            "prerequisite_unit_refs": [],
            "position": position,
            "status": "PLANNED",
            "workflow_state": "NOT_STARTED",
            "source_state": "DISCOVERED",
            "mastery": "UNKNOWN",
            "created_at": timestamp,
            "updated_at": timestamp,
        }

    @staticmethod
    def _profile_by_identity(profiles, code, aliases=()):
        wanted = {_normalize_code(code)}
        wanted.update(_normalize_code(alias) for alias in aliases or [])
        for profile in profiles:
            values = {_normalize_code(profile.get("code"))}
            values.update(_normalize_code(alias) for alias in profile.get("aliases") or [])
            if wanted & values:
                return profile
        return None

    def _project_summary(self, state, project, profile=None, offering=None):
        detail = self.workspace.get_project(project["id"])
        return {
            "id": detail["id"],
            "title": detail["title"],
            "objective": detail["objective"],
            "status": detail["status"],
            "kind": detail.get("kind", "GENERAL"),
            "course_code": (profile or {}).get("code", ""),
            "course_name": (profile or {}).get("canonical_name", ""),
            "semester": (offering or {}).get("semester", ""),
            "offering_status": (offering or {}).get("status", ""),
            "resource_state": (offering or {}).get("resource_state", ""),
            "material_count": (offering or {}).get("material_count", 0),
            "current_unit": detail.get("current_unit"),
            "next_action": detail.get("next_action"),
            "state_summary": detail.get("state_summary"),
            "progress": detail.get("progress"),
            "evidence_count": detail.get("progress", {}).get("evidence_count", 0),
            "activity_count": len(detail.get("activities") or []),
            "unit_count": detail.get("progress", {}).get("total_units", 0),
            "updated_at": detail.get("updated_at"),
        }

    def planning_context(self, payload: dict) -> dict:
        """Deterministic, read-only context for one learning-planning request.

        Only approved/course-learning records already in the Learning store are
        returned.  No course, unit, resource or evidence is created here.
        """
        payload = payload if isinstance(payload, dict) else {}
        goal = _text(
            payload.get("query")
            or payload.get("objective")
            or payload.get("goal")
            or "",
            "query",
            max_length=2000,
        )
        wanted_project = str(payload.get("project_id") or "").strip()
        wanted_course = _normalize_code(payload.get("course_ref") or "")
        lowered = goal.lower()
        state = self.storage.load()
        profiles = {row["id"]: row for row in state.get("course_profiles", [])}

        courses = []
        for offering in state.get("course_offerings", []):
            profile = profiles.get(offering.get("profile_id"))
            project = find_by_id(state.get("projects", []), offering.get("project_id"))
            if not profile or not project:
                continue
            code = str(offering.get("course_code") or profile.get("code") or "")
            name = str(profile.get("canonical_name") or "")
            topics = [str(item) for item in profile.get("knowledge_topics") or []]
            haystack = " ".join([code, name, *topics]).lower()
            score = 0
            if wanted_project and project["id"] == wanted_project:
                score += 1000
            if wanted_course and _normalize_code(code) == wanted_course:
                score += 1000
            if lowered and (code.lower() in lowered or name.lower() in lowered):
                score += 100
            score += sum(4 for topic in topics if topic and topic.lower() in lowered)
            score += sum(1 for token in set(re.findall(r"[a-z0-9_]{2,}", lowered)) if token in haystack)
            if score <= 0:
                continue
            project_units = sorted(
                (
                    row for row in state.get("units", [])
                    if row.get("project_id") == project["id"]
                ),
                key=lambda row: (row.get("position", 0), row.get("created_at", "")),
            )
            courses.append({
                "score": score,
                "offering_id": offering["id"],
                "course_ref": code,
                "course_code": code,
                "course_name": name,
                "subject_area": profile.get("subject_area", ""),
                "knowledge_topics": topics,
                "status": offering.get("status", ""),
                "semester": offering.get("semester", ""),
                "project_id": project["id"],
                "project_title": project.get("title", ""),
                "project_objective": project.get("objective", ""),
                "resource_refs": _unique(
                    list(project.get("resource_refs") or [])
                    + list(offering.get("resource_refs") or [])
                )[:30],
                "unit_count": len(project_units),
                "handbook_count": sum(
                    1 for row in state.get("handbooks", [])
                    if row.get("project_id") == project["id"]
                ),
            })
        courses.sort(key=lambda row: (-row["score"], row["course_code"]))
        courses = courses[:3]
        selected = courses[0] if courses else None
        units = []
        selected_unit_ids = []
        prerequisite_ids = []
        if selected:
            project_units = sorted(
                (
                    row for row in state.get("units", [])
                    if row.get("project_id") == selected["project_id"]
                ),
                key=lambda row: (row.get("position", 0), row.get("created_at", "")),
            )
            by_id = {row["id"]: row for row in project_units}
            scored_units = []
            for row in project_units:
                haystack = " ".join([
                    str(row.get("title") or ""),
                    str(row.get("objective") or ""),
                    str(row.get("practice") or ""),
                    " ".join(str(item) for item in row.get("materials") or []),
                ]).lower()
                score = sum(
                    1 for token in set(re.findall(r"[a-z0-9_]{2,}", lowered))
                    if token in haystack
                )
                if str(row.get("title") or "").lower() in lowered and lowered:
                    score += 5
                scored_units.append((score, row))
            picked = [row for score, row in sorted(
                scored_units, key=lambda item: (-item[0], item[1].get("position", 0))
            ) if score > 0][:3]
            if not picked:
                picked = [
                    row for row in project_units
                    if row.get("status") not in {"VERIFIED", "COMPLETED"}
                ][:3]
            for row in picked:
                if row["id"] not in selected_unit_ids:
                    selected_unit_ids.append(row["id"])
                pending = list(row.get("prerequisite_unit_refs") or [])
                while pending:
                    ref = pending.pop(0)
                    if ref and ref in by_id and ref not in prerequisite_ids:
                        prerequisite_ids.append(ref)
                        pending.extend(by_id[ref].get("prerequisite_unit_refs") or [])
            ordered_ids = prerequisite_ids + [
                item for item in selected_unit_ids if item not in prerequisite_ids
            ]
            for unit_id in ordered_ids[:10]:
                row = by_id.get(unit_id)
                if not row:
                    continue
                units.append({
                    "unit_id": row["id"],
                    "title": row.get("title", ""),
                    "objective": row.get("objective", ""),
                    "status": row.get("status", ""),
                    "workflow_state": row.get("workflow_state", ""),
                    "mastery": row.get("mastery", "UNKNOWN"),
                    "materials": list(row.get("materials") or []),
                    "practice": row.get("practice", ""),
                    "success_criteria": list(row.get("success_criteria") or []),
                    "prerequisite_unit_refs": list(
                        row.get("prerequisite_unit_refs") or []
                    ),
                    "is_selected": row["id"] in selected_unit_ids,
                })
        resource_refs = []
        handbooks = []
        if selected:
            resource_refs.extend(selected.get("resource_refs") or [])
            for unit in units:
                resource_refs.extend(unit.get("materials") or [])
            for handbook in state.get("handbooks", []):
                if handbook.get("project_id") != selected["project_id"]:
                    continue
                handbooks.append({
                    "id": handbook.get("id", ""),
                    "title": handbook.get("title", ""),
                    "version": handbook.get("version", 1),
                    "resource_count": len(handbook.get("resources") or []),
                })
                resource_refs.extend(
                    str(item) for item in (handbook.get("resources") or [])[:10]
                    if isinstance(item, str)
                )
        return {
            "schema": "uos.learning.planning-context.v1",
            "generated_at": now_iso(),
            "query": goal,
            "matched_courses": courses,
            "selected_project_id": selected["project_id"] if selected else "",
            "selected_course_ref": selected["course_ref"] if selected else "",
            "selected_course": selected,
            "units": units,
            "prerequisite_unit_refs": prerequisite_ids,
            "resource_refs": _unique(resource_refs)[:40],
            "handbooks": handbooks[:10],
            "deadline": str(payload.get("deadline") or ""),
        }

    def portfolio(self) -> dict:
        state = self.storage.load()
        profiles = {row["id"]: row for row in state["course_profiles"]}
        domains_by_id = {row["id"]: row for row in state["learning_domains"]}
        courses = []
        for offering in state["course_offerings"]:
            profile = profiles.get(offering["profile_id"])
            project = find_by_id(state["projects"], offering["project_id"])
            if not profile or not project:
                continue
            courses.append({
                **copy.deepcopy(offering),
                "course_name": profile["canonical_name"],
                "subject_area": profile.get("subject_area", ""),
                "knowledge_topics": copy.deepcopy(profile.get("knowledge_topics", [])),
                "project": self._project_summary(state, project, profile, offering),
                "domains": [
                    {
                        "id": row["id"],
                        "title": row["title"],
                    }
                    for row in (
                        domains_by_id.get(domain_id)
                        for domain_id in offering.get("related_domain_ids", [])
                    )
                    if row
                ],
            })
        domains = []
        for domain in state["learning_domains"]:
            project = find_by_id(state["projects"], domain["project_id"])
            if not project:
                continue
            domain_courses = [
                {
                    "id": row["id"],
                    "course_code": row["course_code"],
                    "semester": row["semester"],
                    "status": row["status"],
                }
                for row in state["course_offerings"]
                if domain["id"] in (row.get("related_domain_ids") or [])
            ]
            domains.append({
                **copy.deepcopy(domain),
                "courses": domain_courses,
                "project": self._project_summary(state, project),
                "preparation_pack": next(
                    (
                        {
                            "id": pack["id"],
                            "key": pack.get("key"),
                            "stage": pack.get("stage"),
                            "source_coverage": pack.get("source_coverage"),
                            "next_action": (pack.get("plan") or {}).get("next_action"),
                            "handbook_id": pack.get("handbook_id", ""),
                        }
                        for pack in state.get("preparation_packs", [])
                        if pack.get("project_id") == project["id"]
                    ),
                    None,
                ),
            })
        enriched_evidence = []
        for item in sorted(
            state["evidence"], key=lambda row: row.get("created_at", ""), reverse=True
        )[:12]:
            project = find_by_id(state["projects"], item["project_id"])
            unit = find_by_id(state["units"], item["unit_id"])
            enriched_evidence.append({
                "id": item["id"],
                "project_id": item["project_id"],
                "project_title": project.get("title", "") if project else "",
                "unit_id": item["unit_id"],
                "unit_title": unit.get("title", "") if unit else "",
                "self_assessment": item["self_assessment"],
                "mastery_effect": item["mastery_effect"],
                "basis": (
                    "ASSESSMENT_DERIVED"
                    if any(
                        row.get("evidence_id") == item["id"]
                        and row.get("source") == "EXAMINER_ANSWER"
                        for row in state.get("activities", [])
                    )
                    else "USER_REPORTED"
                ),
                "created_at": item["created_at"],
            })
        recent_activities = []
        for item in sorted(
            state.get("activities", []),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )[:12]:
            project = find_by_id(state["projects"], item.get("project_id", ""))
            unit = find_by_id(state["units"], item.get("unit_id", ""))
            recent_activities.append({
                "id": item["id"],
                "summary": item.get("summary", ""),
                "original_text": item.get("original_text", ""),
                "project_id": item.get("project_id", ""),
                "project_title": project.get("title", "") if project else "待归类学习记录",
                "unit_id": item.get("unit_id", ""),
                "unit_title": unit.get("title", "") if unit else "",
                "activity_type": item.get("activity_type"),
                "activity_status": item.get("activity_status", "COMPLETED"),
                "classification_state": item.get("classification_state", "CLASSIFIED"),
                "workflow_state": item.get("workflow_state"),
                "duration_minutes": item.get("duration_minutes"),
                "understood_topics": item.get("understood_topics") or [],
                "unresolved_topics": item.get("unresolved_topics") or [],
                "feedback_status": item.get("feedback_status", ""),
                "basis": (
                    "ASSESSMENT_DERIVED"
                    if item.get("source") == "EXAMINER_ANSWER"
                    else (
                        "SYSTEM_OBSERVED"
                        if item.get("source") == "SESSION_END"
                        else "USER_REPORTED"
                    )
                ),
                "created_at": item.get("created_at"),
            })
        inbox_activities = []
        for item in sorted(
            (
                row for row in state.get("activities", [])
                if row.get("classification_state") == "INBOX"
                or not row.get("project_id")
                or not row.get("unit_id")
            ),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )[:20]:
            inbox_activities.append({
                "id": item["id"],
                "summary": item.get("summary", ""),
                "original_text": item.get("original_text", ""),
                "duration_minutes": item.get("duration_minutes"),
                "classification_state": "INBOX",
                "created_at": item.get("created_at"),
            })
        classification_targets = []
        for project in state["projects"]:
            if not project.get("portfolio_visible", True):
                continue
            units = sorted(
                (
                    row for row in state["units"]
                    if row.get("project_id") == project["id"]
                ),
                key=lambda row: (row.get("position", 0), row.get("created_at", "")),
            )
            classification_targets.append({
                "project_id": project["id"],
                "project_title": project["title"],
                "domain_id": next(
                    (
                        domain["id"] for domain in state["learning_domains"]
                        if domain.get("project_id") == project["id"]
                    ),
                    "",
                ),
                "course_code": next(
                    (
                        offering["course_code"]
                        for offering in state["course_offerings"]
                        if offering.get("project_id") == project["id"]
                    ),
                    "",
                ),
                "units": [
                    {"id": row["id"], "title": row["title"]}
                    for row in units
                ],
            })
        handbooks = []
        for handbook in sorted(
            state.get("handbooks", []), key=lambda row: row.get("created_at", ""), reverse=True
        )[:20]:
            project = find_by_id(state["projects"], handbook.get("project_id"))
            metadata = handbook.get("metadata") or {}
            related_domains = [
                row["title"]
                for row in state.get("learning_domains", [])
                if row["id"] in (metadata.get("related_domain_ids") or [])
            ]
            handbooks.append({
                "id": handbook["id"],
                "title": handbook["title"],
                "version": handbook["version"],
                "project_id": handbook.get("project_id", ""),
                "project_title": project.get("title", "") if project else "",
                "created_at": handbook.get("created_at", ""),
                "resource_count": len(handbook.get("resources") or []),
                "source_ref": metadata.get("source_ref", ""),
                "domain_titles": related_domains,
            })
        next_actions = []
        for row in sorted(
            courses + domains,
            key=lambda item: item.get("project", {}).get("updated_at", ""),
            reverse=True,
        ):
            project = row["project"]
            action = project.get("next_action") or {}
            if action.get("label"):
                next_actions.append({
                    **action,
                    "project_id": project["id"],
                    "project_title": project["title"],
                    "course_code": row.get("course_code", ""),
                    "semester": row.get("semester", ""),
                })
        return {
            "schema": "uos.learning.portfolio.v1",
            "generated_at": now_iso(),
            "counts": {
                "course_profiles": len(state["course_profiles"]),
                "course_offerings": len(courses),
                "active_course_offerings": sum(
                    row["status"] in {"ACTIVE", "AT_RISK", "COMPLETION_PENDING"}
                    for row in courses
                ),
                "learning_domains": len(domains),
                "evidence": len(state["evidence"]),
                "activities": len(state.get("activities", [])),
                "inbox": sum(
                    row.get("classification_state") == "INBOX"
                    or not row.get("project_id")
                    or not row.get("unit_id")
                    for row in state.get("activities", [])
                ),
                "handbooks": len(state["handbooks"]),
                "preparation_packs": len(state.get("preparation_packs", [])),
                "pending_external_materials": sum(
                    row.get("classification_state") == "PENDING"
                    for row in state.get("external_materials", [])
                ),
                "accepted_external_materials": sum(
                    row.get("classification_state") == "ACCEPTED"
                    for row in state.get("external_materials", [])
                ),
            },
            "courses": courses,
            "domains": domains,
            "handbooks": handbooks,
            "recent_evidence": enriched_evidence,
            "recent_activities": recent_activities,
            "inbox_activities": inbox_activities,
            "classification_targets": classification_targets,
            "next_actions": next_actions[:8],
            "pending_materials": [
                copy.deepcopy(row)
                for row in sorted(
                    state.get("external_materials", []),
                    key=lambda item: item.get("received_at", ""),
                    reverse=True,
                )
                if row.get("classification_state") == "PENDING"
            ][:30],
            "accepted_external_materials": [
                copy.deepcopy(row)
                for row in sorted(
                    state.get("external_materials", []),
                    key=lambda item: item.get("updated_at") or item.get("received_at", ""),
                    reverse=True,
                )
                if row.get("classification_state") == "ACCEPTED"
            ][:50],
        }

    def add_course(self, payload: dict) -> dict:
        raw_identity = _text(
            payload.get("course_code") or payload.get("name"),
            "course_code or name",
            required=True,
            max_length=240,
        )
        code = _normalize_code(payload.get("course_code") or raw_identity)
        if not code:
            code = "COURSE-" + hashlib.sha1(raw_identity.encode("utf-8")).hexdigest()[:8].upper()
        canonical_name = _text(
            payload.get("name") or raw_identity,
            "name",
            required=True,
            max_length=240,
        )
        semester = _text(payload.get("semester") or "UNKNOWN", "semester", max_length=40).upper()
        resources = _safe_resource_refs(payload.get("resource_refs") or [])
        topics = _refs(payload.get("topics") or [], "topics")
        domain_ids = _refs(payload.get("domain_ids") or [], "domain_ids")
        aliases = _refs(payload.get("aliases") or [raw_identity], "aliases")
        resource_state = str(payload.get("resource_state") or "PENDING").upper()
        if resource_state not in RESOURCE_STATES:
            raise LearningValidationError("invalid resource_state")

        def mutate(state):
            timestamp = now_iso()
            profile = self._profile_by_identity(state["course_profiles"], code, aliases)
            if profile is None:
                profile = {
                    "id": uid("lcp"),
                    "schema": "uos.learning.course-profile.v1",
                    "code": code,
                    "canonical_name": canonical_name,
                    "aliases": aliases,
                    "subject_area": _text(
                        payload.get("subject_area") or "General",
                        "subject_area",
                        max_length=120,
                    ),
                    "knowledge_topics": topics,
                    "learning_outcomes": [],
                    "offering_ids": [],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                state["course_profiles"].append(profile)
            else:
                for alias in aliases:
                    if alias not in profile.setdefault("aliases", []):
                        profile["aliases"].append(alias)
                for topic in topics:
                    if topic not in profile.setdefault("knowledge_topics", []):
                        profile["knowledge_topics"].append(topic)
            offering = next(
                (
                    row for row in state["course_offerings"]
                    if row["profile_id"] == profile["id"] and row["semester"] == semester
                ),
                None,
            )
            if offering is not None:
                offering["resource_refs"] = resources
                offering["resource_state"] = resource_state
                offering["material_count"] = int(payload.get("material_count") or len(resources))
                offering["updated_at"] = timestamp
                return {"created": False, "profile": profile, "offering": offering}

            domain_rows = state["learning_domains"]
            selected_domains = []
            for domain_id in domain_ids:
                domain = find_by_id(domain_rows, domain_id)
                if not domain:
                    raise LearningValidationError("course references an unknown learning domain")
                selected_domains.append(domain)
            if not selected_domains:
                searchable = f"{code} {canonical_name} {payload.get('subject_area', '')}".lower()
                inferred_keys = set()
                if code.startswith("ENGL") or "english" in searchable:
                    inferred_keys.add("english_toefl")
                if code.startswith(("CS", "ENGR", "ECE", "ME", "MSE")):
                    inferred_keys.add("programming")
                if code.startswith(("MATH", "STAT", "PHYS")):
                    inferred_keys.update({"basic_computing", "ai_agent"})
                if code.startswith(("AI", "ML")) or "agent" in searchable:
                    inferred_keys.add("ai_agent")
                for domain in domain_rows:
                    words = [domain["title"].lower(), domain.get("key", "").replace("_", " ")]
                    if domain.get("key") in inferred_keys or any(
                        token and token in searchable
                        for token in words
                        if len(token) >= 4
                    ):
                        selected_domains.append(domain)
            project = {
                "id": uid("lp"),
                "schema": "uos.learning.project.g1a.v1",
                "title": f"{code} · {canonical_name}",
                "objective": _text(
                    payload.get("objective")
                    or f"完成 {code} 的课程目标，并把真实学习证据沉淀到长期领域。",
                    "objective",
                ),
                "motivation": "快速添加的学期课程；课程身份可复用于未来学期。",
                "resource_refs": resources,
                "status": _text(payload.get("project_status") or "ACTIVE", "project_status"),
                "kind": "COURSE_OFFERING",
                "portfolio_visible": True,
                "bootstrap_key": f"portfolio:course:{profile['id']}:{semester}",
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            if project["status"] not in {"ACTIVE", "PAUSED"}:
                raise LearningValidationError("project_status must be ACTIVE or PAUSED")
            state["projects"].append(project)
            offering = {
                "id": uid("lco"),
                "schema": "uos.learning.course-offering.v1",
                "profile_id": profile["id"],
                "project_id": project["id"],
                "course_code": code,
                "semester": semester,
                "semester_label": _semester_label(semester),
                "status": "ACTIVE" if project["status"] == "ACTIVE" else "PLANNED",
                "resource_state": resource_state,
                "resource_refs": resources,
                "material_count": int(payload.get("material_count") or len(resources)),
                "related_domain_ids": [row["id"] for row in selected_domains],
                "related_project_ids": [],
                "assessment_summary": "UNKNOWN",
                "archive_summary": "",
                "archived_at": None,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["course_offerings"].append(offering)
            profile.setdefault("offering_ids", []).append(offering["id"])
            for domain in selected_domains:
                if offering["id"] not in domain.setdefault("related_offering_ids", []):
                    domain["related_offering_ids"].append(offering["id"])

            plan_topics = topics or ["课程资料盘点与第一项学习任务"]
            previous = []
            for index, topic in enumerate(plan_topics[:8]):
                unit = self._launch_unit(
                    project["id"],
                    topic,
                    f"完成「{topic}」的学习并保存可验证输出。",
                    f"围绕「{topic}」完成一个课程材料练习或项目任务。",
                    timestamp,
                    index,
                )
                unit["prerequisite_unit_refs"] = previous[-1:] if previous else []
                state["units"].append(unit)
                previous.append(unit["id"])
            return {"created": True, "profile": profile, "offering": offering, "project": project}

        result, _ = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.course-offering.created"
                if value["created"] else "learning.course-offering.reused",
                "project_id": value["offering"]["project_id"],
                "payload": {
                    "course_code": value["profile"]["code"],
                    "semester": value["offering"]["semester"],
                },
            },
        )
        portfolio = self.portfolio()
        enriched = next(
            (
                row for row in portfolio["courses"]
                if row["id"] == result["offering"]["id"]
            ),
            None,
        )
        return {"created": result["created"], "offering": enriched}

    def batch_add_courses(self, courses: list[dict]) -> dict:
        if not isinstance(courses, list) or not courses:
            raise LearningValidationError("courses must be a non-empty list")
        results = []
        failures = []
        for index, course in enumerate(courses):
            try:
                results.append({
                    "index": index,
                    **self.add_course(course if isinstance(course, dict) else {}),
                })
            except Exception as exc:  # noqa: BLE001 - one course must not abort the batch
                failures.append({
                    "index": index,
                    "course_code": str(
                        course.get("course_code") or ""
                        if isinstance(course, dict) else ""
                    ),
                    "error": str(exc),
                })
        return {"items": results, "failures": failures}

    def sync_course_resources(self, rows: list[dict]) -> dict:
        if not isinstance(rows, list):
            raise LearningValidationError("resources must be a list")

        def mutate(state):
            updated = []
            for row in rows:
                code = _normalize_code(row.get("course_code"))
                semester = str(row.get("semester") or "").upper()
                offering = next(
                    (
                        item for item in state["course_offerings"]
                        if _normalize_code(item.get("course_code")) == code
                        and item.get("semester") == semester
                    ),
                    None,
                )
                if not offering:
                    continue
                resources = _safe_resource_refs(row.get("resource_refs") or [])
                offering["resource_refs"] = resources
                offering["material_count"] = int(row.get("material_count") or len(resources))
                offering["resource_state"] = "DISCOVERED" if resources else "PARTIAL"
                offering["updated_at"] = now_iso()
                project = find_by_id(state["projects"], offering["project_id"])
                if project:
                    project["resource_refs"] = resources
                    project["updated_at"] = offering["updated_at"]
                updated.append(offering["id"])
            return {"updated": updated}

        result, _ = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.course-resources.synced",
                "payload": value,
            },
        )
        return result

    def update_offering(self, offering_id: str, patch: dict) -> dict:
        allowed = {"status", "resource_state", "assessment_summary", "archive_summary"}
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown course offering fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            offering = find_by_id(state["course_offerings"], offering_id)
            if not offering:
                raise LearningNotFound("Course offering not found")
            project = find_by_id(state["projects"], offering["project_id"])
            if not project:
                raise LearningValidationError("course offering references a missing project")
            if "status" in patch:
                status = str(patch["status"] or "").upper()
                if status not in OFFERING_STATUSES:
                    raise LearningValidationError("invalid course offering status")
                offering["status"] = status
                if status == "ARCHIVED":
                    offering["archived_at"] = offering.get("archived_at") or now_iso()
                    project["status"] = "PAUSED"
                elif status in {"ACTIVE", "AT_RISK", "COMPLETION_PENDING"}:
                    project["status"] = "ACTIVE"
            if "resource_state" in patch:
                state_value = str(patch["resource_state"] or "").upper()
                if state_value not in RESOURCE_STATES:
                    raise LearningValidationError("invalid resource_state")
                offering["resource_state"] = state_value
            if "assessment_summary" in patch:
                offering["assessment_summary"] = _text(
                    patch["assessment_summary"], "assessment_summary"
                )
            if "archive_summary" in patch:
                offering["archive_summary"] = _text(
                    patch["archive_summary"], "archive_summary"
                )
            offering["updated_at"] = now_iso()
            project["updated_at"] = offering["updated_at"]
            return copy.deepcopy(offering)

        result, _ = self.storage.mutate(
            mutate,
            lambda offering, _state: {
                "event_type": "learning.course-offering.updated",
                "project_id": offering["project_id"],
                "payload": {"status": offering["status"], "fields": sorted(patch)},
            },
        )
        return result

    def completion_review(self, offering_id: str) -> dict:
        state = self.storage.load()
        offering = find_by_id(state["course_offerings"], offering_id)
        if not offering:
            raise LearningNotFound("Course offering not found")
        project = find_by_id(state["projects"], offering["project_id"])
        if not project:
            raise LearningValidationError("course offering references a missing project")
        detail = self.workspace.get_project(project["id"])
        evidence_units = {
            row["unit_id"] for row in detail.get("evidence", [])
        }
        uncertain = [
            unit["title"] for unit in detail.get("units", [])
            if unit["id"] not in evidence_units
        ]
        profile = find_by_id(state["course_profiles"], offering["profile_id"])
        transfer_topics = list((profile or {}).get("knowledge_topics", []))
        return {
            "offering_id": offering_id,
            "course_code": offering["course_code"],
            "semester": offering["semester"],
            "project_id": project["id"],
            "evidence_count": len(detail.get("evidence", [])),
            "studied_units": len(evidence_units),
            "total_units": len(detail.get("units", [])),
            "uncertain_units": uncertain,
            "transfer_topics": transfer_topics,
            "assessment_summary": offering.get("assessment_summary") or "UNKNOWN",
            "warning": (
                "学期结束不等于课程完成；确认前请检查材料、作业与评估证据。"
            ),
        }

    def enrich_content(self, payload: dict) -> dict:
        """Replace generic bootstrap units with source-grounded unit plans."""
        courses = payload.get("courses") or {}
        domains = payload.get("domains") or {}
        if not isinstance(courses, dict) or not isinstance(domains, dict):
            raise LearningValidationError("courses and domains must be objects")

        def add_unit(state, project_id, topic, objective_seed, materials, source_state,
                     bootstrap_key, prerequisite_refs):
            timestamp = now_iso()
            unit = self._launch_unit(
                project_id,
                topic,
                objective_seed,
                f"围绕「{topic}」完成一个小练习，并保存原始输出或解释。",
                timestamp,
                len([row for row in state["units"] if row.get("project_id") == project_id]),
            )
            unit["materials"] = materials
            unit["source_state"] = source_state
            unit["bootstrap_key"] = bootstrap_key
            unit["prerequisite_unit_refs"] = prerequisite_refs
            state["units"].append(unit)
            return unit

        def mutate(state):
            updated = []
            profiles = {row["id"]: row for row in state["course_profiles"]}
            for offering in state["course_offerings"]:
                plan = courses.get(offering["course_code"])
                if not isinstance(plan, dict):
                    continue
                topics = _refs(plan.get("topics") or [], "topics")
                materials = _safe_resource_refs(plan.get("resource_refs") or [])
                source_state = str(plan.get("source_state") or "DISCOVERED").upper()
                if source_state not in RESOURCE_STATES:
                    source_state = "DISCOVERED"
                profile = profiles.get(offering["profile_id"]) or {}
                unit_plans = plan.get("unit_plans")
                if not isinstance(unit_plans, list) or not unit_plans:
                    unit_plans = [
                        {
                            "title": topic,
                            "source_state": source_state,
                            "resource_refs": materials,
                        }
                        for topic in (topics or list(profile.get("knowledge_topics") or []))
                    ]
                normalized_plans = []
                for item in unit_plans[:4]:
                    if not isinstance(item, dict):
                        continue
                    topic = _text(item.get("title"), "unit title", required=True, max_length=240)
                    item_state = str(item.get("source_state") or source_state).upper()
                    if item_state not in RESOURCE_STATES:
                        item_state = "DISCOVERED"
                    normalized_plans.append({
                        "title": topic,
                        "source_state": item_state,
                        "resource_refs": _safe_resource_refs(
                            item.get("resource_refs") or materials
                        ),
                        "objective": _text(
                            item.get("objective") or "", "unit objective", max_length=12000
                        ),
                    })
                topics = [item["title"] for item in normalized_plans]
                if not topics:
                    continue
                best_state = (
                    "MAPPED"
                    if any(item["source_state"] == "INSPECTED" for item in normalized_plans)
                    else "DISCOVERED"
                )
                project = find_by_id(state["projects"], offering["project_id"])
                if not project:
                    continue
                project_units = sorted(
                    (
                        row for row in state["units"]
                        if row.get("project_id") == project["id"]
                    ),
                    key=lambda row: (row.get("position", 0), row.get("created_at", "")),
                )
                evidence_units = {
                    row["unit_id"] for row in state["evidence"]
                    if row.get("project_id") == project["id"]
                }
                placeholder = next(
                    (
                        row for row in project_units
                        if row["id"] not in evidence_units
                        and (
                            row.get("title", "").startswith("课程启动：")
                            or row.get("bootstrap_key", "").startswith(
                                f"g1e:course:{offering['id']}:"
                            )
                        )
                    ),
                    None,
                )
                if placeholder is None and domain_units:
                    evidence_unit_ids = {
                        row["unit_id"] for row in state["evidence"]
                        if row.get("project_id") == project["id"]
                    }
                    placeholder = next(
                        (
                            row for row in domain_units
                            if not row.get("bootstrap_key")
                            and row["id"] not in evidence_unit_ids
                        ),
                        None,
                    )
                if placeholder:
                    first_plan = normalized_plans[0]
                    topic = first_plan["title"]
                    placeholder.update({
                        "title": topic,
                        "objective": first_plan["objective"] or f"读懂并用自己的话解释「{topic}」在 {offering['course_code']} 中的核心作用。",
                        "materials": first_plan["resource_refs"],
                        "practice": f"从课程资料中找一个与「{topic}」相关的例子，写出推导或解释。",
                        "success_criteria": ["保存一次用户原始解释或练习输出", "明确写出一个仍不确定的点"],
                        "source_state": first_plan["source_state"],
                        "bootstrap_key": f"g1e:course:{offering['id']}:{offering['course_code']}:{topic}",
                        "updated_at": now_iso(),
                    })
                    updated.append(placeholder["id"])
                    previous_id = placeholder["id"]
                else:
                    previous_id = project_units[-1]["id"] if project_units else None
                for index, plan_item in enumerate(normalized_plans[1:]):
                    topic = plan_item["title"]
                    bootstrap_key = f"g1e:course:{offering['id']}:{index + 1}"
                    existing_unit = next(
                        (
                            row for row in state["units"]
                            if row.get("bootstrap_key") == bootstrap_key
                        ),
                        None,
                    )
                    if existing_unit and existing_unit["id"] not in evidence_units:
                        existing_unit.update({
                            "title": topic,
                            "objective": plan_item["objective"] or existing_unit["objective"],
                            "materials": plan_item["resource_refs"],
                            "source_state": plan_item["source_state"],
                            "updated_at": now_iso(),
                        })
                        updated.append(existing_unit["id"])
                        previous_id = existing_unit["id"]
                        continue
                    if existing_unit:
                        continue
                    prerequisite = [] if previous_id is None else [previous_id]
                    unit = add_unit(
                        state,
                        project["id"],
                        topic,
                        plan_item["objective"] or f"结合 {offering['course_code']} 的材料解释「{topic}」并完成一次可验证练习。",
                        plan_item["resource_refs"],
                        plan_item["source_state"],
                        bootstrap_key,
                        prerequisite,
                    )
                    updated.append(unit["id"])
                    previous_id = unit["id"]
                offering["resource_state"] = best_state
                offering["resource_refs"] = _safe_resource_refs(
                    plan.get("resource_refs") or materials
                )
                offering["material_count"] = int(
                    plan.get("material_count")
                    if plan.get("material_count") is not None
                    else len(offering["resource_refs"])
                )
                offering["updated_at"] = now_iso()

            for domain in state["learning_domains"]:
                plan = domains.get(domain.get("key"))
                if not isinstance(plan, dict):
                    continue
                topics = _refs(
                    plan.get("topics") or domain.get("knowledge_topics") or [],
                    "topics",
                )[:4]
                if not topics:
                    continue
                project = find_by_id(state["projects"], domain["project_id"])
                if not project:
                    continue
                domain_units = sorted(
                    (
                        row for row in state["units"]
                        if row.get("project_id") == project["id"]
                    ),
                    key=lambda row: (row.get("position", 0), row.get("created_at", "")),
                )
                placeholder = next(
                    (
                        row for row in domain_units
                        if row.get("title", "").startswith("领域诊断")
                        or row.get("bootstrap_key", "").startswith(
                            f"g1e:domain:{domain['id']}:"
                        )
                    ),
                    None,
                )
                materials = _safe_resource_refs(plan.get("resource_refs") or [])
                if placeholder:
                    topic = topics[0]
                    placeholder.update({
                        "title": topic,
                        "objective": f"诊断「{topic}」当前水平，并保存一个真实输出作为后续路径依据。",
                        "materials": materials,
                        "practice": f"为「{topic}」完成一个 20–40 分钟的小练习并记录卡点。",
                        "success_criteria": ["保存一次真实回答、代码或笔记", "明确下一步复习点"],
                        "source_state": str(plan.get("source_state") or "DISCOVERED").upper(),
                        "bootstrap_key": f"g1e:domain:{domain['id']}:0",
                        "updated_at": now_iso(),
                    })
                    updated.append(placeholder["id"])
                    previous_id = placeholder["id"]
                else:
                    previous_id = domain_units[-1]["id"] if domain_units else None
                for index, topic in enumerate(topics[1:]):
                    bootstrap_key = f"g1e:domain:{domain['id']}:{index + 1}"
                    existing_unit = next(
                        (
                            row for row in state["units"]
                            if row.get("bootstrap_key") == bootstrap_key
                        ),
                        None,
                    )
                    if existing_unit:
                        existing_unit.update({
                            "title": topic,
                            "objective": f"建立「{topic}」的基础模型，并完成一个可验证的小练习。",
                            "materials": materials,
                            "source_state": str(plan.get("source_state") or "DISCOVERED").upper(),
                            "updated_at": now_iso(),
                        })
                        updated.append(existing_unit["id"])
                        previous_id = existing_unit["id"]
                        continue
                    unit = add_unit(
                        state,
                        project["id"],
                        topic,
                        f"建立「{topic}」的基础模型，并完成一个可验证的小练习。",
                        materials,
                        str(plan.get("source_state") or "DISCOVERED").upper(),
                        bootstrap_key,
                        [] if previous_id is None else [previous_id],
                    )
                    updated.append(unit["id"])
                    previous_id = unit["id"]
            return {"updated_unit_ids": _unique(updated)}

        result, _ = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.content.enriched",
                "payload": value,
            },
        )
        return result

    def import_handbook(self, payload: dict) -> dict:
        title = _text(payload.get("title"), "title", required=True, max_length=240)
        markdown = _text(
            payload.get("markdown"), "markdown", required=True, max_length=500000
        )
        source_hash = _text(
            payload.get("source_sha256"), "source_sha256",
            required=True, max_length=128,
        )
        source_ref = _text(
            payload.get("source_ref"), "source_ref", required=True, max_length=500
        )
        state = self.storage.load()
        existing = next(
            (
                row for row in state.get("handbooks", [])
                if (row.get("metadata") or {}).get("source_sha256") == source_hash
            ),
            None,
        )
        if existing:
            return {"created": False, "handbook": copy.deepcopy(existing)}
        project = next(
            (
                row for row in state["projects"]
                if row.get("bootstrap_key") == "portfolio:course:ENGR1010J:FA26"
            ),
            None,
        )
        if not project:
            raise LearningValidationError("ENGR1010J course project is missing")
        domain = next(
            (
                row for row in state["learning_domains"]
                if row.get("key") == "ai_agent"
            ),
            None,
        )
        metadata = {
            "source_sha256": source_hash,
            "source_ref": source_ref,
            "original_proposal_id": payload.get("proposal_id", ""),
            "related_domain_ids": [domain["id"]] if domain else [],
            "imported_at": now_iso(),
        }
        handbook = self.workspace.record_handbook({
            "proposal_id": payload.get("proposal_id", ""),
            "project_id": project["id"],
            "title": title,
            "markdown": markdown,
            "resources": _safe_resource_refs(payload.get("resource_refs") or []),
            "metadata": metadata,
        })
        def mutate(current):
            linked_domain = find_by_id(
                current["learning_domains"],
                domain["id"] if domain else "",
            )
            if linked_domain and project["id"] not in linked_domain.setdefault(
                "related_project_ids", []
            ):
                linked_domain["related_project_ids"].append(project["id"])
            return copy.deepcopy(handbook)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.handbook.imported",
                "project_id": project["id"],
                "handbook_id": row["id"],
                "payload": {"source_sha256": source_hash},
            },
        )
        return {"created": True, "handbook": self.workspace.get_handbook(result["id"])}

    def associate_project(self, project_id: str, demand: str = "", title: str = "") -> dict:
        def mutate(state):
            linked = self._associate_project_in_state(
                state, project_id, demand, title
            )
            return linked

        result, _ = self.storage.mutate(
            mutate,
            lambda value, _state: {
                "event_type": "learning.portfolio.project-linked",
                "project_id": project_id,
                "payload": value,
            },
        )
        return result

    @staticmethod
    def _associate_project_in_state(state, project_id, demand, title):
        project = find_by_id(state["projects"], project_id)
        if not project:
            return {"offering_ids": [], "domain_ids": []}
        searchable = f"{demand} {title}".lower()
        offering_ids = []
        domain_ids = []
        if "engr1010j" in searchable or "gpt" in searchable:
            for offering in state["course_offerings"]:
                if offering["course_code"] == "ENGR1010J":
                    offering_ids.append(offering["id"])
                    if project_id not in offering.setdefault("related_project_ids", []):
                        offering["related_project_ids"].append(project_id)
        for domain in state["learning_domains"]:
            if (
                ("gpt" in searchable or "transformer" in searchable or "ai" in searchable)
                and domain.get("key") == "ai_agent"
            ) or (
                "english" in searchable and domain.get("key") == "english_toefl"
            ):
                domain_ids.append(domain["id"])
                if project_id not in domain.setdefault("related_project_ids", []):
                    domain["related_project_ids"].append(project_id)
        if offering_ids or domain_ids:
            project["portfolio_visible"] = False
            project["kind"] = "GENERATED_PROJECT"
        return {"offering_ids": offering_ids, "domain_ids": domain_ids}

