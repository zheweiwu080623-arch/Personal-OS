"""Deterministic Learning Prompt Compiler.

The compiler performs one local interpretation pass:

natural language -> intent -> relevant UOS context -> role route
-> typed LearningTaskSpec -> final Agent prompt.

It never calls a model. The caller may then invoke the existing AgentGateway
exactly once with the compiled prompt.
"""
from __future__ import annotations

import copy
import json
import os
import pathlib
import re
from typing import Any

from .learning import LearningValidationError
from .store import now_iso, uid

COMPILER_VERSION = "1.0.0"
SPEC_SCHEMA = "uos.learning.task_spec.v1"
ROLE_SCHEMA = "uos.learning.role.v1"

TASK_TYPES = (
    "EXPLAIN_CONCEPT",
    "DERIVE_MATHEMATICS",
    "SOLVE_PROBLEM",
    "DEBUG_CODE",
    "ANALYZE_SYSTEM",
    "CREATE_EXERCISE",
    "ASSESS_MASTERY",
    "BUILD_LEARNING_PATH",
    "MAP_KNOWLEDGE",
    "FIND_LEARNING_RESOURCES",
    "RESEARCH_GUIDANCE",
    "REVIEW_LEARNING_EVIDENCE",
    "TEACH_THEN_ASSESS",
    "CREATE_LEARNING_PROJECT",
    "REVISE_LEARNING_PROJECT",
)

ROLE_BY_TASK = {
    "EXPLAIN_CONCEPT": "tutor",
    "DERIVE_MATHEMATICS": "tutor",
    "SOLVE_PROBLEM": "tutor",
    "DEBUG_CODE": "tutor",
    "ANALYZE_SYSTEM": "tutor",
    "CREATE_EXERCISE": "examiner",
    "ASSESS_MASTERY": "examiner",
    "BUILD_LEARNING_PATH": "mapper",
    "MAP_KNOWLEDGE": "mapper",
    "FIND_LEARNING_RESOURCES": "mapper",
    "RESEARCH_GUIDANCE": "mapper",
    "REVIEW_LEARNING_EVIDENCE": "examiner",
    "TEACH_THEN_ASSESS": "tutor_then_examiner",
    "CREATE_LEARNING_PROJECT": "mapper_then_tutor",
    "REVISE_LEARNING_PROJECT": "mapper_then_tutor",
}

ROLE_DIR = pathlib.Path(__file__).resolve().parent / "learning_roles"
ROLE_FILES = {
    "tutor": ROLE_DIR / "tutor.v1.json",
    "examiner": ROLE_DIR / "examiner.v1.json",
    "mapper": ROLE_DIR / "mapper.v1.json",
}

_STOPWORDS = {
    "为什么", "怎么", "如何", "什么", "一下", "这个", "那个", "我想", "请帮",
    "帮我", "还是", "应该", "可以", "真的", "理解", "自己", "是不是", "先学",
}


def load_roles() -> dict[str, dict]:
    roles = {}
    for role_id, path in ROLE_FILES.items():
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("schema") != ROLE_SCHEMA or raw.get("role_id") != role_id:
            raise LearningValidationError(f"invalid Learning role definition: {role_id}")
        roles[role_id] = raw
    return roles


