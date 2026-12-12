"""Staged Learning Project Auto-Builder.

Stages:
CONTEXT_READY -> MAPPER_READY -> RESOURCES_READY -> HANDBOOK_READY
-> APPROVED

Local context assembly and resource retrieval are separate from the two
meaningful model stages (Mapper blueprint, Tutor handbook). Each completed
stage is persisted so a failure can resume without duplicating prior work.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

from .learning import LearningConflict, LearningValidationError
from .learning_compiler import compile_learning_task
from .store import now_iso

BLUEPRINT_SCHEMA = "uos.learning.project_blueprint.g1b.v1"


class LearningProjectGenerationError(Exception):
    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage


class CairnCourseResourceSearch:
    """Read-only adapter over Cairn's existing course-material search."""

    def __init__(self, base_url: str = "", timeout: float = 60.0):
        resolved = base_url or os.environ.get("UOS_CAIRN_BASE_URL") or "http://127.0.0.1:3210"
        self.base_url = resolved.rstrip("/")
        self.timeout = timeout

    def search(self, query: str, *, limit: int = 6) -> list[dict]:
        query = str(query or "").strip()
        if not query:
            return []
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(
                self.base_url + "/api/course",
                timeout=min(self.timeout, 30.0),
            ) as response:
                listing = json.loads(response.read().decode("utf-8"))
        except Exception:
            listing = {}
        materials = listing.get("materials") if isinstance(listing, dict) else []
        needle = query.lower()
        metadata_matches = [
            row for row in (materials or [])
            if isinstance(row, dict) and needle in (
                f"{row.get('course', '')} {row.get('rel', '')} {row.get('file', '')}"
            ).lower()
        ][: max(1, min(limit, 20))]
        if metadata_matches:
            resources = []
            for index, hit in enumerate(metadata_matches, 1):
                filename = str(hit.get("rel") or hit.get("file") or "")
                course = str(hit.get("course") or "")
                source_ref = f"cairn:course:{course}:{filename}"
                resources.append({
                    "id": f"lres_{index}_{abs(hash(source_ref)) % 10**8}",
                    "title": filename or f"{course} course material",
                    "author_or_institution": course or "Cairn course materials",
                    "resource_type": "course_material",
                    "source_ref": source_ref,
                    "url_or_stable_ref": source_ref,
                    "publication": "",
                    "location": "filename metadata match",
                    "selected_reason": f"Matched course-material metadata query: {query}",
                    "quality": "local indexed course material",
                    "retrieved": False,
                    "inspected": False,
                    "excerpt": "",
                    "query": query,
                })
            return resources
        if isinstance(materials, list):
            # The listing succeeded, but no filename/course metadata matched. Avoid
            # an unbounded full-text rescan of every large PDF during planning.
            return []

        url = self.base_url + "/api/course/search?" + urllib.parse.urlencode({
            "q": query,
        })
        request = urllib.request.Request(url, method="GET")
        try:
            with opener.open(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise LearningProjectGenerationError(
                "RESOURCES", f"Cairn course-material search unavailable: {type(exc).__name__}"
            ) from exc
        hits = payload.get("hits") if isinstance(payload, dict) else []
        resources = []
        for index, hit in enumerate((hits or [])[: max(1, min(limit, 20))], 1):
            if not isinstance(hit, dict):
                continue
            filename = str(hit.get("rel") or hit.get("file") or "")
            course = str(hit.get("course") or "")
            segment = hit.get("segment")
            source_ref = (
                f"cairn:course:{course}:{filename}"
                f"{':segment:' + str(segment) if segment is not None else ''}"
            )
            resources.append({
                "id": f"lres_{index}_{abs(hash(source_ref)) % 10**8}",
                "title": filename or f"{course} course material",
                "author_or_institution": course or "Cairn course materials",
                "resource_type": "course_material",
                "source_ref": source_ref,
                "url_or_stable_ref": source_ref,
                "publication": "",
                "location": (
                    f"segment {segment}" if segment is not None else "matched by filename"
                ),
                "selected_reason": f"Matched course-material query: {query}",
                "quality": "local indexed course material",
                "retrieved": True,
                "excerpt": str(hit.get("excerpt") or "")[:1000],
                "query": query,
            })
        return resources


def _extract_json(text: str) -> dict:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    if start < 0:
        raise LearningProjectGenerationError("MAPPER", "Mapper did not return JSON")
    try:
        parsed, _end = json.JSONDecoder().raw_decode(raw[start:])
    except json.JSONDecodeError as exc:
        raise LearningProjectGenerationError(
            "MAPPER", "Mapper returned invalid JSON"
        ) from exc
    if not isinstance(parsed, dict):
        raise LearningProjectGenerationError("MAPPER", "Mapper JSON must be an object")
    return parsed


def _strip_markdown_fence(text: str) -> str:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:markdown|md)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    return raw.strip()


