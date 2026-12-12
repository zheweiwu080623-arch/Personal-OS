"""Focused teaching, handbook revision and bounded adaptive recommendations."""
from __future__ import annotations

import copy
import hashlib
import re

from .learning import (
    LearningNotFound,
    LearningValidationError,
    _text,
    find_by_id,
)
from .store import now_iso


def _stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _heading_block(markdown: str, heading: str) -> tuple[int, int, str]:
    lines = markdown.splitlines(keepends=True)
    offset = 0
    start = -1
    level = 0
    end = len(markdown)
    for line in lines:
        plain = line.rstrip("\r\n")
        match = re.match(r"^(#{1,6})\s+(.*?)\s*$", plain)
        if start < 0:
            if match and match.group(2).strip() == heading.strip():
                start = offset
                level = len(match.group(1))
        elif match and len(match.group(1)) <= level:
            end = offset
            break
        offset += len(line)
    if start < 0:
        raise LearningValidationError("handbook section heading was not found")
    return start, end, markdown[start:end].strip()


class LearningExperienceService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def handbook_versions(self, handbook_id: str) -> list[dict]:
        source = self.workspace.get_handbook(handbook_id)
        family_id = source.get("family_id") or source.get("proposal_id") or source["id"]
        rows = [
            copy.deepcopy(row)
            for row in self.storage.load().get("handbooks", [])
            if (
                row.get("family_id") or row.get("proposal_id") or row.get("id")
            ) == family_id
        ]
        return sorted(
            rows,
            key=lambda row: (int(row.get("version") or 0), row.get("created_at", "")),
            reverse=True,
        )

    def append_tutor_response(
        self,
        handbook_id: str,
        interaction_id: str,
        *,
        section_title: str = "",
    ) -> dict:
        handbook = self.workspace.get_handbook(handbook_id)
        interaction = self.workspace.get_interaction(interaction_id)
        role = interaction.get("task_spec", {}).get("selected_agent_role")
        if role not in {"tutor", "tutor_then_examiner"}:
            raise LearningValidationError("only a Tutor response can be added to a handbook")
        result = interaction.get("result") or {}
        answer = str(result.get("answer") or "").strip()
        if not answer:
            raise LearningValidationError("Tutor response has no content to add")
        metadata = copy.deepcopy(handbook.get("metadata") or {})
        used = list(metadata.get("tutor_interaction_ids") or [])
        if interaction_id in used:
            return handbook
        used.append(interaction_id)
        title = _text(
            section_title
            or interaction.get("task_spec", {}).get("target_topic")
            or "Tutor 补充",
            "section_title",
            required=True,
            max_length=160,
        )
        block = (
            f"\n\n## Tutor 补充：{title}\n\n"
            f"> 来源类型：Tutor 教学解释（非独立掌握证据） · "
            f"interaction `{interaction_id}` · {now_iso()}\n\n"
            f"{answer}\n"
        )
        metadata.update({
            "revision_reason": "ADD_TUTOR_RESPONSE",
            "tutor_interaction_ids": used,
        })
        return self.workspace.create_handbook_version(
            handbook_id,
            markdown=f"{handbook.get('markdown', '').rstrip()}{block}",
            metadata=metadata,
        )

    def revise_section(
        self,
        handbook_id: str,
        *,
        heading: str,
        replacement_markdown: str,
        revision_reason: str,
    ) -> dict:
        handbook = self.workspace.get_handbook(handbook_id)
        markdown = str(handbook.get("markdown") or "")
        start, end, original = _heading_block(markdown, heading)
        replacement = str(replacement_markdown or "").strip()
        if not replacement:
            raise LearningValidationError("replacement section is required")
        if not replacement.lstrip().startswith("#"):
            replacement = f"{original.splitlines()[0]}\n\n{replacement}"
        new_markdown = f"{markdown[:start].rstrip()}\n\n{replacement}\n\n{markdown[end:].lstrip()}"
        metadata = copy.deepcopy(handbook.get("metadata") or {})
        metadata.update({
            "revision_reason": _text(
                revision_reason, "revision_reason", required=True, max_length=300
            ),
            "revised_section_heading": heading,
        })
        return self.workspace.create_handbook_version(
            handbook_id,
            markdown=new_markdown,
            metadata=metadata,
        )

    def compare_handbooks(self, left_id: str, right_id: str) -> dict:
        left = self.workspace.get_handbook(left_id)
        right = self.workspace.get_handbook(right_id)
        left_markdown = str(left.get("markdown") or "")
        right_markdown = str(right.get("markdown") or "")
        headings = lambda text: re.findall(r"(?m)^(#{1,6}\s+.+?)\s*$", text)
        left_headings = headings(left_markdown)
        right_headings = headings(right_markdown)
        return {
            "left": {
                "id": left_id,
                "title": left.get("title", ""),
                "version": left.get("version"),
                "chars": len(left_markdown),
            },
            "right": {
                "id": right_id,
                "title": right.get("title", ""),
                "version": right.get("version"),
                "chars": len(right_markdown),
            },
            "same_family": (
                left.get("family_id") or left.get("id")
            ) == (right.get("family_id") or right.get("id")),
            "headings_added": [row for row in right_headings if row not in left_headings],
            "headings_removed": [row for row in left_headings if row not in right_headings],
            "char_delta": len(right_markdown) - len(left_markdown),
        }

    def recommend(self, unit_id: str) -> dict:
        state = self.storage.load()
        unit = find_by_id(state.get("units", []), unit_id)
        if not unit:
            raise LearningNotFound("Learning unit not found")
        project = find_by_id(state.get("projects", []), unit.get("project_id"))
        activities = sorted(
            (
                row for row in state.get("activities", [])
                if row.get("project_id") == unit.get("project_id")
                and (row.get("unit_id") == unit_id or not row.get("unit_id"))
            ),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )
        evidence = [
            row for row in state.get("evidence", [])
            if row.get("unit_id") == unit_id
        ]
        unsettled = [
            topic for row in activities[:5]
            for topic in (row.get("unresolved_topics") or [])
        ]
        examiner = [
            row for row in activities[:6]
            if row.get("activity_type") == "ASSESSMENT"
        ]
        dependent = next(
            (
                row for row in state.get("units", [])
                if unit_id in (row.get("prerequisite_unit_refs") or [])
                and row.get("project_id") == unit.get("project_id")
            ),
            None,
        )
        evidence_refs = [f"uos:learning-evidence:{row['id']}" for row in evidence[-5:]]
        activity_refs = [f"uos:learning-activity:{row['id']}" for row in activities[:5]]
        trigger_refs = evidence_refs + activity_refs

        if not evidence and not activities:
            kind = "BASELINE_DIAGNOSTIC"
            issue = "当前单元尚无真实学习证据"
            action = "先完成一个短基线任务，再决定教学深度"
            rationale = "没有 Evidence 时不能假设已掌握或完全不会"
            effect = "获得可用于排序和改路径的第一条真实证据"
            target_kind = "CURRENT_UNIT"
            target_id = unit_id
        elif unsettled:
            kind = "TARGETED_REMEDIATION"
            issue = f"近期未解决问题：{unsettled[0]}"
            action = f"做一个小练习澄清 {unsettled[0]}"
            rationale = "近期活动明确把该主题标为未解决，且比整套重学更聚焦"
            effect = "用可检查输出替换模糊的“还不懂”"
            target_kind = "MICRO_PRACTICE"
            target_id = unit_id
        elif examiner and examiner[0].get("feedback_status") == "FAILED":
            kind = "RETRY_ASSESSMENT_FEEDBACK"
            issue = "最近一次独立评估反馈失败"
            action = "重试同一评估操作，不新增答案或 Evidence"
            rationale = "答案已经保存，失败发生在反馈生成阶段"
            effect = "保留原始答案并获得可追溯反馈"
            target_kind = "ASSESSMENT_FEEDBACK"
            target_id = examiner[0]["id"]
        elif evidence and dependent:
            kind = "ADVANCE_TO_DEPENDENT_UNIT"
            issue = "当前单元已有证据，且存在依赖它的后续单元"
            action = f"完成一次延迟回忆检查，然后进入「{dependent.get('title')}」"
            rationale = "已有证据支持前进，但一次性回答不足以证明长期保持"
            effect = "避免重复讲解，同时检查迁移与保持"
            target_kind = "UNIT"
            target_id = dependent["id"]
        else:
            kind = "DELAYED_RETRIEVAL_CHECK"
            issue = "当前单元已有学习记录"
            action = "24 小时后不看笔记做一次短回忆"
            rationale = "间隔提取比连续重复阅读更能检验保持"
            effect = "形成保持检查证据，而不是再次阅读计数器"
            target_kind = "CURRENT_UNIT"
            target_id = unit_id

        proposal = {
            "id": _stable_id(
                "lad",
                f"{unit_id}|{kind}|{target_id}|{trigger_refs}",
            ),
            "schema": "uos.learning.adaptation.v1",
            "project_id": unit.get("project_id"),
            "unit_id": unit_id,
            "kind": kind,
            "triggering_evidence_refs": trigger_refs,
            "detected_issue_or_capability": issue,
            "proposed_action": action,
            "rationale": rationale,
            "expected_effect": effect,
            "target_kind": target_kind,
            "target_id": target_id,
            "requires_user_approval": True,
            "decision": "PROPOSED",
            "created_at": now_iso(),
            "project_title": (project or {}).get("title", ""),
            "unit_title": unit.get("title", ""),
        }
        accepted = next(
            (
                row for row in state.get("learning_adaptations", [])
                if row.get("id") == proposal["id"]
                and row.get("decision") in {"ACCEPTED", "REJECTED"}
            ),
            None,
        )
        return copy.deepcopy(accepted) if accepted else proposal

    def decide(self, proposal: dict, decision: str) -> dict:
        value = str(decision or "").upper()
        if value not in {"ACCEPTED", "REJECTED"}:
            raise LearningValidationError("decision must be ACCEPTED or REJECTED")
        proposal_id = _text(proposal.get("id"), "proposal.id", required=True)

        def mutate(state):
            existing = find_by_id(state.get("learning_adaptations", []), proposal_id)
            if existing:
                existing["decision"] = value
                existing["decided_at"] = now_iso()
                return copy.deepcopy(existing)
            row = copy.deepcopy(proposal)
            row["decision"] = value
            row["decided_at"] = now_iso()
            state["learning_adaptations"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.adaptation.decided",
                "project_id": row.get("project_id", ""),
                "unit_id": row.get("unit_id", ""),
                "payload": {
                    "adaptation_id": row.get("id"),
                    "decision": row.get("decision"),
                    "kind": row.get("kind"),
                },
            },
        )
        return result