def classify_intent(message: str) -> tuple[str, str, str]:
    """Return task_type, selected_agent_role, teaching/assessment strategy."""
    text = str(message or "").strip().lower()
    if not text:
        raise LearningValidationError("message is required")

    if (
        any(word in text for word in ("修改学习项目", "调整学习项目", "重新规划学习路径",
                                      "改一下学习路径", "revise learning project"))
        or ("项目" in text and any(word in text for word in ("修改", "调整", "重新规划")))
    ):
        return "REVISE_LEARNING_PROJECT", "mapper_then_tutor", "revise_project_blueprint"
    if (
        any(word in text for word in (
            "我想学习", "我想系统学习", "帮我系统学", "帮我制定学习计划",
            "完整学习", "系统掌握", "学会", "learn how to", "learn transformer",
            "study plan", "learning project",
        ))
        and not any(word in text for word in ("先教我一下，再测试", "测试一下自己"))
    ):
        return "CREATE_LEARNING_PROJECT", "mapper_then_tutor", "context_to_blueprint_to_handbook"
    if (
        ("教" in text or "讲" in text or "解释" in text)
        and any(word in text for word in ("测试", "考", "会不会", "检验"))
    ):
        return "TEACH_THEN_ASSESS", "tutor_then_examiner", "teach_then_independent_assessment"
    if any(word in text for word in ("代码", "报错", "bug", "debug", "结果不对", "mask")):
        return "DEBUG_CODE", "tutor", "diagnose_then_request_minimal_reproduction"
    if any(word in text for word in (
        "测试一下", "考考", "考我", "出题考我", "评估我", "掌握了吗",
        "真的理解", "测试自己", "检查我是否理解", "检查是否理解",
        "是否真正理解",
    )):
        return "ASSESS_MASTERY", "examiner", "four_dimension_independent_assessment"
    if any(word in text for word in ("先学", "路线", "路径", "先后", "学习顺序")):
        return "BUILD_LEARNING_PATH", "mapper", "compare_sequences_and_tradeoffs"
    if any(word in text for word in ("知识树", "知识图谱", "定位", "依赖关系")):
        return "MAP_KNOWLEDGE", "mapper", "knowledge_map_with_prerequisites"
    if any(word in text for word in ("资料", "教材", "论文推荐", "资源")):
        return "FIND_LEARNING_RESOURCES", "mapper", "provenance_aware_resource_mapping"
    if any(word in text for word in ("科研", "研究空白", "research gap", "experiment")):
        return "RESEARCH_GUIDANCE", "mapper", "research_question_and_experiment_guidance"
    if any(word in text for word in ("复习证据", "学习证据", "回顾我学过", "review evidence")):
        return "REVIEW_LEARNING_EVIDENCE", "examiner", "evidence_review_before_reassessment"
    if any(word in text for word in ("出题", "练习", "给我题", "题给我")):
        return "CREATE_EXERCISE", "examiner", "non_multiple_choice_practice"
    if any(word in text for word in ("推导", "证明", "derive", "证明过程")):
        return "DERIVE_MATHEMATICS", "tutor", "derivation_with_explicit_assumptions"
    if any(word in text for word in ("解这道", "求解", "solve", "答案是多少")):
        return "SOLVE_PROBLEM", "tutor", "guided_solution_with_reasoning"
    if any(word in text for word in ("系统分析", "架构", "性能瓶颈", "并发", "分布式")):
        return "ANALYZE_SYSTEM", "tutor", "systematic_analysis_with_tradeoffs"
    return "EXPLAIN_CONCEPT", "tutor", "intuition_then_formal_reasoning"


def _tokens(text: Any) -> set[str]:
    raw = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]{2,}", str(text or "").lower())
    out: set[str] = set()
    for token in raw:
        if token in _STOPWORDS or len(token) < 2:
            continue
        out.add(token)
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            out.update(token[i:i + 2] for i in range(max(0, len(token) - 1)))
    return out