def _text_list(value, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise LearningProjectGenerationError("MAPPER", f"{field} must be an array")
    return [str(item).strip() for item in value if str(item).strip()]


def _normalize_blueprint(raw: dict) -> dict:
    title = str(raw.get("title") or "").strip()
    objective = str(raw.get("objective") or raw.get("learning_objective") or "").strip()
    if not title or not objective:
        raise LearningProjectGenerationError(
            "MAPPER", "Blueprint requires title and objective"
        )
    outcomes = _text_list(raw.get("observable_outcomes"), "observable_outcomes")
    if not outcomes:
        raise LearningProjectGenerationError(
            "MAPPER", "Blueprint requires observable outcomes"
        )
    rounds_raw = raw.get("rounds")
    if not isinstance(rounds_raw, list) or not rounds_raw:
        raise LearningProjectGenerationError("MAPPER", "Blueprint requires learning rounds")
    rounds = []
    previous_id = ""
    for index, item in enumerate(rounds_raw, 1):
        if not isinstance(item, dict):
            continue
        round_id = str(item.get("round_id") or f"round_{index}")
        prerequisite_values = _text_list(
            item.get("prerequisites") or ([previous_id] if previous_id else []),
            "round.prerequisites",
        )
        prerequisites = []
        prerequisite_notes = []
        for value in prerequisite_values:
            refs = re.findall(r"round_[0-9]+", value)
            if refs:
                prerequisites.extend(refs)
                continue
            matched = []
            value_lower = value.lower()
            for previous in rounds:
                topic_hits = [
                    topic for topic in previous.get("knowledge_topics") or []
                    if str(topic).lower() in value_lower
                ]
                if topic_hits or previous.get("round_id") in value:
                    matched.append(previous["round_id"])
            if matched:
                prerequisites.extend(matched)
            else:
                prerequisite_notes.append(value)
        rounds.append({
            "round_id": round_id,
            "title": str(item.get("title") or f"Learning round {index}").strip(),
            "reason": str(item.get("reason") or "").strip(),
            "objective": str(item.get("objective") or "").strip(),
            "knowledge_topics": _text_list(
                item.get("knowledge_topics") or item.get("topics"),
                "round.knowledge_topics",
            ),
            "prerequisites": prerequisites,
            "prerequisite_notes": prerequisite_notes,
            "practice": str(item.get("practice") or "").strip(),
            "expected_output": str(item.get("expected_output") or "").strip(),
            "exit_criteria": _text_list(item.get("exit_criteria"), "round.exit_criteria"),
            "estimated_hours": max(0.5, min(80, float(item.get("estimated_hours") or 3))),
            "resources": [],
        })
        previous_id = round_id
    if not rounds:
        raise LearningProjectGenerationError("MAPPER", "No valid learning rounds found")
    round_ids = {row["round_id"] for row in rounds}
    seen = set()
    for round_row in rounds:
        for prerequisite in round_row.get("prerequisites") or []:
            if prerequisite not in round_ids:
                raise LearningProjectGenerationError(
                    "MAPPER", f"round references missing prerequisite: {prerequisite}"
                )
            if prerequisite == round_row["round_id"]:
                raise LearningProjectGenerationError(
                    "MAPPER", "round cannot depend on itself"
                )
            if prerequisite not in seen:
                raise LearningProjectGenerationError(
                    "MAPPER", "prerequisite must appear in an earlier learning round"
                )
        seen.add(round_row["round_id"])
    baseline = raw.get("baseline_diagnosis")
    if not isinstance(baseline, dict):
        baseline = {}
    return {
        "schema": BLUEPRINT_SCHEMA,
        "title": title,
        "objective": objective,
        "why_now": str(raw.get("why_now") or "").strip(),
        "past_connections": _text_list(raw.get("past_connections"), "past_connections"),
        "present_connections": _text_list(raw.get("present_connections"), "present_connections"),
        "future_connections": _text_list(raw.get("future_connections"), "future_connections"),
        "observable_outcomes": outcomes,
        "baseline_diagnosis": {
            "demonstrated": _text_list(baseline.get("demonstrated"), "baseline.demonstrated"),
            "known_prerequisites": _text_list(
                baseline.get("known_prerequisites"), "baseline.known_prerequisites"
            ),
            "missing_or_uncertain": _text_list(
                baseline.get("missing_or_uncertain"), "baseline.missing_or_uncertain"
            ),
            "needs_diagnostic": _text_list(
                baseline.get("needs_diagnostic"), "baseline.needs_diagnostic"
            ),
            "reasons": _text_list(baseline.get("reasons"), "baseline.reasons"),
        },
        "rounds": rounds,
        "workload": {
            "estimated_hours": round(sum(row["estimated_hours"] for row in rounds), 1),
            "pace_note": str((raw.get("workload") or {}).get("pace_note") or "") if isinstance(raw.get("workload"), dict) else "",
        },
        "completion_criteria": _text_list(
            raw.get("completion_criteria"), "completion_criteria"
        ),
        "assumptions": _text_list(raw.get("assumptions"), "assumptions"),
        "unknowns": _text_list(raw.get("unknowns"), "unknowns"),
    }


def _mapper_prompt(demand: str, context: dict, constraints: dict) -> str:
    return f"""
You are the versioned Mapper role in University OS.

Build a complete learning-project blueprint from the user's demand and the bounded
UOS context below. This is a planning step, not the handbook.

Rules:
- Do not invent grades, mastery, completed units, deadlines, courses or resources.
- Every context-derived statement must follow the supplied source refs.
- Use UNKNOWN / assumptions when context is missing.
- Generate an adaptive number of coherent rounds, not a fixed template.
- Each round must be a full learning cycle with prerequisites, topics, practice,
  expected output, exit criteria and estimated hours.
- Return JSON only. No Markdown fence and no commentary.

Required JSON shape:
{{
  "title": "...",
  "objective": "...",
  "why_now": "...",
  "past_connections": ["..."],
  "present_connections": ["..."],
  "future_connections": ["..."],
  "observable_outcomes": ["..."],
  "baseline_diagnosis": {{
    "demonstrated": ["..."],
    "known_prerequisites": ["..."],
    "missing_or_uncertain": ["..."],
    "needs_diagnostic": ["..."],
    "reasons": ["..."]
  }},
  "rounds": [{{
    "round_id": "round_1",
    "title": "...",
    "reason": "...",
    "objective": "...",
    "knowledge_topics": ["..."],
    "prerequisites": [],
    "practice": "...",
    "expected_output": "...",
    "exit_criteria": ["..."],
    "estimated_hours": 4
  }}],
  "workload": {{"pace_note": "..."}},
  "completion_criteria": ["..."],
  "assumptions": ["..."],
  "unknowns": ["..."]
}}

USER DEMAND:
{demand}

OPTIONAL CONSTRAINTS:
{json.dumps(constraints, ensure_ascii=False, indent=2)}

BOUNDED UOS CONTEXT:
{json.dumps(context, ensure_ascii=False, indent=2)[:18000]}
""".strip()


def _handbook_prompt(demand: str, blueprint: dict, resources: list[dict]) -> str:
    return f"""
You are the versioned Tutor role in University OS.

Create a real lecture-style study handbook in Markdown for the project below.
It must teach the subject, not merely list headings.

Required:
- Organize by the provided learning rounds.
- Include conceptual explanations, mathematical derivations where relevant,
  worked examples, code/system examples where appropriate, common mistakes,
  exercises and review/mastery criteria.
- Use Markdown and LaTeX.
- Cite selected resources using [source: <stable-ref>] where used.
- Do not invent page numbers, chapters, URLs or source details.
- Mark unsupported or uncertain content explicitly.
- Do not claim VERIFIED or RETAINED mastery.
- Return Markdown only.

USER DEMAND:
{demand}

BLUEPRINT:
{json.dumps(blueprint, ensure_ascii=False, indent=2)[:18000]}

VERIFIED RETRIEVED RESOURCES:
{json.dumps(resources, ensure_ascii=False, indent=2)[:14000]}
""".strip()


class LearningProjectBuilder:
    def __init__(self, workspace, svc, *, resource_search=None, model_caller=None):
        self.workspace = workspace
        self.svc = svc
        self.resource_search = resource_search or CairnCourseResourceSearch()
        self.model_caller = model_caller or self._gateway_model_call

    def _gateway_model_call(self, prompt: str, *, role: str, timeout: float = 180.0) -> dict:
        from . import gateway

        result = gateway.ask(
            self.svc,
            prompt,
            compiled_prompt=prompt,
            explicit_context={"learning_context": {"stage": role}},
            relevant_context_request=role,
            intent=f"learning-project:{role}",
            timeout=timeout,
        )
        if result.get("status") != "ok":
            raise LearningProjectGenerationError(
                "MODEL", result.get("error") or "Agent Runtime unavailable"
            )
        return result

    def _related_context(self, demand: str) -> dict:
        compiled = compile_learning_task(
            self.workspace, demand, svc=self.svc, correction={
                "task_type": "CREATE_LEARNING_PROJECT",
            },
        )
        context = compiled["context_summary"]
        records = {"goals": [], "projects": [], "constraints": [], "tasks": []}
        if self.svc:
            for kind, key in (
                ("GOAL", "goals"),
                ("PROJECT", "projects"),
                ("CONSTRAINT", "constraints"),
            ):
                try:
                    rows = self.svc.ctx.by_type(kind) or []
                except Exception:  # noqa: BLE001
                    rows = []
                for row in rows[:10]:
                    records[key].append({
                        "ref": f"uos:{kind.lower()}:{row.get('id', '')}",
                        "text": str(
                            row.get("content") or row.get("text") or row.get("value") or ""
                        )[:500],
                        "status": row.get("status") or "UNKNOWN",
                    })
            try:
                tasks = self.svc.plan.open_tasks()[:12]
            except Exception:  # noqa: BLE001
                tasks = []
            for row in tasks:
                records["tasks"].append({
                    "ref": f"uos:task:{row.get('id', '')}",
                    "title": str(row.get("title") or "")[:240],
                    "due_at": row.get("due_at"),
                    "project_id": row.get("project_id"),
                })
        context["planning_records"] = records
        return context

    def _user_model(self, prompt: str, role: str) -> dict:
        timeout = max(
            30.0,
            min(300.0, float(os.environ.get("UOS_LEARNING_MODEL_TIMEOUT", "180"))),
        )
        try:
            result = self.model_caller(prompt, role=role, timeout=timeout)
        except LearningProjectGenerationError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LearningProjectGenerationError(
                "MODEL", f"{type(exc).__name__}: {exc}"
            ) from exc
        answer = result.get("answer") if isinstance(result, dict) else None
        if not answer:
            raise LearningProjectGenerationError("MODEL", "Model returned no content")
        return result

    def _stage(self, proposal_id: str, stage: str, **patch):
        proposal = self.workspace.get_project_proposal(proposal_id)
        history = list(proposal.get("stage_history") or [])
        history.append({"at": now_iso(), "stage": stage})
        return self.workspace.update_project_proposal(proposal_id, {
            "stage": stage,
            "stage_history": history,
            **patch,
        })

    def start(self, demand: str, *, constraints: dict | None = None) -> dict:
        demand = str(demand or "").strip()
        if not demand:
            raise LearningValidationError("learning demand is required")
        context = self._related_context(demand)
        constraints = constraints if isinstance(constraints, dict) else {}
        proposal = self.workspace.record_project_proposal({
            "original_demand": demand,
            "status": "DRAFT",
            "stage": "CONTEXT_READY",
            "constraints": constraints,
            "context": context,
            "assumptions": [
                "Mastery is based only on recorded Learning Evidence.",
                "Missing schedule details do not authorize calendar writes.",
            ],
            "unknowns": list(context.get("unknowns") or []),
            "errata": [],
            "stage_history": [{"at": now_iso(), "stage": "CONTEXT_READY"}],
        })
        return proposal

    def get(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        if proposal.get("handbook_id"):
            try:
                proposal["handbook"] = self.workspace.get_handbook(proposal["handbook_id"])
            except Exception:  # noqa: BLE001
                proposal["handbook"] = None
        return proposal

    def list(self, *, limit: int = 30) -> list[dict]:
        return self.workspace.project_proposals(limit=limit)

    def run_mapper(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        self.workspace.update_project_proposal(proposal_id, {
            "stage": "MAPPER_RUNNING",
            "status": "GENERATING",
            "error": "",
        })
        errors = []
        try:
            prompt = _mapper_prompt(
                proposal["original_demand"],
                proposal.get("context") or {},
                proposal.get("constraints") or {},
            )
            result = self._user_model(prompt, "mapper")
            blueprint = _normalize_blueprint(_extract_json(result["answer"]))
            history = list(proposal.get("stage_history") or [])
            history.append({"at": now_iso(), "stage": "MAPPER_READY"})
            return self.workspace.update_project_proposal(proposal_id, {
                "blueprint": blueprint,
                "stage": "MAPPER_READY",
                "status": "DRAFT",
                "mapper_run": {
                    "turn_id": result.get("turn_id"),
                    "evidence_ids": result.get("evidence_ids") or [],
                    "runtime": result.get("agent_runtime"),
                    "completed_at": now_iso(),
                },
                "stage_history": history,
                "assumptions": blueprint.get("assumptions") or [],
                "unknowns": blueprint.get("unknowns") or [],
            })
        except Exception as exc:  # noqa: BLE001
            stage = (
                exc.stage
                if isinstance(exc, LearningProjectGenerationError) and exc.stage == "MAPPER"
                else "MAPPER"
            )
            self.workspace.update_project_proposal(proposal_id, {
                "stage": f"{stage}_FAILED",
                "status": "FAILED",
                "error": str(exc),
            })
            raise

    def run_resources(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        blueprint = proposal.get("blueprint") or {}
        if not blueprint:
            raise LearningConflict("Mapper blueprint must be completed first")
        self.workspace.update_project_proposal(proposal_id, {
            "stage": "RESOURCES_RUNNING",
            "status": "GENERATING",
            "error": "",
        })
        errors = []
        try:
            keyword_source = " ".join([
                blueprint.get("title", ""),
                *[
                    topic
                    for row in blueprint.get("rounds") or []
                    for topic in row.get("knowledge_topics") or []
                ],
            ])
            candidates = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", keyword_source)
            generic = {"learning", "基础", "学习", "实现", "数学", "项目", "理解"}
            query = next((word for word in candidates if word.lower() not in generic), "")
            queries = []
            if query:
                queries.append((query, ""))
            course_codes = re.findall(
                r"\b[A-Z]{2,}[0-9]{4}[A-Z]?\b",
                str(proposal.get("original_demand") or ""),
            )
            if course_codes and course_codes[0] not in [item[0] for item in queries]:
                queries.append((course_codes[0], ""))
            queries = queries[:2]
            resources = []
            for query, round_id in queries:
                if not query:
                    continue
                try:
                    hits = self.resource_search.search(query, limit=5) or []
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{query}: {type(exc).__name__}: {exc}")
                    continue
                for hit in hits:
                    source_ref = str(
                        hit.get("source_ref") or hit.get("url_or_stable_ref") or ""
                    )
                    if not source_ref:
                        continue
                    if any(row.get("source_ref") == source_ref for row in resources):
                        continue
                    item = dict(hit)
                    resource_text = (
                        f"{item.get('title', '')} {item.get('excerpt', '')} "
                        f"{item.get('query', '')}"
                    ).lower()
                    matching_rounds = [
                        row["round_id"] for row in blueprint.get("rounds") or []
                        if any(
                            str(topic).lower() in resource_text
                            for topic in row.get("knowledge_topics") or []
                        )
                    ]
                    item["round_refs"] = matching_rounds or [
                        row["round_id"] for row in blueprint.get("rounds") or []
                    ]
                    resources.append(item)
            if errors and not resources:
                raise LearningProjectGenerationError(
                    "RESOURCES", "all course-material searches failed"
                )
            for round_row in blueprint.get("rounds") or []:
                round_row["resources"] = [
                    row.get("source_ref") for row in resources
                    if round_row["round_id"] in (row.get("round_refs") or [])
                ]
            history = list(proposal.get("stage_history") or [])
            history.append({"at": now_iso(), "stage": "RESOURCES_READY"})
            return self.workspace.update_project_proposal(proposal_id, {
                "blueprint": blueprint,
                "resources": resources,
                "resource_errors": errors,
                "stage": "RESOURCES_READY",
                "status": "DRAFT",
                "stage_history": history,
            })
        except Exception as exc:  # noqa: BLE001
            self.workspace.update_project_proposal(proposal_id, {
                "stage": "RESOURCES_FAILED",
                "status": "FAILED",
                "error": str(exc),
                "resource_errors": errors or [str(exc)],
            })
            raise

    def run_handbook(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        blueprint = proposal.get("blueprint") or {}
        if not blueprint:
            raise LearningConflict("project blueprint must be completed first")
        self.workspace.update_project_proposal(proposal_id, {
            "stage": "HANDBOOK_RUNNING",
            "status": "GENERATING",
            "error": "",
        })
        try:
            result = self._user_model(
                _handbook_prompt(
                    proposal["original_demand"],
                    blueprint,
                    proposal.get("resources") or [],
                ),
                "tutor",
            )
            markdown = _strip_markdown_fence(result["answer"])
            if len(markdown) < 800 or not re.search(r"^#\s+", markdown, re.MULTILINE):
                raise LearningProjectGenerationError(
                    "HANDBOOK", "Tutor handbook is too short or lacks a title"
                )
            handbook = self.workspace.record_handbook({
                "proposal_id": proposal_id,
                "project_id": "",
                "title": blueprint.get("title") or "Learning Handbook",
                "markdown": markdown,
                "resources": proposal.get("resources") or [],
                "metadata": {
                    "original_demand": proposal["original_demand"],
                    "blueprint_schema": blueprint.get("schema"),
                    "mapper_turn_id": (proposal.get("mapper_run") or {}).get("turn_id"),
                },
            })
            history = list(proposal.get("stage_history") or [])
            history.append({"at": now_iso(), "stage": "HANDBOOK_READY"})
            updated = self.workspace.update_project_proposal(proposal_id, {
                "handbook_id": handbook["id"],
                "handbook_markdown": markdown,
                "status": "DRAFT",
                "stage": "HANDBOOK_READY",
                "tutor_run": {
                    "turn_id": result.get("turn_id"),
                    "evidence_ids": result.get("evidence_ids") or [],
                    "runtime": result.get("agent_runtime"),
                    "completed_at": now_iso(),
                },
                "stage_history": history,
            })
            updated["handbook"] = handbook
            return updated
        except Exception as exc:  # noqa: BLE001
            stage = "HANDBOOK"
            self.workspace.update_project_proposal(proposal_id, {
                "stage": f"{stage}_FAILED",
                "status": "FAILED",
                "error": str(exc),
            })
            raise

    def run_next(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        stage = str(proposal.get("stage") or "")
        if stage == "CONTEXT_READY":
            return self.run_mapper(proposal_id)
        if stage == "MAPPER_READY":
            return self.run_resources(proposal_id)
        if stage == "RESOURCES_READY":
            return self.run_handbook(proposal_id)
        if stage in {"HANDBOOK_READY", "APPROVED"}:
            return self.get(proposal_id)
        if stage.endswith("_RUNNING"):
            raise LearningConflict("generation stage is already running")
        if stage.startswith("MAPPER"):
            return self.run_mapper(proposal_id)
        if stage.startswith("RESOURCES"):
            return self.run_resources(proposal_id)
        if stage.startswith("HANDBOOK"):
            return self.run_handbook(proposal_id)
        raise LearningConflict(f"unsupported proposal stage: {stage}")

    def revise(self, proposal_id: str, instruction: str, section: str = "") -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        blueprint = proposal.get("blueprint") or {}
        instruction = str(instruction or "").strip()
        if not instruction:
            raise LearningValidationError("revision instruction is required")
        prompt = _mapper_prompt(
            proposal["original_demand"],
            {
                **proposal.get("context", {}),
                "current_blueprint": blueprint,
                "revision_instruction": instruction,
                "revision_section": section or "whole blueprint",
            },
            proposal.get("constraints") or {},
        )
        self.workspace.update_project_proposal(proposal_id, {
            "stage": "MAPPER_RUNNING",
            "status": "GENERATING",
            "error": "",
        })
        try:
            result = self._user_model(prompt, "mapper")
            revised = _normalize_blueprint(_extract_json(result["answer"]))
        except Exception as exc:  # noqa: BLE001
            self.workspace.update_project_proposal(proposal_id, {
                "stage": "MAPPER_FAILED",
                "status": "FAILED",
                "error": str(exc),
            })
            raise
        history = list(proposal.get("revision_history") or [])
        history.append({
            "at": now_iso(),
            "instruction": instruction,
            "section": section,
            "previous_blueprint": blueprint,
        })
        stage_history = list(proposal.get("stage_history") or [])
        stage_history.append({"at": now_iso(), "stage": "MAPPER_READY_REVISED"})
        return self.workspace.update_project_proposal(proposal_id, {
            "blueprint": revised,
            "resources": [],
            "resource_errors": [],
            "status": "DRAFT",
            "stage": "MAPPER_READY",
            "revision_history": history,
            "stage_history": stage_history,
        })

    def patch(self, proposal_id: str, patch: dict) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        blueprint = dict(proposal.get("blueprint") or {})
        resources = list(proposal.get("resources") or [])
        changed_blueprint = False
        if "title" in patch:
            blueprint["title"] = str(patch["title"]).strip()
            changed_blueprint = True
        if "objective" in patch:
            blueprint["objective"] = str(patch["objective"]).strip()
            changed_blueprint = True
        if "observable_outcomes" in patch:
            blueprint["observable_outcomes"] = _text_list(
                patch["observable_outcomes"], "observable_outcomes"
            )
            changed_blueprint = True
        if "completion_criteria" in patch:
            blueprint["completion_criteria"] = _text_list(
                patch["completion_criteria"], "completion_criteria"
            )
            changed_blueprint = True
        if "pace_note" in patch:
            workload = dict(blueprint.get("workload") or {})
            workload["pace_note"] = str(patch["pace_note"])
            blueprint["workload"] = workload
            changed_blueprint = True
        if "remove_resource" in patch:
            ref = str(patch["remove_resource"])
            resources = [row for row in resources if row.get("source_ref") != ref]
        history = list(proposal.get("revision_history") or [])
        if patch:
            history.append({
                "at": now_iso(),
                "section": "manual",
                "patch": patch,
                "previous_blueprint": proposal.get("blueprint") or {},
            })
        stage = "MAPPER_READY" if changed_blueprint or patch.get("remove_resource") else proposal.get("stage")
        if patch.get("remove_resource"):
            stage = "RESOURCES_READY"
        return self.workspace.update_project_proposal(proposal_id, {
            "blueprint": blueprint,
            "resources": resources,
            "revision_history": history,
            "stage": stage,
            "status": "DRAFT",
        })

    def approve(self, proposal_id: str) -> dict:
        proposal = self.workspace.get_project_proposal(proposal_id)
        if not proposal.get("blueprint") or not proposal.get("handbook_id"):
            raise LearningConflict("blueprint and handbook must be complete before approval")
        if proposal.get("status") == "APPROVED" and proposal.get("approved_project_id"):
            return self.workspace.get_project(proposal["approved_project_id"])
        blueprint = proposal["blueprint"]
        project = self.workspace.create_project(
            title=blueprint["title"],
            objective=blueprint["objective"],
            motivation=blueprint.get("why_now") or proposal["original_demand"],
            resource_refs=[
                row.get("source_ref") for row in proposal.get("resources") or []
                if row.get("source_ref")
            ],
        )
        units = {}
        for round_row in blueprint.get("rounds") or []:
            prerequisite_refs = []
            for ref in round_row.get("prerequisites") or []:
                if ref in units:
                    prerequisite_refs.append(units[ref]["id"])
            unit = self.workspace.add_unit(
                project["id"],
                title=round_row["title"],
                objective=round_row["objective"] or blueprint["objective"],
                materials=round_row.get("resources") or [],
                practice=round_row.get("practice") or "",
                success_criteria=round_row.get("exit_criteria") or [],
                prerequisite_unit_refs=prerequisite_refs,
            )
            units[round_row["round_id"]] = unit
        state_after_units = self.workspace.state()
        if state_after_units.get("course_offerings") and state_after_units.get("learning_domains"):
            from .learning_portfolio import LearningPortfolio

            LearningPortfolio(self.workspace).associate_project(
                project["id"],
                demand=proposal["original_demand"],
                title=blueprint.get("title") or project["title"],
            )
        self.workspace.update_handbook(proposal["handbook_id"], {
            "project_id": project["id"],
            "resources": proposal.get("resources") or [],
            "metadata": {
                "original_demand": proposal["original_demand"],
                "proposal_id": proposal_id,
                "approved_at": now_iso(),
            },
        })
        history = list(proposal.get("stage_history") or [])
        history.append({"at": now_iso(), "stage": "APPROVED"})
        self.workspace.update_project_proposal(proposal_id, {
            "status": "APPROVED",
            "stage": "APPROVED",
            "approved_project_id": project["id"],
            "stage_history": history,
        })
        return self.workspace.get_project(project["id"])
