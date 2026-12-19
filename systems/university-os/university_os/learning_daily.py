"""Daily-use Learning capture and workflow operations.

The parser is deterministic and local. It preserves the user's original text,
infers only explicit facts (such as a stated duration), and never awards formal
VERIFIED or RETAINED mastery.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime

from .learning import (
    ACTIVITY_TYPES,
    MASTERY_ORDER,
    UNIT_WORKFLOW_STATES,
    LearningConflict,
    LearningNotFound,
    LearningValidationError,
    _refs,
    _text,
    find_by_id,
)
from .store import now_iso, uid


def _clauses(text: str) -> list[str]:
    return [
        part.strip(" \t\r\n，,。；;：:")
        for part in re.split(r"[\n，,。；;]+", text)
        if part.strip(" \t\r\n，,。；;：:")
    ]


def _tokens(text: str) -> set[str]:
    value = str(text or "").lower()
    latin = re.findall(r"[a-z][a-z0-9_+#.-]{1,}", value)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", value)
    cjk = {
        run[index:index + 2]
        for run in cjk_runs
        for index in range(max(0, len(run) - 1))
    }
    return set(latin + list(cjk))


def _unique(values) -> list[str]:
    result = []
    for value in values:
        item = str(value or "").strip(" \t\r\n，,。；;：:")
        if item and item not in result:
            result.append(item)
    return result


def _extract_duration(text: str):
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*(分钟|分|minutes?|mins?|小时|hours?|hrs?)",
        text,
        flags=re.I,
    )
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    minutes = round(value * 60) if unit.startswith(("小时", "hour", "hr")) else round(value)
    if minutes < 0 or minutes > 1440:
        return None
    return max(1, minutes)


def _clean_clause(value: str) -> str:
    return re.sub(
        r"^(?:但是|但|而且|不过|同时|然后|并且|还|又)\s*",
        "",
        re.sub(r"\s*\d+(?:\.\d+)?\s*(?:分钟|分|小时)\s*", " ", value).strip(
            " \t\r\n，,。；;：:"
        ),
    )


def _extract_clauses(text: str):
    understood = []
    unresolved = []
    practice = []
    topics = []
    for clause in _clauses(text):
        understood_match = re.search(
            r"(?:已经能解释|能解释|通过了测试|测试通过|已经理解|理解了|学会了|掌握了|搞懂了|明白了)"
            r"\s*(.+)",
            clause,
        )
        if understood_match:
            understood.append(_clean_clause(understood_match.group(1)))
        else:
            reverse_understood = re.search(
                r"(.+?)(?:已经能解释|能解释|通过了测试|测试通过|已经理解|理解了|学会了|掌握了|搞懂了|明白了)$",
                clause,
            )
            if reverse_understood:
                understood.append(_clean_clause(reverse_understood.group(1)))

        unresolved_match = re.search(
            r"(?:还不懂|还是不懂|没理解|没有理解|不明白|不清楚|需要再复习|还需要复习|需要复习|还有问题)"
            r"\s*(.+)",
            clause,
        )
        if unresolved_match:
            unresolved.append(_clean_clause(unresolved_match.group(1)))
        else:
            reverse_unresolved = re.search(
                r"(.+?)(?:还不懂|还是不懂|没理解|没有理解|不明白|不清楚|需要再复习|还需要复习|需要复习|还有问题|还没有通过|没通过|存在疑问)$",
                clause,
            )
            if reverse_unresolved:
                unresolved.append(_clean_clause(reverse_unresolved.group(1)))

        topic_match = re.search(
            r"(?:看完了|读完|阅读了|学习了|学了|复习了|做了几道题(?:关于)?|写了|实现了|调试了|试了一下|完成了)"
            r"\s*(.+)",
            clause,
        )
        if topic_match:
            topics.append(_clean_clause(topic_match.group(1)))
        if re.search(
            r"看完了|读完|阅读了|学习了|学了|复习了|做了几道题|写了|实现了|调试了|试了一下|完成|跑通|提交|练习",
            clause,
        ):
            practice.append(_clean_clause(clause))
    return (
        _unique(understood),
        _unique(unresolved),
        _unique(practice),
        _unique(topics),
    )


def _activity_type(text: str, practice: list[str]) -> str:
    if re.search(r"测验|考试|测试|诊断|评估|通过了测试", text):
        return "ASSESSMENT"
    if re.search(r"复习|回顾|再看", text):
        return "REVIEW"
    if re.search(r"任务|课程项目|项目输出", text) and practice:
        return "PROJECT"
    if practice:
        return "PRACTICE"
    if re.search(r"读|看|学习|阅读|lecture|paper", text, flags=re.I):
        return "READ"
    return "OTHER"


class LearningDailyService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.storage = workspace.storage

    def _contexts(self, state):
        profiles = {row["id"]: row for row in state.get("course_profiles", [])}
        offerings = {
            row["project_id"]: row for row in state.get("course_offerings", [])
        }
        domains = {
            row["project_id"]: row for row in state.get("learning_domains", [])
        }
        rows = []
        for project in state["projects"]:
            units = sorted(
                (
                    row for row in state["units"]
                    if row.get("project_id") == project["id"]
                ),
                key=lambda row: (row.get("position", 0), row.get("created_at", "")),
            )
            offering = offerings.get(project["id"])
            profile = profiles.get(offering["profile_id"]) if offering else None
            domain = domains.get(project["id"])
            context_text = " ".join([
                project.get("title", ""),
                project.get("objective", ""),
                (profile or {}).get("code", ""),
                (profile or {}).get("canonical_name", ""),
                " ".join((profile or {}).get("knowledge_topics", [])),
                (domain or {}).get("title", ""),
                (domain or {}).get("current_focus", ""),
                " ".join((domain or {}).get("knowledge_topics", [])),
            ])
            rows.append({
                "project": project,
                "units": units,
                "context_text": context_text,
            })
        return rows

    def _match(self, state, text: str, project_id: str = "", unit_id: str = ""):
        unit = find_by_id(state["units"], unit_id) if unit_id else None
        if unit:
            project = find_by_id(state["projects"], unit["project_id"])
            if not project:
                raise LearningValidationError("unit references a missing project")
            return project, unit, [{
                "project_id": project["id"],
                "project_title": project["title"],
                "unit_id": unit["id"],
                "unit_title": unit["title"],
                "score": 100,
            }]
        project = find_by_id(state["projects"], project_id) if project_id else None
        if project:
            units = [
                row for row in state["units"] if row["project_id"] == project["id"]
            ]
            current = next(
                (
                    row for row in units
                    if row.get("workflow_state") in {"IN_PROGRESS", "NEEDS_REVIEW"}
                ),
                units[0] if units else None,
            )
            return project, current, [{
                "project_id": project["id"],
                "project_title": project["title"],
                "unit_id": (current or {}).get("id", ""),
                "unit_title": (current or {}).get("title", ""),
                "score": 100,
            }]

        text_tokens = _tokens(text)
        scored = []
        for context in self._contexts(state):
            project = context["project"]
            if not project.get("portfolio_visible", True):
                continue
            score = 0
            for unit in context["units"]:
                combined = " ".join([
                    context["context_text"],
                    unit.get("title", ""),
                    unit.get("objective", ""),
                    " ".join(unit.get("materials") or []),
                ])
                score = max(score, len(text_tokens & _tokens(combined)))
                code = ""
                for offering in state.get("course_offerings", []):
                    if offering.get("project_id") == project["id"]:
                        code = offering.get("course_code", "")
                        break
                if code and code.lower() in text.lower():
                    score += 8
            units = context["units"]
            current = next(
                (
                    row for row in units
                    if row.get("workflow_state") in {"IN_PROGRESS", "NEEDS_REVIEW"}
                ),
                units[0] if units else None,
            )
            scored.append({
                "project_id": project["id"],
                "project_title": project["title"],
                "unit_id": (current or {}).get("id", ""),
                "unit_title": (current or {}).get("title", ""),
                "score": score,
            })
        scored.sort(key=lambda row: row["score"], reverse=True)
        candidates = [row for row in scored[:5] if row["score"] > 0]
        if not candidates:
            return None, None, []
        best = candidates[0]
        ambiguous = (
            len(candidates) > 1
            and candidates[1]["score"] == best["score"]
        )
        selected_project = None if ambiguous else find_by_id(
            state["projects"], best["project_id"]
        )
        selected_unit = None if ambiguous else find_by_id(
            state["units"], best["unit_id"]
        )
        return selected_project, selected_unit, candidates

    def preview(self, payload: dict) -> dict:
        text = _text(
            payload.get("original_text"),
            "original_text",
            required=True,
            max_length=12000,
        )
        state = self.storage.load()
        project, unit, candidates = self._match(
            state,
            text,
            project_id=str(payload.get("project_id") or ""),
            unit_id=str(payload.get("unit_id") or ""),
        )
        duration = _extract_duration(text)
        understood, unresolved, practice, learned_topics = _extract_clauses(text)
        activity_type = _activity_type(text, practice)
        # A captured activity is complete, but the containing Unit is not.
        # Unit completion requires a separate explicit workflow action.
        workflow_state = "NEEDS_REVIEW" if unresolved else (
            "IN_PROGRESS" if project else "NOT_STARTED"
        )
        completion_intent = bool(re.search(
            r"(?:今天|本单元|这一单元|这个单元).{0,12}(?:学完|完成了|结束了)"
            r"|(?:^|[，,。；;])\s*学完了",
            text,
        ))
        next_action = (
            f"复习并澄清：{unresolved[0]}" if unresolved
            else f"检查本次输出：{practice[0]}" if practice
            else (
                f"继续推进：{(unit or {}).get('title', '当前学习单元')}"
            )
        )
        inferred = ["duration_minutes"] if duration is not None else []
        if project:
            inferred.append("project")
        if unit:
            inferred.append("unit")
        if understood:
            inferred.append("understood_topics")
        if unresolved:
            inferred.append("unresolved_topics")
        if practice:
            inferred.append("practice_output")
        if completion_intent:
            inferred.append("completion_intent")
        inferred.extend(["activity_type", "workflow_state", "next_action"])
        return {
            "schema": "uos.learning.activity-draft.v1",
            "original_text": text,
            "summary": text[:180],
            "project_id": (project or {}).get("id", ""),
            "project_title": (project or {}).get("title", ""),
            "unit_id": (unit or {}).get("id", ""),
            "unit_title": (unit or {}).get("title", ""),
            "classification_state": "CLASSIFIED" if project and unit else "INBOX",
            "activity_type": activity_type,
            "activity_status": "COMPLETED",
            "workflow_state": workflow_state,
            "duration_minutes": duration,
            "started_at": None,
            "ended_at": None,
            "topics_covered": _unique(learned_topics + understood + unresolved),
            "understood_topics": understood,
            "unresolved_topics": unresolved,
            "practice_output": practice[0] if practice else "",
            "completion_intent": completion_intent,
            "proposed_next_action": next_action,
            "inferred_fields": inferred,
            "requires_selection": not bool(project and unit),
            "can_save": True,
            "candidates": candidates,
            "confirmation_state": "DRAFT",
        }

    def save(self, payload: dict) -> dict:
        draft = self.preview(payload)
        project_id = str(payload.get("project_id") or draft["project_id"])
        unit_id = str(payload.get("unit_id") or draft["unit_id"])
        activity_type = str(payload.get("activity_type") or draft["activity_type"]).upper()
        workflow_state = str(
            payload.get("workflow_state") or draft["workflow_state"]
        ).upper()
        if activity_type not in ACTIVITY_TYPES:
            raise LearningValidationError("invalid activity_type")
        if workflow_state not in UNIT_WORKFLOW_STATES:
            raise LearningValidationError("invalid workflow_state")
        duration = payload.get("duration_minutes", draft["duration_minutes"])
        if duration is not None:
            duration = int(duration)
            if duration < 0 or duration > 1440:
                raise LearningValidationError("duration_minutes must be 0-1440")
        understood = _refs(
            payload.get("understood_topics") or draft["understood_topics"],
            "understood_topics",
        )
        unresolved = _refs(
            payload.get("unresolved_topics") or draft["unresolved_topics"],
            "unresolved_topics",
        )
        topics = _refs(
            payload.get("topics_covered") or draft["topics_covered"],
            "topics_covered",
        )
        practice_output = _text(
            payload.get("practice_output") or draft["practice_output"],
            "practice_output",
            max_length=50000,
        )
        next_action = _text(
            payload.get("proposed_next_action") or draft["proposed_next_action"],
            "proposed_next_action",
            max_length=500,
        )
        explicit_capture_id = str(
            payload.get("capture_id") or payload.get("idempotency_key") or ""
        ).strip()
        if explicit_capture_id and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,159}", explicit_capture_id):
            raise LearningValidationError("capture_id must be 8-160 stable characters")
        request_fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "original_text": draft["original_text"],
                    "project_id": project_id,
                    "unit_id": unit_id,
                    "activity_type": activity_type,
                    "workflow_state": workflow_state,
                    "duration_minutes": duration,
                    "topics_covered": topics,
                    "understood_topics": understood,
                    "unresolved_topics": unresolved,
                    "practice_output": practice_output,
                    "proposed_next_action": next_action,
                    "started_at": payload.get("started_at"),
                    "ended_at": payload.get("ended_at"),
                    "surface": payload.get("surface")
                    or (payload.get("source_context") or {}).get("surface")
                    or "",
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        capture_id = explicit_capture_id or f"cap_{request_fingerprint[:32]}"

        def mutate(state):
            existing = next(
                (
                    row
                    for row in state.get("activities", [])
                    if row.get("capture_id") == capture_id
                ),
                None,
            )
            if existing:
                if existing.get("capture_request_sha256") != request_fingerprint:
                    raise LearningConflict(
                        "capture_id was already confirmed with a different payload"
                    )
                replay = copy.deepcopy(existing)
                replay["idempotent_replay"] = True
                return replay
            timestamp = now_iso()
            selected_project_id = project_id
            selected_unit_id = unit_id
            project = find_by_id(state["projects"], selected_project_id) if selected_project_id else None
            unit = find_by_id(state["units"], selected_unit_id) if selected_unit_id else None
            if bool(selected_project_id) != bool(project):
                raise LearningValidationError("selected project does not exist")
            if bool(selected_unit_id) != bool(unit):
                raise LearningValidationError("selected unit does not exist")
            if project and (not unit or unit.get("project_id") != selected_project_id):
                raise LearningValidationError("a valid unit in the selected project is required")
            if unit and not project:
                project = find_by_id(state["projects"], unit.get("project_id"))
                selected_project_id = project["id"] if project else ""
            classification_state = "CLASSIFIED" if project and unit else "INBOX"
            if classification_state == "INBOX":
                activity = {
                    "id": uid("lact"),
                    "schema": "uos.learning.activity.v1",
                    "capture_id": capture_id,
                    "capture_request_sha256": request_fingerprint,
                    "original_text": draft["original_text"],
                    "summary": draft["summary"],
                    "project_id": "",
                    "unit_id": "",
                    "activity_type": activity_type,
                    "activity_status": "COMPLETED",
                    "classification_state": "INBOX",
                    "workflow_state": "NOT_STARTED",
                    "duration_minutes": duration,
                    "started_at": payload.get("started_at"),
                    "ended_at": payload.get("ended_at"),
                    "topics_covered": topics,
                    "understood_topics": understood,
                    "unresolved_topics": unresolved,
                    "practice_output": practice_output,
                    "completion_intent": bool(
                        payload.get("completion_intent", draft.get("completion_intent"))
                    ),
                    "session_id": "",
                    "evidence_id": "",
                    "proposed_next_action": next_action,
                    "inferred_fields": _refs(
                        payload.get("inferred_fields") or draft["inferred_fields"],
                        "inferred_fields",
                    ),
                    "source_context": {
                        "surface": _text(
                            payload.get("surface")
                            or (payload.get("source_context") or {}).get("surface"),
                            "surface",
                            max_length=80,
                        ),
                        "project_id": "",
                        "unit_id": "",
                    },
                    "confirmation_state": "CONFIRMED",
                    "unit_state_before": {
                        "status": "NOT_APPLICABLE",
                        "workflow_state": "NOT_STARTED",
                        "mastery": "UNKNOWN",
                    },
                    "revision_history": [],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                state["activities"].append(activity)
                return copy.deepcopy(activity)

            # Quick Capture records activity, not Unit completion.
            effective_workflow = (
                "NEEDS_REVIEW" if workflow_state == "NEEDS_REVIEW" else "IN_PROGRESS"
            )
            session = {
                "id": uid("ls"),
                "schema": "uos.learning.study-session.g1a.v1",
                "project_id": selected_project_id,
                "unit_id": selected_unit_id,
                "status": "COMPLETED",
                "started_at": timestamp,
                "completed_at": timestamp,
                "ended_at": timestamp,
                "duration_seconds": (duration or 0) * 60 if duration is not None else None,
                "duration_minutes": duration,
                "notes": draft["original_text"],
                "source": "QUICK_CAPTURE",
            }
            assessment = "UNDERSTOOD" if understood else (
                "FAMILIAR" if practice_output or activity_type in {"PRACTICE", "PROJECT"} else "READ"
            )
            evidence = {
                "id": uid("lev"),
                "schema": "uos.learning.evidence.g1a.v1",
                "project_id": selected_project_id,
                "unit_id": selected_unit_id,
                "session_id": session["id"],
                "raw_answer": practice_output or draft["original_text"],
                "notes": draft["original_text"] if practice_output else "",
                "self_assessment": assessment,
                "mastery_effect": "UNDERSTOOD" if understood else "EMERGING",
                "status": "RESPONSE_RECORDED",
                "created_at": timestamp,
                "source": "QUICK_CAPTURE",
            }
            before = {
                "status": unit.get("status", "PLANNED"),
                "workflow_state": unit.get("workflow_state", "NOT_STARTED"),
                "mastery": unit.get("mastery", "UNKNOWN"),
            }
            if effective_workflow == "NEEDS_REVIEW":
                unit["status"] = "NEEDS_REVIEW"
            else:
                unit["status"] = "STUDYING"
            unit["workflow_state"] = effective_workflow
            if understood and MASTERY_ORDER["UNDERSTOOD"] > MASTERY_ORDER.get(
                unit.get("mastery", "UNKNOWN"), 0
            ):
                unit["mastery"] = "UNDERSTOOD"
            elif unit.get("mastery") == "UNKNOWN":
                unit["mastery"] = "EMERGING"
            unit["updated_at"] = timestamp
            project["updated_at"] = timestamp
            state["sessions"].append(session)
            state["evidence"].append(evidence)
            activity = {
                "id": uid("lact"),
                "schema": "uos.learning.activity.v1",
                "capture_id": capture_id,
                "capture_request_sha256": request_fingerprint,
                "original_text": draft["original_text"],
                "summary": draft["summary"],
                "project_id": selected_project_id,
                "unit_id": selected_unit_id,
                "activity_type": activity_type,
                "activity_status": "COMPLETED",
                "classification_state": "CLASSIFIED",
                "workflow_state": effective_workflow,
                "duration_minutes": duration,
                "started_at": payload.get("started_at"),
                "ended_at": payload.get("ended_at"),
                "topics_covered": topics,
                "understood_topics": understood,
                "unresolved_topics": unresolved,
                "practice_output": practice_output,
                "completion_intent": bool(
                    payload.get("completion_intent", draft.get("completion_intent"))
                ),
                "session_id": session["id"],
                "evidence_id": evidence["id"],
                "proposed_next_action": next_action,
                "inferred_fields": _refs(
                    payload.get("inferred_fields") or draft["inferred_fields"],
                    "inferred_fields",
                ),
                "source_context": {
                    "surface": _text(
                        payload.get("surface")
                        or (payload.get("source_context") or {}).get("surface"),
                        "surface",
                        max_length=80,
                    ),
                    "project_id": selected_project_id,
                    "unit_id": selected_unit_id,
                },
                "confirmation_state": "CONFIRMED",
                "unit_state_before": before,
                "revision_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["activities"].append(activity)
            return copy.deepcopy(activity)

        result, _ = self.storage.mutate(
            mutate,
            lambda activity, _state: {
                "event_type": (
                    "learning.activity.idempotent_replay"
                    if activity.get("idempotent_replay")
                    else "learning.activity.captured"
                ),
                "project_id": activity["project_id"],
                "unit_id": activity["unit_id"],
                "activity_id": activity["id"],
                "evidence_id": activity["evidence_id"],
                "payload": {
                    "capture_id": activity["capture_id"],
                    "operation": (
                        "idempotent_replay"
                        if activity.get("idempotent_replay")
                        else "first_confirmation"
                    ),
                    "activity_type": activity["activity_type"],
                    "workflow_state": activity["workflow_state"],
                    "duration_minutes": activity["duration_minutes"],
                },
            },
        )
        return self._enrich(result)

    def _enrich(self, activity: dict) -> dict:
        state = self.storage.load()
        project = find_by_id(state["projects"], activity.get("project_id", ""))
        unit = find_by_id(state["units"], activity.get("unit_id", ""))
        return {
            **copy.deepcopy(activity),
            "classification_state": activity.get(
                "classification_state",
                "CLASSIFIED" if project and unit else "INBOX",
            ),
            "project_title": (project or {}).get(
                "title", "待归类学习记录" if not project else ""
            ),
            "unit_title": (unit or {}).get("title", ""),
            "available_units": [
                {"id": row["id"], "title": row["title"]}
                for row in state["units"]
                if row.get("project_id") == activity.get("project_id")
            ],
        }

    def get_activity(self, activity_id: str) -> dict:
        activity = find_by_id(self.storage.load().get("activities", []), activity_id)
        if not activity:
            raise LearningNotFound("Learning activity not found")
        return self._enrich(activity)

    def list_activities(self, *, limit: int = 30) -> list[dict]:
        rows = sorted(
            self.storage.load().get("activities", []),
            key=lambda row: row.get("created_at", ""),
            reverse=True,
        )
        return [self._enrich(row) for row in rows[:max(1, min(100, int(limit)))]]

    def update_activity(self, activity_id: str, patch: dict) -> dict:
        allowed = {
            "project_id", "unit_id", "activity_type", "workflow_state",
            "duration_minutes", "topics_covered", "understood_topics",
            "unresolved_topics", "practice_output", "proposed_next_action",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise LearningValidationError(
                f"unknown activity fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            activity = find_by_id(state["activities"], activity_id)
            if not activity:
                raise LearningNotFound("Learning activity not found")
            before = copy.deepcopy(activity)
            if "project_id" in patch or "unit_id" in patch:
                project_id = str(
                    patch.get("project_id", activity.get("project_id")) or ""
                )
                unit_id = str(patch.get("unit_id", activity.get("unit_id")) or "")
                if not project_id and not unit_id:
                    activity["project_id"] = ""
                    activity["unit_id"] = ""
                    activity["classification_state"] = "INBOX"
                else:
                    project = find_by_id(state["projects"], project_id)
                    unit = find_by_id(state["units"], unit_id)
                    if not project or not unit or unit.get("project_id") != project_id:
                        raise LearningValidationError("project/unit correction is inconsistent")
                    was_inbox = (
                        activity.get("classification_state") == "INBOX"
                        or not activity.get("project_id")
                        or not activity.get("unit_id")
                    )
                    activity["project_id"] = project_id
                    activity["unit_id"] = unit_id
                    activity["classification_state"] = "CLASSIFIED"
                    if was_inbox and not activity.get("session_id"):
                        timestamp = activity.get("created_at") or now_iso()
                        session = {
                            "id": uid("ls"),
                            "schema": "uos.learning.study-session.g1a.v1",
                            "project_id": project_id,
                            "unit_id": unit_id,
                            "status": "COMPLETED",
                            "started_at": timestamp,
                            "completed_at": timestamp,
                            "ended_at": timestamp,
                            "duration_seconds": (
                                (activity.get("duration_minutes") or 0) * 60
                                if activity.get("duration_minutes") is not None
                                else None
                            ),
                            "duration_minutes": activity.get("duration_minutes"),
                            "notes": activity.get("original_text", ""),
                            "source": "INBOX_CLASSIFICATION",
                        }
                        assessment = (
                            "UNDERSTOOD"
                            if activity.get("understood_topics")
                            else "FAMILIAR"
                            if activity.get("practice_output")
                            else "READ"
                        )
                        evidence = {
                            "id": uid("lev"),
                            "schema": "uos.learning.evidence.g1a.v1",
                            "project_id": project_id,
                            "unit_id": unit_id,
                            "session_id": session["id"],
                            "raw_answer": activity.get("practice_output")
                            or activity.get("original_text", ""),
                            "notes": activity.get("original_text", "")
                            if activity.get("practice_output") else "",
                            "self_assessment": assessment,
                            "mastery_effect": (
                                "UNDERSTOOD" if assessment == "UNDERSTOOD" else "EMERGING"
                            ),
                            "status": "RESPONSE_RECORDED",
                            "created_at": timestamp,
                            "source": "INBOX_CLASSIFICATION",
                        }
                        state["sessions"].append(session)
                        state["evidence"].append(evidence)
                        activity["session_id"] = session["id"]
                        activity["evidence_id"] = evidence["id"]
                        if activity.get("workflow_state") == "NOT_STARTED":
                            activity["workflow_state"] = "IN_PROGRESS"
                        if unit.get("workflow_state") == "NOT_STARTED":
                            unit["workflow_state"] = "IN_PROGRESS"
                            unit["status"] = "STUDYING"
                        if (
                            assessment == "UNDERSTOOD"
                            and MASTERY_ORDER["UNDERSTOOD"]
                            > MASTERY_ORDER.get(unit.get("mastery", "UNKNOWN"), 0)
                        ):
                            unit["mastery"] = "UNDERSTOOD"
                        unit["updated_at"] = now_iso()
            if "activity_type" in patch:
                value = str(patch["activity_type"]).upper()
                if value not in ACTIVITY_TYPES:
                    raise LearningValidationError("invalid activity_type")
                activity["activity_type"] = value
            if "workflow_state" in patch:
                value = str(patch["workflow_state"]).upper()
                if value not in UNIT_WORKFLOW_STATES:
                    raise LearningValidationError("invalid workflow_state")
                activity["workflow_state"] = value
                unit = find_by_id(state["units"], activity["unit_id"])
                if unit:
                    unit["workflow_state"] = value
                    if value == "NEEDS_REVIEW":
                        unit["status"] = "NEEDS_REVIEW"
                    elif value == "COMPLETED":
                        unit["status"] = "PRACTICING"
                    elif value == "IN_PROGRESS":
                        unit["status"] = "STUDYING"
                    unit["updated_at"] = now_iso()
            if "duration_minutes" in patch:
                value = patch["duration_minutes"]
                if value is not None:
                    value = int(value)
                    if value < 0 or value > 1440:
                        raise LearningValidationError("duration_minutes must be 0-1440")
                activity["duration_minutes"] = value
            for field in ("topics_covered", "understood_topics", "unresolved_topics"):
                if field in patch:
                    activity[field] = _refs(patch[field], field)
            for field in ("practice_output", "proposed_next_action"):
                if field in patch:
                    activity[field] = _text(patch[field], field, max_length=50000)
            activity["revision_history"].append({
                "at": now_iso(),
                "action": "EDIT",
                "fields": sorted(patch),
                "before": before,
            })
            activity["updated_at"] = now_iso()
            return copy.deepcopy(activity)

        result, _ = self.storage.mutate(
            mutate,
            lambda activity, _state: {
                "event_type": "learning.activity.updated",
                "project_id": activity["project_id"],
                "unit_id": activity["unit_id"],
                "activity_id": activity_id,
                "payload": {"fields": sorted(patch)},
            },
        )
        return self._enrich(result)

    def undo_status(self, activity_id: str) -> dict:
        def mutate(state):
            activity = find_by_id(state["activities"], activity_id)
            if not activity:
                raise LearningNotFound("Learning activity not found")
            unit = find_by_id(state["units"], activity["unit_id"])
            if not unit:
                raise LearningNotFound("Learning unit not found")
            before = activity.get("unit_state_before") or {}
            unit["status"] = before.get("status", "PLANNED")
            unit["workflow_state"] = before.get("workflow_state", "NOT_STARTED")
            unit["mastery"] = before.get("mastery", "UNKNOWN")
            unit["updated_at"] = now_iso()
            activity["workflow_state"] = unit["workflow_state"]
            activity["revision_history"].append({
                "at": now_iso(),
                "action": "UNDO_STATUS",
                "restored": before,
            })
            activity["updated_at"] = now_iso()
            return copy.deepcopy(activity)

        result, _ = self.storage.mutate(
            mutate,
            lambda activity, _state: {
                "event_type": "learning.activity.status_undone",
                "project_id": activity["project_id"],
                "unit_id": activity["unit_id"],
                "activity_id": activity_id,
                "payload": {"workflow_state": activity["workflow_state"]},
            },
        )
        return self._enrich(result)

    def end_session(
        self,
        session_id: str,
        *,
        note: str = "",
        self_assessment: str = "READ",
    ) -> dict:
        note = _text(note, "note", max_length=50000)
        assessment = str(self_assessment or "READ").upper()
        if assessment not in {"READ", "FAMILIAR", "UNDERSTOOD"}:
            raise LearningValidationError(
                "self_assessment must be READ, FAMILIAR or UNDERSTOOD"
            )
        def mutate(state):
            target = find_by_id(state["sessions"], session_id)
            if not target:
                raise LearningNotFound("Study session not found")
            project = find_by_id(state["projects"], target["project_id"])
            unit = find_by_id(state["units"], target["unit_id"])
            if not project or not unit:
                raise LearningValidationError(
                    "study session references missing learning context"
                )
            timestamp = now_iso()
            if target.get("status") == "OPEN":
                try:
                    started = datetime.fromisoformat(
                        str(target["started_at"]).replace("Z", "+00:00")
                    )
                    ended = datetime.fromisoformat(
                        timestamp.replace("Z", "+00:00")
                    )
                    wall_clock_seconds = max(
                        0, round((ended - started).total_seconds())
                    )
                except (TypeError, ValueError):
                    wall_clock_seconds = 0
                stale_open = wall_clock_seconds > 24 * 60 * 60
                duration_seconds = 0 if stale_open else wall_clock_seconds
                target["status"] = "CANCELLED" if stale_open else "COMPLETED"
                target["completed_at"] = timestamp
                target["ended_at"] = timestamp
                target["duration_seconds"] = duration_seconds
                target["duration_minutes"] = round(duration_seconds / 60, 2)
                target["wall_clock_elapsed_seconds"] = wall_clock_seconds
                if stale_open:
                    target["interruption_reason"] = "STALE_OPEN_SESSION_EXCEEDED_24H"
            elif target.get("status") != "COMPLETED":
                raise LearningConflict("only an open study session can be ended")

            activity = None
            existing = next(
                (
                    row for row in reversed(state.get("activities", []))
                    if row.get("session_id") == session_id
                    and row.get("source_context", {}).get("surface") == "session-end"
                ),
                None,
            )
            if existing:
                activity = existing
            elif note:
                evidence = {
                    "id": uid("lev"),
                    "schema": "uos.learning.evidence.g1a.v1",
                    "project_id": target["project_id"],
                    "unit_id": target["unit_id"],
                    "session_id": session_id,
                    "raw_answer": "",
                    "notes": note,
                    "self_assessment": assessment,
                    "mastery_effect": (
                        "UNDERSTOOD" if assessment == "UNDERSTOOD" else "EMERGING"
                    ),
                    "status": "RESPONSE_RECORDED",
                    "created_at": timestamp,
                    "source": "SESSION_END",
                }
                state["evidence"].append(evidence)
                activity = {
                    "id": uid("lact"),
                    "schema": "uos.learning.activity.v1",
                    "original_text": note,
                    "summary": note[:180],
                    "project_id": target["project_id"],
                    "unit_id": target["unit_id"],
                    "activity_type": "OTHER",
                    "activity_status": "COMPLETED",
                    "classification_state": "CLASSIFIED",
                    "workflow_state": unit.get("workflow_state", "IN_PROGRESS"),
                    "duration_minutes": target.get("duration_minutes"),
                    "started_at": target.get("started_at"),
                    "ended_at": target.get("ended_at"),
                    "topics_covered": [],
                    "understood_topics": [note] if assessment == "UNDERSTOOD" else [],
                    "unresolved_topics": [],
                    "practice_output": "",
                    "completion_intent": False,
                    "session_id": session_id,
                    "evidence_id": evidence["id"],
                    "proposed_next_action": "根据这次学习记录选择下一单元或复习主题。",
                    "inferred_fields": ["duration_minutes", "session_end"],
                    "source_context": {
                        "surface": "session-end",
                        "project_id": target["project_id"],
                        "unit_id": target["unit_id"],
                    },
                    "confirmation_state": "CONFIRMED",
                    "unit_state_before": {
                        "status": unit.get("status", "PLANNED"),
                        "workflow_state": unit.get("workflow_state", "NOT_STARTED"),
                        "mastery": unit.get("mastery", "UNKNOWN"),
                    },
                    "revision_history": [],
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                state["activities"].append(activity)
            project["updated_at"] = timestamp
            if note:
                target["notes"] = note
            return {
                "session": copy.deepcopy(target),
                "activity": copy.deepcopy(activity) if activity else None,
            }

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": (
                    "learning.session.note_recorded"
                    if row["activity"] else "learning.session.ended"
                ),
                "project_id": row["session"]["project_id"],
                "unit_id": row["session"]["unit_id"],
                "session_id": row["session"]["id"],
                "activity_id": (
                    row["activity"]["id"] if row["activity"] else ""
                ),
                "evidence_id": (
                    row["activity"]["evidence_id"] if row["activity"] else ""
                ),
                "payload": {
                    "duration_seconds": row["session"].get("duration_seconds"),
                    "duration_minutes": row["session"].get("duration_minutes"),
                },
            },
        )
        return {
            **self.workspace.get_session(session_id),
            "ended_session": result["session"],
            "activity": self._enrich(result["activity"]) if result["activity"] else None,
        }

    def _find_assessment(self, state: dict, operation_id: str):
        return next(
            (
                row for row in reversed(state.get("activities", []))
                if row.get("activity_type") == "ASSESSMENT"
                and row.get("source_context", {}).get("assessment_operation_id")
                == operation_id
            ),
            None,
        )

    def start_assessment(self, payload: dict) -> dict:
        session_id = str(payload.get("session_id") or "").strip()
        if not session_id:
            raise LearningValidationError("session_id is required")
        answer = _text(
            payload.get("answer") or payload.get("original_text"),
            "answer",
            required=True,
            max_length=100000,
        )
        operation_id = _text(
            payload.get("assessment_operation_id")
            or payload.get("operation_id")
            or uid("lope"),
            "assessment_operation_id",
            required=True,
            max_length=120,
        )
        next_action = _text(
            payload.get("proposed_next_action")
            or "等待 Examiner 反馈后再决定下一步。",
            "proposed_next_action",
            max_length=500,
        )
        assessment_question = _text(
            payload.get("assessment_question") or "",
            "assessment_question",
            max_length=12000,
        )
        rubric_version = _text(
            payload.get("rubric_version") or "learning-assessment.rubric.v1",
            "rubric_version",
            max_length=120,
        )

        def mutate(state):
            existing = self._find_assessment(state, operation_id)
            if existing:
                return copy.deepcopy(existing)
            session = find_by_id(state["sessions"], session_id)
            if not session:
                raise LearningNotFound("Study session not found")
            if session.get("status") != "OPEN":
                raise LearningConflict("assessment answers require an open study session")
            project = find_by_id(state["projects"], session["project_id"])
            unit = find_by_id(state["units"], session["unit_id"])
            if not project or not unit:
                raise LearningValidationError("study session references missing learning context")
            if project.get("status") != "ACTIVE":
                raise LearningConflict("project must be ACTIVE to submit an assessment")
            timestamp = now_iso()
            evidence = {
                "id": uid("lev"),
                "schema": "uos.learning.evidence.g1a.v1",
                "project_id": project["id"],
                "unit_id": unit["id"],
                "session_id": session_id,
                "raw_answer": answer,
                "notes": "",
                "self_assessment": "READ",
                "mastery_effect": "EMERGING",
                "status": "RESPONSE_RECORDED",
                "created_at": timestamp,
                "source": "EXAMINER_ANSWER",
                "assessment_operation_id": operation_id,
            }
            state["evidence"].append(evidence)
            if unit.get("workflow_state") != "NEEDS_REVIEW":
                unit["workflow_state"] = "IN_PROGRESS"
            unit["status"] = "PRACTICING"
            unit["updated_at"] = timestamp
            project["updated_at"] = timestamp
            activity = {
                "id": uid("lact"),
                "schema": "uos.learning.activity.v1",
                "original_text": answer,
                "summary": answer[:180],
                "project_id": project["id"],
                "unit_id": unit["id"],
                "activity_type": "ASSESSMENT",
                "activity_status": "COMPLETED",
                "classification_state": "CLASSIFIED",
                "workflow_state": unit.get("workflow_state", "IN_PROGRESS"),
                "duration_minutes": None,
                "started_at": None,
                "ended_at": timestamp,
                "topics_covered": [unit.get("title", "")],
                "understood_topics": [],
                "unresolved_topics": [],
                "practice_output": answer,
                "assessment_question": assessment_question,
                "completion_intent": False,
                "session_id": session_id,
                "evidence_id": evidence["id"],
                "proposed_next_action": next_action,
                "inferred_fields": ["assessment"],
                "source_context": {
                    "surface": "study-assessment",
                    "project_id": project["id"],
                    "unit_id": unit["id"],
                    "assessment_operation_id": operation_id,
                },
                "confirmation_state": "CONFIRMED",
                "unit_state_before": {
                    "status": unit.get("status", "PLANNED"),
                    "workflow_state": unit.get("workflow_state", "NOT_STARTED"),
                    "mastery": unit.get("mastery", "UNKNOWN"),
                },
                "feedback_status": "PENDING",
                "assessment_interaction_id": "",
                "assessment_rubric_version": rubric_version,
                "assessment_evaluator_version": "examiner.v1",
                "current_feedback": "",
                "feedback_error": "",
                "feedback_versions": [],
                "revision_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["activities"].append(activity)
            return copy.deepcopy(activity)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.assessment.pending",
                "project_id": row["project_id"],
                "unit_id": row["unit_id"],
                "session_id": row["session_id"],
                "activity_id": row["id"],
                "evidence_id": row["evidence_id"],
                "payload": {"feedback_status": "PENDING"},
            },
        )
        return self._enrich(result)

    def attach_assessment_interaction(
        self,
        activity_id: str,
        interaction_id: str,
        *,
        rubric_version: str = "",
        evaluator_version: str = "",
    ) -> dict:
        def mutate(state):
            activity = find_by_id(state.get("activities", []), activity_id)
            if not activity or activity.get("activity_type") != "ASSESSMENT":
                raise LearningNotFound("Learning assessment not found")
            activity["assessment_interaction_id"] = interaction_id
            if rubric_version:
                activity["assessment_rubric_version"] = rubric_version
            if evaluator_version:
                activity["assessment_evaluator_version"] = evaluator_version
            activity["updated_at"] = now_iso()
            return copy.deepcopy(activity)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.assessment.compiled",
                "project_id": row["project_id"],
                "unit_id": row["unit_id"],
                "session_id": row["session_id"],
                "activity_id": row["id"],
                "payload": {"interaction_id": interaction_id},
            },
        )
        return self._enrich(result)

    def complete_assessment(
        self,
        activity_id: str,
        result: dict,
        *,
        rubric_version: str = "",
        evaluator_version: str = "",
    ) -> dict:
        if not isinstance(result, dict):
            raise LearningValidationError("assessment result must be an object")

        def mutate(state):
            activity = find_by_id(state.get("activities", []), activity_id)
            if not activity or activity.get("activity_type") != "ASSESSMENT":
                raise LearningNotFound("Learning assessment not found")
            answer = str(result.get("answer") or "")
            error = str(result.get("error") or "")
            succeeded = bool(answer) and result.get("status") in {"ok", "deterministic"}
            status = "COMPLETED" if succeeded else "FAILED"
            versions = activity.setdefault("feedback_versions", [])
            version = {
                "version": len(versions) + 1,
                "status": status,
                "answer": answer,
                "error": "" if succeeded else (error or "Examiner 未返回可用反馈"),
                "created_at": now_iso(),
                "interaction_id": activity.get("assessment_interaction_id", ""),
                "rubric_version": rubric_version
                or activity.get("assessment_rubric_version", ""),
                "evaluator_version": evaluator_version
                or activity.get("assessment_evaluator_version", ""),
                "agent_runtime": str(result.get("agent_runtime") or ""),
                "turn_id": str(result.get("turn_id") or ""),
            }
            versions.append(version)
            activity["feedback_status"] = status
            activity["current_feedback"] = answer
            activity["feedback_error"] = "" if succeeded else version["error"]
            activity["assessment_rubric_version"] = version["rubric_version"]
            activity["assessment_evaluator_version"] = version["evaluator_version"]
            activity["updated_at"] = version["created_at"]
            activity.setdefault("revision_history", []).append({
                "at": version["created_at"],
                "action": "ASSESSMENT_FEEDBACK",
                "version": version["version"],
                "status": status,
            })
            return copy.deepcopy(activity)

        result_row, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "learning.assessment.feedback",
                "project_id": row["project_id"],
                "unit_id": row["unit_id"],
                "session_id": row["session_id"],
                "activity_id": row["id"],
                "payload": {
                    "feedback_status": row["feedback_status"],
                    "version": len(row.get("feedback_versions") or []),
                },
            },
        )
        return self._enrich(result_row)

    def mark_unit_workflow(self, unit_id: str, workflow_state: str) -> dict:
        value = str(workflow_state or "").upper()
        if value not in UNIT_WORKFLOW_STATES:
            raise LearningValidationError("invalid workflow state")

        def mutate(state):
            unit = find_by_id(state["units"], unit_id)
            if not unit:
                raise LearningNotFound("Learning unit not found")
            project = find_by_id(state["projects"], unit["project_id"])
            if not project:
                raise LearningValidationError("unit references a missing project")
            unit["workflow_state"] = value
            if value == "NEEDS_REVIEW":
                unit["status"] = "NEEDS_REVIEW"
            elif value == "COMPLETED":
                unit["status"] = "PRACTICING"
            elif value == "IN_PROGRESS":
                unit["status"] = "STUDYING"
            unit["updated_at"] = now_iso()
            project["updated_at"] = unit["updated_at"]
            return copy.deepcopy(unit)

        result, _ = self.storage.mutate(
            mutate,
            lambda unit, _state: {
                "event_type": "learning.unit.workflow.updated",
                "project_id": unit["project_id"],
                "unit_id": unit["id"],
                "payload": {"workflow_state": unit["workflow_state"]},
            },
        )
        return result