def _topic_from_message(message: str) -> str:
    text = re.sub(r"\s+", " ", str(message or "").strip())
    for prefix in ("请帮我", "帮我", "我想", "请问", "能不能", "可以"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip("，,。?？ ")
    return text[:240] or "UNKNOWN"


def _unit_evidence(state: dict, unit_id: str) -> list[dict]:
    return [row for row in state.get("evidence", []) if row.get("unit_id") == unit_id]


def _choose_project(state: dict, message: str, project_id: str, unit_id: str):
    projects = state.get("projects", [])
    if project_id:
        project = next((row for row in projects if row.get("id") == project_id), None)
        if not project:
            raise LearningValidationError("learning_project_ref does not exist")
    else:
        message_tokens = _tokens(message)
        scored = []
        for project in projects:
            units = [
                row for row in state.get("units", [])
                if row.get("project_id") == project.get("id")
            ]
            haystack = " ".join([
                project.get("title", ""),
                project.get("objective", ""),
                project.get("motivation", ""),
                *[row.get("title", "") for row in units],
                *[row.get("objective", "") for row in units],
            ])
            score = len(message_tokens & _tokens(haystack))
            if score:
                scored.append((score, project.get("updated_at", ""), project))
        project = max(scored, key=lambda row: (row[0], row[1]))[2] if scored else None
        if not project:
            active = [row for row in projects if row.get("status") == "ACTIVE"]
            if len(active) == 1:
                project = active[0]

    if not project:
        return None, None, []
    units = sorted(
        (row for row in state.get("units", []) if row.get("project_id") == project["id"]),
        key=lambda row: (row.get("position", 0), row.get("created_at", "")),
    )
    selected = None
    if unit_id:
        selected = next((row for row in units if row.get("id") == unit_id), None)
        if not selected:
            raise LearningValidationError("learning_unit_ref does not belong to the project")
    if not selected:
        message_tokens = _tokens(message)
        scored = []
        for unit in units:
            score = len(message_tokens & _tokens(
                f"{unit.get('title', '')} {unit.get('objective', '')}"
            ))
            if score:
                scored.append((score, unit.get("position", 0), unit))
        if scored:
            selected = max(scored, key=lambda row: (row[0], -row[1]))[2]
        elif units:
            selected = next(
                (row for row in units if row.get("status") in {"STUDYING", "PRACTICING"}),
                units[0],
            )
    return project, selected, units


def _learner_level(units: list[dict], selected: dict | None) -> str:
    if not selected:
        return "UNKNOWN"
    evidence = _unit_evidence({"evidence": [e for u in units for e in u.get("_evidence", [])]}, selected["id"])
    if not evidence:
        return "UNKNOWN"
    levels = {row.get("mastery_effect") for row in evidence}
    if "UNDERSTOOD" in levels:
        return "evidence_supported:UNDERSTOOD"
    return "evidence_supported:EMERGING"


def _preferences(svc, message: str) -> list[dict]:
    if not svc:
        return []
    try:
        rows = svc.ctx.by_type("PREFERENCE") or []
    except Exception:  # noqa: BLE001
        return []
    learning_terms = {"学习", "课程", "研究", "research", "ai", "acm", "项目"}
    message_tokens = _tokens(message)
    out = []
    for row in rows:
        text = str(row.get("content") or row.get("text") or row.get("value") or "")
        if not text:
            continue
        if any(term in text.lower() for term in learning_terms) or (
            message_tokens & _tokens(text)
        ):
            out.append({
                "ref": f"uos:preference:{row.get('id', '')}",
                "excerpt": text[:240],
            })
        if len(out) >= 4:
            break
    return out


def _strategy_for(task_type: str, message: str) -> str:
    if task_type == "DEBUG_CODE":
        return "ask for the smallest code/error reproduction only if unavailable; then debug that issue"
    if any(word in message for word in ("直觉", "为什么")):
        return "intuition first, then formal reason and a small check"
    if any(word in message for word in ("推导", "证明")):
        return "derive step by step with assumptions made explicit"
    return "clear explanation, worked reasoning and one small formative check"


def _expected_output(task_type: str) -> list[str]:
    return {
        "EXPLAIN_CONCEPT": [
            "focused direct answer", "only the necessary explanation",
            "one small understanding check", "do not return a full handbook",
        ],
        "DERIVE_MATHEMATICS": ["derivation", "assumptions", "interpretation", "common mistake"],
        "SOLVE_PROBLEM": ["guided solution", "reasoning checkpoints", "transfer check"],
        "DEBUG_CODE": ["probable root cause", "minimal diagnostic", "fix criteria"],
        "ANALYZE_SYSTEM": ["system boundary", "failure paths", "tradeoffs", "verification"],
        "CREATE_EXERCISE": ["concept task", "reasoning task", "code/system task", "transfer task"],
        "ASSESS_MASTERY": ["four-dimension assessment", "no premature answer", "error classification"],
        "BUILD_LEARNING_PATH": ["sequence options", "prerequisites", "tradeoffs", "next bounded step"],
        "MAP_KNOWLEDGE": ["topic position", "prerequisites", "dependents", "research connections"],
        "FIND_LEARNING_RESOURCES": ["verified resources", "provenance", "priority", "opportunity cost"],
        "RESEARCH_GUIDANCE": ["question", "hypothesis", "baseline", "experiment", "metric"],
        "REVIEW_LEARNING_EVIDENCE": ["evidence summary", "gaps", "reassessment plan"],
        "TEACH_THEN_ASSESS": ["teaching phase", "boundary note", "independent assessment phase"],
        "CREATE_LEARNING_PROJECT": [
            "context-backed blueprint", "adaptive learning rounds",
            "resource provenance", "lecture-style handbook",
        ],
        "REVISE_LEARNING_PROJECT": [
            "revised blueprint section", "impact on rounds/resources",
            "new handbook version",
        ],
    }.get(task_type, ["learning response"])


def _response_language(message: str, project: dict | None) -> str:
    text = str(message or "")
    if project and any(
        term in str(project.get("title") or "") for term in ("英语", "TOEFL")
    ):
        return "english_practice_with_chinese_support_when_requested"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "chinese_first_keep_standard_english_terms"
    return "english_with_chinese_optional"


def _section_excerpt(markdown: str, message: str, unit: dict | None) -> list[dict]:
    text = str(markdown or "")
    headings = list(re.finditer(r"(?m)^(#{1,4})\s+(.+?)\s*$", text))
    wanted_tokens = _tokens(
        f"{message} {(unit or {}).get('title', '')} {(unit or {}).get('objective', '')}"
    )
    scored = []
    for index, match in enumerate(headings):
        start = match.start()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        heading = match.group(2).strip()
        body = text[start:min(end, start + 4500)]
        score = len(wanted_tokens & _tokens(f"{heading} {body}"))
        scored.append((score, start, heading, body))
    scored.sort(key=lambda row: (row[0], -row[1]), reverse=True)
    selected = [row for row in scored if row[0] > 0][:2] or scored[:1]
    return [
        {
            "heading": heading,
            "excerpt": re.sub(r"\n{3,}", "\n\n", body).strip()[:2600],
            "selection_score": score,
        }
        for score, _start, heading, body in selected
    ]


def _relevant_handbook_context(state: dict, project: dict | None, unit: dict | None,
                               message: str) -> list[dict]:
    if not project:
        return []
    rows = sorted(
        (
            row for row in state.get("handbooks", [])
            if row.get("project_id") == project.get("id")
        ),
        key=lambda row: (int(row.get("version") or 0), row.get("created_at", "")),
        reverse=True,
    )
    if not rows:
        return []
    latest = rows[0]
    return [{
        "handbook_id": latest["id"],
        "title": latest.get("title", ""),
        "version": latest.get("version"),
        "sections": _section_excerpt(latest.get("markdown", ""), message, unit),
        "source_coverage": latest.get("metadata", {}).get(
            "source_coverage", "UNKNOWN"
        ),
    }]


def _recent_learning_context(state: dict, project: dict | None, unit: dict | None) -> dict:
    if not project:
        return {"activities": [], "unresolved_topics": [], "examiner_feedback": []}
    activities = sorted(
        (
            row for row in state.get("activities", [])
            if row.get("project_id") == project.get("id")
            and (not unit or row.get("unit_id") == unit.get("id"))
        ),
        key=lambda row: row.get("created_at", ""),
        reverse=True,
    )[:6]
    activity_rows = [{
        "ref": f"uos:learning-activity:{row['id']}",
        "activity_type": row.get("activity_type"),
        "summary": row.get("summary", ""),
        "workflow_state": row.get("workflow_state"),
        "understood_topics": row.get("understood_topics") or [],
        "unresolved_topics": row.get("unresolved_topics") or [],
        "created_at": row.get("created_at"),
    } for row in activities]
    unresolved = []
    for row in activities:
        for topic in row.get("unresolved_topics") or []:
            if topic not in unresolved:
                unresolved.append(topic)
    examiner_feedback = []
    for row in activities:
        if row.get("activity_type") != "ASSESSMENT":
            continue
        versions = row.get("feedback_versions") or []
        latest = versions[-1] if versions else {}
        examiner_feedback.append({
            "ref": f"uos:learning-activity:{row['id']}",
            "feedback_status": row.get("feedback_status"),
            "feedback_excerpt": str(
                row.get("current_feedback") or latest.get("answer") or ""
            )[:1200],
            "rubric_version": row.get("assessment_rubric_version"),
            "evaluator_version": row.get("assessment_evaluator_version"),
        })
        if len(examiner_feedback) >= 3:
            break
    return {
        "activities": activity_rows,
        "unresolved_topics": unresolved[:8],
        "examiner_feedback": examiner_feedback,
    }


def _render_role_prompt(role: str, roles: dict[str, dict]) -> str:
    role_ids = {
        "tutor_then_examiner": ["tutor", "examiner"],
        "mapper_then_tutor": ["mapper", "tutor"],
    }.get(role, [role])
    blocks = []
    for index, role_id in enumerate(role_ids, 1):
        row = roles[role_id]
        prefix = f"Role phase {index}: " if len(role_ids) > 1 else "Role: "
        blocks.append(
            f"{prefix}{row['name']} v{row['version']}\n"
            + "\n".join(f"- {line}" for line in row.get("instructions", []))
            + "\nForbidden:\n"
            + "\n".join(f"- {line}" for line in row.get("forbidden", []))
        )
    if role == "tutor_then_examiner":
        blocks.append(
            "Composite execution rule: complete a concise teaching step first. "
            "Then clearly mark the boundary and switch to an independent assessment. "
            "Do not treat the teaching answer as the learner's assessment response."
        )
    elif role == "mapper_then_tutor":
        blocks.append(
            "Composite project-generation rule: Mapper produces the complete project blueprint "
            "from retrieved UOS context; resources are then retrieved through existing source tools; "
            "Tutor synthesizes the lecture-style handbook from the approved plan and verified sources. "
            "Do not skip missing stages or invent resources."
        )
    return "\n\n".join(blocks)


def compile_learning_task(
    workspace,
    user_message: str,
    *,
    project_id: str = "",
    unit_id: str = "",
    svc=None,
    correction: dict | None = None,
) -> dict:
    message = str(user_message or "").strip()
    if not message:
        raise LearningValidationError("message is required")
    if len(message) > 12000:
        raise LearningValidationError("message is too long")
    state = workspace.state()
    task_type, role, strategy = classify_intent(message)
    correction = correction or {}
    allowed_corrections = {
        "task_type", "selected_agent_role", "target_topic", "requested_depth",
        "learning_project_ref", "learning_unit_ref",
    }
    unknown = set(correction) - allowed_corrections
    if unknown:
        raise LearningValidationError(
            f"unsupported task corrections: {', '.join(sorted(unknown))}"
        )
    if "task_type" in correction:
        task_type = str(correction["task_type"]).upper()
        if task_type not in TASK_TYPES:
            raise LearningValidationError("invalid corrected task_type")
        role = ROLE_BY_TASK[task_type]
        strategy = f"user_corrected:{strategy}"
    if "selected_agent_role" in correction:
        role = str(correction["selected_agent_role"])
        if role not in {
            "tutor", "examiner", "mapper", "tutor_then_examiner", "mapper_then_tutor",
        }:
            raise LearningValidationError("invalid corrected selected_agent_role")
    project_id = str(correction.get("learning_project_ref") or project_id or "")
    unit_id = str(correction.get("learning_unit_ref") or unit_id or "")
    project, unit, units = _choose_project(state, message, project_id, unit_id)

    for candidate in units:
        candidate["_evidence"] = _unit_evidence(state, candidate["id"])
    selected_evidence = _unit_evidence(state, unit["id"]) if unit else []
    prerequisites = []
    if unit:
        refs = set(unit.get("prerequisite_unit_refs") or [])
        for candidate in units:
            if candidate["id"] in refs:
                prerequisites.append({
                    "unit_id": candidate["id"],
                    "title": candidate.get("title", ""),
                    "mastery": candidate.get("mastery", "UNKNOWN"),
                    "has_evidence": bool(candidate.get("_evidence")),
                })

    resource_refs = []
    resource_provenance = []
    if project:
        for value in project.get("resource_refs") or []:
            resource_refs.append(value)
            resource_provenance.append({
                "ref": str(value),
                "source_ref": f"uos:learning-project:{project['id']}",
                "provenance": "user_supplied_project_reference",
            })
    if unit:
        for value in unit.get("materials") or []:
            resource_refs.append(value)
            resource_provenance.append({
                "ref": str(value),
                "source_ref": f"uos:learning-unit:{unit['id']}",
                "provenance": "user_supplied_unit_material_reference",
            })
    if project:
        for material in state.get("external_materials", []):
            if (
                material.get("classification_state") == "ACCEPTED"
                and material.get("project_id") == project.get("id")
            ):
                ref = material.get("cairn_ref") or f"uos:external-material:{material['id']}"
                resource_refs.append(ref)
                resource_provenance.append({
                    "ref": ref,
                    "source_ref": material.get("source_ref", ""),
                    "provenance": material.get("source", "external_material"),
                    "inspection_state": material.get("inspection_state", "UNKNOWN"),
                    "inspected": bool(material.get("inspected")),
                })
    resource_refs = list(dict.fromkeys(str(value) for value in resource_refs if value))[:12]
    recent_learning = _recent_learning_context(state, project, unit)
    relevant_handbooks = _relevant_handbook_context(
        state, project, unit, message
    )
    preparation_pack = next(
        (
            row for row in state.get("preparation_packs", [])
            if project and row.get("project_id") == project.get("id")
        ),
        None,
    )
    if preparation_pack:
        for source in (preparation_pack.get("sources") or [])[:12]:
            ref = source.get("source_ref") or source.get("url", "")
            if ref and ref not in resource_refs:
                resource_refs.append(ref)
                resource_provenance.append({
                    "ref": ref,
                    "source_ref": source.get("url", ""),
                    "provenance": source.get("authority", "UNKNOWN"),
                    "inspection_state": source.get("inspection_state", "UNKNOWN"),
                    "inspected": source.get("inspection_state") == "INSPECTED",
                })

    evidence_context = []
    candidates = selected_evidence or [
        row for row in state.get("evidence", [])
        if project and row.get("project_id") == project.get("id")
    ]
    message_tokens = _tokens(message)
    ranked = []
    for row in candidates:
        text = f"{row.get('raw_answer', '')} {row.get('notes', '')}"
        score = len(message_tokens & _tokens(text))
        ranked.append((score, row.get("created_at", ""), row))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    for _score, _created, row in ranked[:5]:
        evidence_context.append({
            "ref": f"uos:learning-evidence:{row['id']}",
            "unit_id": row.get("unit_id"),
            "self_assessment": row.get("self_assessment"),
            "mastery_effect": row.get("mastery_effect"),
            "excerpt": str(row.get("raw_answer") or row.get("notes") or "")[:320],
        })

    learner_level = (
        "evidence_supported:UNDERSTOOD"
        if any(row.get("mastery_effect") == "UNDERSTOOD" for row in evidence_context)
        else ("evidence_supported:EMERGING" if evidence_context else "UNKNOWN")
    )
    identified_gaps = []
    if unit and prerequisites:
        for prerequisite in prerequisites:
            if not prerequisite["has_evidence"]:
                identified_gaps.append(
                    f"prerequisite lacks recorded evidence: {prerequisite['title']}"
                )
    unresolved = []
    if not project:
        unresolved.append("No specific Learning Project matched this request; learner level is UNKNOWN.")
    if task_type == "DEBUG_CODE" and not any(
        word in message.lower() for word in ("traceback", "```", "error:", "报错内容")
    ):
        unresolved.append(
            "The request lacks the smallest code or error reproduction needed for a grounded fix."
        )
    preferences = _preferences(svc, message)
    context_summary = {
        "project": {
            "ref": f"uos:learning-project:{project['id']}",
            "title": project.get("title"),
            "objective": project.get("objective"),
        } if project else None,
        "unit": {
            "ref": f"uos:learning-unit:{unit['id']}",
            "title": unit.get("title"),
            "objective": unit.get("objective"),
            "mastery": unit.get("mastery", "UNKNOWN"),
        } if unit else None,
        "prerequisites": prerequisites,
        "evidence": evidence_context,
        "resources": resource_refs,
        "resource_provenance": resource_provenance[:12],
        "recent_learning": recent_learning,
        "relevant_handbook_sections": relevant_handbooks,
        "preparation_pack": {
            "pack_id": preparation_pack.get("id"),
            "exam_format": preparation_pack.get("profile", {}).get("exam_format"),
            "test_date_status": preparation_pack.get("profile", {}).get("test_date_status"),
            "baseline_summary": {
                skill: row.get("baseline_state", "NOT_ASSESSED")
                for skill, row in (preparation_pack.get("skills") or {}).items()
            },
            "next_action": preparation_pack.get("plan", {}).get("next_action", ""),
        } if preparation_pack else None,
        "preferences": preferences,
        "unknowns": unresolved,
        "selected_project_scope": "request_relevant_only",
    }
    roles = load_roles()
    role_versions = (
        f"tutor@{roles['tutor']['version']}+examiner@{roles['examiner']['version']}"
        if role == "tutor_then_examiner"
        else (
            f"mapper@{roles['mapper']['version']}+tutor@{roles['tutor']['version']}"
            if role == "mapper_then_tutor"
            else f"{role}@{roles[role]['version']}"
        )
    )
    task_type = task_type if "task_type" not in correction else task_type
    spec = {
        "schema": SPEC_SCHEMA,
        "original_user_message": message,
        "task_type": task_type,
        "selected_agent_role": role,
        "target_topic": str(
            correction.get("target_topic")
            or (
                unit.get("title")
                if unit and len(_tokens(message) - {"教我", "测试", "会不会"}) <= 2
                else _topic_from_message(message)
            )
        ),
        "learning_project_ref": f"uos:learning-project:{project['id']}" if project else "UNKNOWN",
        "learning_unit_ref": f"uos:learning-unit:{unit['id']}" if unit else "UNKNOWN",
        "learning_objective": (
            unit.get("objective") if unit else project.get("objective") if project else "UNKNOWN"
        ),
        "learner_level": learner_level,
        "known_prerequisites": prerequisites,
        "identified_knowledge_gaps": identified_gaps,
        "relevant_learning_evidence_refs": [
            row["ref"] for row in evidence_context
        ],
        "relevant_resource_refs": resource_refs,
        "relevant_handbook_sections": relevant_handbooks,
        "recent_learning_activity_refs": [
            row["ref"] for row in recent_learning["activities"]
        ],
        "unresolved_learning_topics": recent_learning["unresolved_topics"],
        "recent_examiner_feedback_refs": [
            row["ref"] for row in recent_learning["examiner_feedback"]
        ],
        "preparation_pack_ref": (
            f"uos:preparation-pack:{preparation_pack['id']}"
            if preparation_pack else "UNKNOWN"
        ),
        "response_language": _response_language(message, project),
        "requested_depth": str(correction.get("requested_depth") or (
            "deep" if any(word in message for word in ("深入", "详细", "推导", "证明"))
            else "standard"
        )),
        "preferred_teaching_or_assessment_strategy": strategy,
        "expected_output": (
            _expected_output(task_type)
            + (
                ["mathematical reasoning"]
                if task_type in {"EXPLAIN_CONCEPT", "DERIVE_MATHEMATICS"}
                and any(word in message.lower() for word in (
                    "sqrt", "d_k", "公式", "推导", "证明", "概率", "方差",
                ))
                else []
            )
        ),
        "response_contract": (
            "Answer only the current request using the relevant unit and bounded context. "
            "Do not reproduce the full Handbook. Adapt length to complexity. "
            "For Chinese technical questions, explain in Chinese while retaining standard "
            "English terms, identifiers and mathematical notation."
        ),
        "execution_constraints": [
            "Use only the supplied UOS Learning context and clearly mark UNKNOWN fields.",
            "Do not invent mastery, completed units or evidence.",
            "Do not mutate Learning state from the model response.",
            "Do not perform external writes or paid actions.",
            "If an unresolved question materially changes the required action, ask exactly one concise clarifying question before proceeding.",
            "Never return an entire handbook when the user asks one focused question.",
            "Cite only resources actually marked INSPECTED; metadata-only resources may be named only as unavailable or pending inspection.",
            "Do not create Evidence, mastery changes or handbook versions from a Tutor response.",
        ],
        "assumptions": [
            "The original user message is authoritative for intent.",
            "Self-assessment is not independent mastery verification.",
        ],
        "unresolved_questions": unresolved,
        "compiler_version": COMPILER_VERSION,
        "role_prompt_version": role_versions,
    }
    role_layer = _render_role_prompt(role, roles)
    prompt = (
        f"[ROLE LAYER · {role_versions}]\n{role_layer}\n\n"
        "[TYPED LEARNING TASK SPEC · uos.learning.task_spec.v1]\n"
        f"{json.dumps(spec, ensure_ascii=False, indent=2)}\n\n"
        "[RETRIEVED UOS LEARNING CONTEXT · relevant only]\n"
        f"{json.dumps(context_summary, ensure_ascii=False, indent=2)[:14000]}\n\n"
        "[ORIGINAL USER MESSAGE · preserve this authority]\n"
        f"{message}\n"
    )
    interpretation = {
        "task_type": task_type,
        "selected_agent_role": role,
        "learning_objective": spec["learning_objective"],
        "context_used": [
            value for value in (
                context_summary["project"]["ref"] if context_summary["project"] else "",
                context_summary["unit"]["ref"] if context_summary["unit"] else "",
                *[row["ref"] for row in evidence_context],
                *[row["ref"] for row in recent_learning["activities"]],
                *[row["ref"] for row in recent_learning["examiner_feedback"]],
                *[row["ref"] for row in preferences],
                *[
                    f"uos:learning-handbook:{row['handbook_id']}"
                    for row in relevant_handbooks
                ],
            ) if value
        ],
        "unknowns": unresolved,
    }
    return {
        "spec": spec,
        "compiled_prompt": prompt,
        "context_summary": context_summary,
        "interpretation": interpretation,
        "role_definition": roles.get(role) or {
            "role_id": role,
            "version": role_versions,
            "components": {
                "tutor_then_examiner": ["tutor", "examiner"],
                "mapper_then_tutor": ["mapper", "tutor"],
            }.get(role, [role]),
        },
    }


class LearningInteractionService:
    def __init__(self, workspace, svc=None):
        self.workspace = workspace
        self.svc = svc

    def compile(
        self,
        user_message: str,
        *,
        project_id: str = "",
        unit_id: str = "",
        correction: dict | None = None,
        assessment_operation_id: str = "",
        persist: bool = True,
    ) -> dict:
        compiled = compile_learning_task(
            self.workspace,
            user_message,
            project_id=project_id,
            unit_id=unit_id,
            svc=self.svc,
            correction=correction,
        )
        if not persist:
            return compiled
        interaction_payload = {
            "original_user_message": user_message,
            "task_spec": compiled["spec"],
            "compiled_prompt": compiled["compiled_prompt"],
            "context_summary": compiled["context_summary"],
            "interpretation": compiled["interpretation"],
            "status": "COMPILED",
            "correction_history": [],
        }
        if assessment_operation_id:
            interaction_payload["assessment_operation_id"] = assessment_operation_id
        interaction = self.workspace.record_interaction(interaction_payload)
        interaction["interpretation"] = compiled["interpretation"]
        interaction["role_definition"] = compiled["role_definition"]
        return interaction

    def correct(self, interaction_id: str, correction: dict) -> dict:
        current = self.workspace.get_interaction(interaction_id)
        project_ref = current.get("task_spec", {}).get("learning_project_ref", "")
        unit_ref = current.get("task_spec", {}).get("learning_unit_ref", "")
        if "learning_project_ref" in correction and "learning_unit_ref" not in correction:
            unit_ref = "UNKNOWN"
        compiled = compile_learning_task(
            self.workspace,
            current["original_user_message"],
            project_id="" if project_ref == "UNKNOWN" else project_ref.split(":")[-1],
            unit_id="" if unit_ref == "UNKNOWN" else unit_ref.split(":")[-1],
            svc=self.svc,
            correction=correction,
        )
        history = copy.deepcopy(current.get("correction_history") or [])
        history.append({
            "at": now_iso(),
            "correction": copy.deepcopy(correction),
            "previous_task_type": current.get("task_spec", {}).get("task_type"),
            "previous_role": current.get("task_spec", {}).get("selected_agent_role"),
        })
        updated = self.workspace.update_interaction(interaction_id, {
            "task_spec": compiled["spec"],
            "compiled_prompt": compiled["compiled_prompt"],
            "context_summary": compiled["context_summary"],
            "interpretation": compiled["interpretation"],
            "correction_history": history,
            "status": "COMPILED",
        })
        updated["role_definition"] = compiled["role_definition"]
        return updated

    def execute(self, interaction_id: str, *, timeout: float = 180.0) -> dict:
        if not self.svc:
            raise LearningValidationError("Agent Gateway services are unavailable")
        current = self.workspace.get_interaction(interaction_id)
        if not current.get("compiled_prompt"):
            raise LearningValidationError("compiled prompt is missing")
        role = current.get("task_spec", {}).get("selected_agent_role", "")
        if (
            os.environ.get("UNIVERSITY_OS_TEST_MODE") == "1"
            and os.environ.get("UNIVERSITY_OS_LEARNING_TEST_MODEL") == "auto_builder"
            and role in {"tutor", "examiner"}
        ):
            from .learning_test_fixture import fixture_model

            result = fixture_model(
                current["compiled_prompt"],
                role=role,
                timeout=timeout,
            )
        else:
            from . import gateway

            result = gateway.ask(
                self.svc,
                current["original_user_message"],
                compiled_prompt=current["compiled_prompt"],
                explicit_context={
                    "learning_task_spec": current.get("task_spec") or {},
                    "learning_context": current.get("context_summary") or {},
                },
                relevant_context_request=role or "learning",
                intent="learning:" + (role or "unknown"),
                timeout=timeout,
            )
        status = "COMPLETED" if result.get("status") == "ok" else (
            "DETERMINISTIC" if result.get("status") == "deterministic" else "FAILED"
        )
        previous_result = current.get("result")
        history = copy.deepcopy(current.get("result_history") or [])
        if previous_result:
            history.append({
                "at": current.get("updated_at") or now_iso(),
                "status": current.get("status"),
                "result": copy.deepcopy(previous_result),
            })
        updated = self.workspace.update_interaction(interaction_id, {
            "status": status,
            "result": result,
            "result_history": history,
        })
        updated["interpretation"] = current.get("interpretation") or {}
        return updated

    def get(self, interaction_id: str) -> dict:
        return self.workspace.get_interaction(interaction_id)

    def list(self, *, limit: int = 30) -> list[dict]:
        return self.workspace.interactions(limit=limit)
