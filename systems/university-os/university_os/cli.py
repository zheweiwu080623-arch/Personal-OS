"""命令行入口：`python -m university_os <命令>`（或 `python run.py <命令>`）。

命令分组：
  基础     init / status / export / purge / selftest
  上下文   ctx add|list|confirm|stale|conflicts|delete|import
  记忆     mem add|list|get|search|confirm|archive|delete|export
  规划     goal add|list / project add|update / task add|done|list
  机会     opp add|list|show
  工具     tools list / tool run
  权限     perm pending|approve|deny
  审计     audit tail|explain
  成本     cost
  工作流   morning|evening|weekly|plan|review|decision|opportunity
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time

from . import config, cost
from .context import CONTEXT_TYPES, STATUSES, ContextItem
from .evidence.model import Evidence
from .orchestrator import Orchestrator, build_services


def _svc(args):
    return build_services(getattr(args, "data_dir", None),
                          with_adapters=not getattr(args, "offline", False))


def _learning_data_dir(args) -> pathlib.Path:
    explicit = getattr(args, "learning_data_dir", None) or getattr(args, "data_dir", None)
    if getattr(args, "dev", False) and explicit:
        raise SystemExit("learning: use either --dev or --data-dir, not both")
    if getattr(args, "dev", False):
        return config.ROOT / ".scratch" / "learning-workspace-dev"
    if explicit:
        return pathlib.Path(explicit).expanduser().resolve()
    raise SystemExit(
        "learning requires an isolated data store: pass --dev "
        "(recommended) or an explicit --data-dir"
    )


def _learning_strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _learning_api(workspace, action: str, payload: dict):
    if action == "home":
        return workspace.home()
    if action == "get_project":
        return workspace.get_project(str(payload.get("project_id") or ""))
    if action == "get_session":
        return workspace.get_session(str(payload.get("session_id") or ""))
    if action == "events":
        return workspace.events(
            project_id=str(payload.get("project_id") or ""),
            limit=int(payload.get("limit") or 50),
        )
    if action == "create_project":
        return workspace.create_project(
            title=payload.get("title", ""),
            objective=payload.get("objective", ""),
            motivation=payload.get("motivation", ""),
            resource_refs=payload.get("resource_refs") or [],
            status=payload.get("status", "ACTIVE"),
        )
    if action == "update_project":
        return workspace.update_project(
            str(payload.get("project_id") or ""),
            payload.get("patch") or {},
        )
    if action == "add_unit":
        return workspace.add_unit(
            str(payload.get("project_id") or ""),
            title=payload.get("title", ""),
            objective=payload.get("objective", ""),
            materials=payload.get("materials") or [],
            practice=payload.get("practice", ""),
            success_criteria=payload.get("success_criteria") or [],
            prerequisite_unit_refs=payload.get("prerequisite_unit_refs") or [],
        )
    if action == "update_unit":
        return workspace.update_unit(
            str(payload.get("unit_id") or ""),
            payload.get("patch") or {},
        )
    if action == "reorder_units":
        return workspace.reorder_units(
            str(payload.get("project_id") or ""),
            payload.get("ordered_unit_ids") or [],
        )
    if action == "start_session":
        return workspace.start_session(str(payload.get("unit_id") or ""))
    if action == "end_session":
        from .learning_daily import LearningDailyService

        return LearningDailyService(workspace).end_session(
            str(payload.get("session_id") or ""),
            note=payload.get("note", ""),
            self_assessment=payload.get("self_assessment", "READ"),
        )
    if action == "save_evidence":
        return workspace.save_evidence(
            str(payload.get("session_id") or ""),
            answer=payload.get("answer", ""),
            notes=payload.get("notes", ""),
            self_assessment=payload.get("self_assessment", "READ"),
        )
    raise ValueError(f"unknown learning action: {action}")


def _learning_bridge(workspace, args) -> int:
    from .learning import (
        LearningConflict,
        LearningNotFound,
        LearningPersistenceError,
        LearningValidationError,
    )

    raw = sys.stdin.buffer.read(2 * 1024 * 1024 + 1)
    base = {"schema": "uos.learning.bridge.v1"}
    if len(raw) > 2 * 1024 * 1024:
        _print({**base, "ok": False, "code": "VALIDATION_ERROR",
                "error": "learning bridge input is too large"})
        return 1
    try:
        request = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_learning_strict_object,
        )
        if not isinstance(request, dict):
            raise ValueError("learning bridge input must be an object")
        action = str(request.get("action") or "").strip()
        base["action"] = action
        payload = request.get("payload") or {}
        if not action:
            raise ValueError("learning action is required")
        if not isinstance(payload, dict):
            raise ValueError("learning payload must be an object")
        if action in {
            "compile_learning_request",
            "update_learning_task",
            "execute_learning_task",
            "get_learning_interaction",
            "list_learning_interactions",
        }:
            from .learning_compiler import LearningInteractionService

            if action == "get_learning_interaction":
                data = workspace.get_interaction(
                    str(payload.get("interaction_id") or "")
                )
            elif action == "list_learning_interactions":
                data = {
                    "items": workspace.interactions(
                        limit=int(payload.get("limit") or 30)
                    )
                }
            else:
                svc = build_services(
                    workspace.data_dir,
                    with_adapters=False,
                )
                service = LearningInteractionService(workspace, svc)
                if action == "compile_learning_request":
                    data = service.compile(
                        payload.get("message", ""),
                        project_id=str(payload.get("project_id") or ""),
                        unit_id=str(payload.get("unit_id") or ""),
                        correction=payload.get("correction") or {},
                    )
                elif action == "update_learning_task":
                    data = service.correct(
                        str(payload.get("interaction_id") or ""),
                        payload.get("correction") or {},
                    )
                else:
                    timeout = min(300.0, max(10.0, float(payload.get("timeout") or 180)))
                    data = service.execute(
                        str(payload.get("interaction_id") or ""),
                        timeout=timeout,
                    )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "start_learning_assessment",
            "execute_learning_assessment",
            "get_learning_assessment",
        }:
            from .learning_daily import LearningDailyService
            from .learning_compiler import LearningInteractionService

            daily = LearningDailyService(workspace)
            if action == "get_learning_assessment":
                data = daily.get_activity(str(payload.get("activity_id") or ""))
                if data.get("activity_type") != "ASSESSMENT":
                    raise ValueError("requested activity is not an assessment")
            else:
                data = daily.start_assessment(payload) if action == "start_learning_assessment" else daily.get_activity(
                    str(payload.get("activity_id") or "")
                )
                if data.get("activity_type") != "ASSESSMENT":
                    raise ValueError("requested activity is not an assessment")
                if not data.get("assessment_interaction_id"):
                    svc = build_services(workspace.data_dir, with_adapters=False)
                    compiler = LearningInteractionService(workspace, svc)
                    try:
                        interaction = compiler.compile(
                            payload.get("message")
                            or (
                                "请独立评估以下学习单元答案，并给出明确 rubric、优点、缺口和下一步。\n"
                                f"单元：{data.get('unit_title', '')}\n"
                                f"答案：\n{data.get('original_text', '')}"
                            ),
                            project_id=str(data.get("project_id") or ""),
                            unit_id=str(data.get("unit_id") or ""),
                            correction={"task_type": "ASSESS_MASTERY"},
                            assessment_operation_id=data["id"],
                        )
                        data = daily.attach_assessment_interaction(
                            data["id"],
                            interaction["id"],
                            rubric_version="learning-assessment.rubric.v1",
                            evaluator_version=(
                                interaction.get("task_spec", {}).get(
                                    "role_prompt_version", "examiner.v1"
                                )
                            ),
                        )
                    except Exception as exc:  # noqa: BLE001
                        data = daily.complete_assessment(
                            data["id"],
                            {
                                "status": "error",
                                "error": f"Examiner 编译失败：{type(exc).__name__}",
                            },
                        )
                if action == "execute_learning_assessment":
                    force = bool(payload.get("force"))
                    if data.get("feedback_status") != "COMPLETED" or force:
                        interaction_id = str(
                            data.get("assessment_interaction_id") or ""
                        )
                        if not interaction_id:
                            raise ValueError("assessment has no compiled Examiner task")
                        svc = build_services(workspace.data_dir, with_adapters=False)
                        compiler = LearningInteractionService(workspace, svc)
                        try:
                            completed = compiler.execute(
                                interaction_id,
                                timeout=min(
                                    300.0,
                                    max(10.0, float(payload.get("timeout") or 180)),
                                ),
                            )
                            result = completed.get("result") or {}
                            data = daily.complete_assessment(
                                data["id"],
                                result,
                                rubric_version=data.get(
                                    "assessment_rubric_version", ""
                                ),
                                evaluator_version=data.get(
                                    "assessment_evaluator_version", ""
                                ),
                            )
                        except Exception as exc:  # noqa: BLE001
                            data = daily.complete_assessment(
                                data["id"],
                                {
                                    "status": "error",
                                    "error": f"Examiner 执行失败：{type(exc).__name__}",
                                },
                            )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "get_toefl_pack",
            "bootstrap_toefl_pack",
            "refresh_toefl_pack_sources",
            "update_toefl_profile",
            "set_toefl_skill_baseline",
            "toefl_dashboard",
        }:
            from .learning_toefl import TOEFLPackService

            service = TOEFLPackService(workspace)
            if action == "get_toefl_pack":
                data = service.get()
            elif action == "bootstrap_toefl_pack":
                data = service.bootstrap(payload)
            elif action == "refresh_toefl_pack_sources":
                data = service.refresh_sources(payload)
            elif action == "update_toefl_profile":
                data = service.update_profile(payload.get("patch") or {})
            elif action == "set_toefl_skill_baseline":
                data = service.set_skill_baseline(
                    payload.get("skill", ""),
                    payload.get("patch") or {},
                )
            else:
                data = service.dashboard()
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "record_external_material",
            "list_external_materials",
            "get_external_material",
            "classify_external_material",
            "reject_external_material",
        }:
            from .learning_materials import LearningMaterialsService

            service = LearningMaterialsService(workspace)
            if action == "record_external_material":
                data = service.record(payload)
            elif action == "list_external_materials":
                data = {
                    "items": service.list(
                        state=payload.get("state", ""),
                        limit=int(payload.get("limit") or 50),
                    )
                }
            elif action == "get_external_material":
                data = service.get(str(payload.get("material_id") or ""))
            elif action == "classify_external_material":
                data = service.classify(
                    str(payload.get("material_id") or ""), payload.get("patch") or {}
                )
            else:
                data = service.reject(
                    str(payload.get("material_id") or ""),
                    payload.get("reason", ""),
                )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "append_tutor_to_handbook",
            "revise_handbook_section",
            "compare_handbooks",
            "list_handbook_versions",
            "recommend_learning_adaptation",
            "decide_learning_adaptation",
            "record_handbook_publication",
            "handbook_publication_status",
        }:
            from .learning_experience import LearningExperienceService
            from .learning_publishing import LearningPublishingService

            experience = LearningExperienceService(workspace)
            publishing = LearningPublishingService(workspace)
            if action == "append_tutor_to_handbook":
                data = experience.append_tutor_response(
                    str(payload.get("handbook_id") or ""),
                    str(payload.get("interaction_id") or ""),
                    section_title=payload.get("section_title", ""),
                )
            elif action == "revise_handbook_section":
                data = experience.revise_section(
                    str(payload.get("handbook_id") or ""),
                    heading=payload.get("heading", ""),
                    replacement_markdown=payload.get("replacement_markdown", ""),
                    revision_reason=payload.get("revision_reason", ""),
                )
            elif action == "compare_handbooks":
                data = experience.compare_handbooks(
                    str(payload.get("left_handbook_id") or ""),
                    str(payload.get("right_handbook_id") or ""),
                )
            elif action == "list_handbook_versions":
                data = {
                    "items": experience.handbook_versions(
                        str(payload.get("handbook_id") or "")
                    )
                }
            elif action == "recommend_learning_adaptation":
                data = experience.recommend(str(payload.get("unit_id") or ""))
            elif action == "decide_learning_adaptation":
                data = experience.decide(
                    payload.get("proposal") or {},
                    payload.get("decision", ""),
                )
            elif action == "record_handbook_publication":
                data = publishing.record(payload)
            else:
                data = publishing.status(str(payload.get("handbook_id") or ""))
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "start_learning_project_build",
            "run_learning_project_build_next",
            "revise_learning_project_build",
            "edit_learning_project_proposal",
            "approve_learning_project_build",
            "get_learning_project_proposal",
            "list_learning_project_proposals",
            "get_learning_handbook",
        }:
            from .learning_project_builder import LearningProjectBuilder

            if action == "get_learning_project_proposal":
                data = workspace.get_project_proposal(
                    str(payload.get("proposal_id") or "")
                )
                if data.get("handbook_id"):
                    data["handbook"] = workspace.get_handbook(data["handbook_id"])
            elif action == "list_learning_project_proposals":
                data = {
                    "items": workspace.project_proposals(
                        limit=int(payload.get("limit") or 30)
                    )
                }
            elif action == "get_learning_handbook":
                data = workspace.get_handbook(
                    str(payload.get("handbook_id") or "")
                )
            else:
                svc = build_services(workspace.data_dir, with_adapters=False)
                model_caller = None
                if (
                    os.environ.get("UNIVERSITY_OS_TEST_MODE") == "1"
                    and os.environ.get("UNIVERSITY_OS_LEARNING_TEST_MODEL") == "auto_builder"
                ):
                    from .learning_test_fixture import fixture_model

                    model_caller = fixture_model
                builder = LearningProjectBuilder(
                    workspace, svc, model_caller=model_caller
                )
                if action == "start_learning_project_build":
                    data = builder.start(
                        payload.get("demand", ""),
                        constraints=payload.get("constraints") or {},
                    )
                elif action == "run_learning_project_build_next":
                    data = builder.run_next(
                        str(payload.get("proposal_id") or "")
                    )
                elif action == "revise_learning_project_build":
                    data = builder.revise(
                        str(payload.get("proposal_id") or ""),
                        payload.get("instruction", ""),
                        section=str(payload.get("section") or ""),
                    )
                elif action == "edit_learning_project_proposal":
                    data = builder.patch(
                        str(payload.get("proposal_id") or ""),
                        payload.get("patch") or {},
                    )
                else:
                    data = builder.approve(
                        str(payload.get("proposal_id") or "")
                    )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "bootstrap_learning_portfolio",
            "learning_portfolio",
            "learning_planning_context",
            "add_course_offering",
            "batch_add_course_offerings",
            "sync_course_resources",
            "update_course_offering",
            "completion_review",
            "associate_learning_project",
            "enrich_learning_content",
            "import_learning_handbook",
        }:
            from .learning_portfolio import LearningPortfolio

            portfolio = LearningPortfolio(workspace)
            if action == "bootstrap_learning_portfolio":
                data = portfolio.bootstrap()
            elif action == "learning_portfolio":
                data = portfolio.portfolio()
            elif action == "learning_planning_context":
                data = portfolio.planning_context(payload)
            elif action == "add_course_offering":
                data = portfolio.add_course(payload)
            elif action == "batch_add_course_offerings":
                data = portfolio.batch_add_courses(payload.get("courses") or [])
            elif action == "sync_course_resources":
                data = portfolio.sync_course_resources(payload.get("resources") or [])
            elif action == "update_course_offering":
                data = portfolio.update_offering(
                    str(payload.get("offering_id") or ""),
                    payload.get("patch") or {},
                )
            elif action == "completion_review":
                data = portfolio.completion_review(
                    str(payload.get("offering_id") or "")
                )
            elif action == "enrich_learning_content":
                data = portfolio.enrich_content(payload)
            elif action == "import_learning_handbook":
                data = portfolio.import_handbook(payload)
            else:
                data = portfolio.associate_project(
                    str(payload.get("project_id") or ""),
                    demand=payload.get("demand", ""),
                    title=payload.get("title", ""),
                )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "preview_learning_activity",
            "save_learning_activity",
            "get_learning_activity",
            "list_learning_activities",
            "update_learning_activity",
            "undo_learning_activity_status",
            "mark_unit_workflow",
        }:
            from .learning_daily import LearningDailyService

            daily = LearningDailyService(workspace)
            if action == "preview_learning_activity":
                data = daily.preview(payload)
            elif action == "save_learning_activity":
                data = daily.save(payload)
            elif action == "get_learning_activity":
                data = daily.get_activity(
                    str(payload.get("activity_id") or "")
                )
            elif action == "list_learning_activities":
                data = {
                    "items": daily.list_activities(
                        limit=int(payload.get("limit") or 30)
                    )
                }
            elif action == "update_learning_activity":
                data = daily.update_activity(
                    str(payload.get("activity_id") or ""),
                    payload.get("patch") or {},
                )
            elif action == "undo_learning_activity_status":
                data = daily.undo_status(
                    str(payload.get("activity_id") or "")
                )
            else:
                data = daily.mark_unit_workflow(
                    str(payload.get("unit_id") or ""),
                    payload.get("workflow_state", ""),
                )
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        if action in {
            "winter_snapshot",
            "winter_bootstrap",
            "winter_update_task",
            "winter_reorder_tasks",
            "winter_record_evidence",
        }:
            from .winter_preparation import WinterPreparationService

            winter = WinterPreparationService(workspace)
            if action == "winter_snapshot":
                data = winter.snapshot()
            elif action == "winter_bootstrap":
                data = winter.bootstrap()
            elif action == "winter_update_task":
                data = winter.update_task(payload)
            elif action == "winter_reorder_tasks":
                data = winter.reorder_tasks(payload)
            else:
                data = winter.record_evidence(payload)
            _print({**base, "ok": True, "action": action, "data": data})
            return 0
        data = _learning_api(workspace, action, payload)
        _print({**base, "ok": True, "action": action, "data": data})
        return 0
    except LearningNotFound as exc:
        _print({**base, "ok": False, "code": "NOT_FOUND", "error": str(exc)})
        return 1
    except LearningConflict as exc:
        _print({**base, "ok": False, "code": "CONFLICT", "error": str(exc)})
        return 1
    except LearningPersistenceError as exc:
        _print({**base, "ok": False, "code": "PERSISTENCE_ERROR", "error": str(exc)})
        return 1
    except (LearningValidationError, ValueError, TypeError, UnicodeDecodeError) as exc:
        _print({**base, "ok": False, "code": "VALIDATION_ERROR", "error": str(exc)})
        return 1
    except Exception:  # noqa: BLE001 - bridge must stay structured
        _print({**base, "ok": False, "code": "INTERNAL_ERROR",
                "error": "internal Learning bridge error"})
        return 1


def _research_data_dir(args) -> pathlib.Path:
    explicit = getattr(args, "research_data_dir", None) or getattr(args, "data_dir", None)
    if getattr(args, "dev", False) and explicit:
        raise SystemExit("research: use either --dev or --data-dir, not both")
    if getattr(args, "dev", False):
        return config.ROOT / ".scratch" / "research-workspace-dev"
    if explicit:
        return pathlib.Path(explicit).expanduser().resolve()
    raise SystemExit(
        "research requires an isolated data store: pass --dev "
        "(recommended) or an explicit --data-dir"
    )


def _research_bridge(workspace, args) -> int:
    from .research import (
        ResearchNotFound,
        ResearchPersistenceError,
        ResearchValidationError,
        api_dispatch,
    )

    raw = sys.stdin.buffer.read(4 * 1024 * 1024 + 1)
    base = {"schema": "uos.research.bridge.v1"}
    if len(raw) > 4 * 1024 * 1024:
        _print({**base, "ok": False, "code": "VALIDATION_ERROR",
                "error": "research bridge input is too large"})
        return 1
    try:
        request = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_learning_strict_object,
        )
        if not isinstance(request, dict):
            raise ValueError("research bridge input must be an object")
        action = str(request.get("action") or "").strip()
        base["action"] = action
        payload = request.get("payload") or {}
        if not isinstance(payload, dict):
            raise ValueError("research payload must be an object")
        data = api_dispatch(workspace, action, payload)
        _print({**base, "ok": True, "action": action, "data": data})
        return 0
    except ResearchNotFound as exc:
        _print({**base, "ok": False, "code": "NOT_FOUND", "error": str(exc)})
        return 1
    except ResearchPersistenceError as exc:
        _print({**base, "ok": False, "code": "PERSISTENCE_ERROR", "error": str(exc)})
        return 1
    except (ResearchValidationError, ValueError, TypeError, UnicodeDecodeError) as exc:
        _print({**base, "ok": False, "code": "VALIDATION_ERROR", "error": str(exc)})
        return 1
    except Exception:  # noqa: BLE001 - bridge must stay structured
        _print({**base, "ok": False, "code": "INTERNAL_ERROR",
                "error": "internal Research bridge error"})
        return 1


def _learning_cmd(args) -> int:
    data_dir = _learning_data_dir(args)
    if args.sub == "serve":
        from .learning_web import serve_learning

        return serve_learning(
            data_dir,
            port=args.port,
            open_browser=not args.no_open,
        )

    from .learning import LearningWorkspace

    workspace = LearningWorkspace(data_dir)
    workspace.initialize()
    if args.sub == "api":
        return _learning_bridge(workspace, args)
    home = workspace.home()
    if getattr(args, "json", False):
        _print({
            "ok": True,
            "storage": "isolated-learning-workspace",
            "home": home,
            "evaluator_available": False,
            "mastery_ceiling": "UNDERSTOOD",
        })
        return 0
    counts = home["counts"]
    _print(
        "# Learning Workspace\n"
        f"- 存储：隔离的本地 Learning Workspace\n"
        f"- 项目：{counts['projects']}（进行中 {counts['active_projects']}）\n"
        f"- 学习单元：{counts['units']}\n"
        f"- 学习会话：{counts['sessions']}\n"
        f"- Evidence：{counts['evidence']}\n"
        f"- 评估器：未启用（自评上限 UNDERSTOOD）"
    )
    for project in home["projects"]:
        current = project.get("current_unit") or {}
        progress = project["progress"]
        _print(
            f"- [{project['status']}] {project['title']} · "
            f"{progress['evidence_units']}/{progress['total_units']} units with evidence · "
            f"下一步：{project['next_action']['label']} · 当前单元：{current.get('title', '—')}"
        )
    return 0


def _research_cmd(args) -> int:
    if args.sub == "retrieval":
        return _research_retrieval_cmd(args)
    data_dir = _research_data_dir(args)
    from .research import ResearchWorkspace

    workspace = ResearchWorkspace(data_dir)
    workspace.initialize()
    if args.sub == "api":
        return _research_bridge(workspace, args)
    home = workspace.home()
    if getattr(args, "json", False):
        _print({"ok": True, "storage": "isolated-research-workspace", "home": home})
        return 0
    counts = home["counts"]
    _print(
        "# Research Workspace\n"
        f"- 项目：{counts['projects']}（进行中 {counts['active_projects']}）\n"
        f"- 文献：{counts['literature']}（已检查 {counts['inspected_literature']}）\n"
        f"- 研究问题：{counts['questions']}\n"
        f"- 实验协议：{counts['protocols']}\n"
        f"- Experiment runs：{counts['runs']}\n"
        f"- Memo：{counts['memos']}"
    )
    return 0


def _research_retrieval_cmd(args) -> int:
    from .research_retrieval.download import (
        download_longmemeval_s,
        download_preflight,
    )
    from .research_retrieval.runner import (
        build_preflight,
        record_completed_research_run,
        run_fixture_experiment,
        run_main_experiment,
    )

    try:
        if args.retrieval_action == "test-fixtures":
            result = run_fixture_experiment(
                dataset_path=pathlib.Path(args.fixture),
                output_root=pathlib.Path(args.output),
                protocol_path=pathlib.Path(args.protocol) if args.protocol else None,
                budget=getattr(args, "budget", None),
                fold_count=getattr(args, "folds", None),
            )
            _print({
                "ok": True,
                "mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
                "result_status": result["result_status"],
                "run_dir": result["run_dir"],
                "metrics_by_method": result["metrics_by_method"],
            })
            return 0
        if args.retrieval_action == "preflight":
            result = build_preflight(
                dataset_path=args.dataset,
                output_path=pathlib.Path(args.output),
                protocol_path=pathlib.Path(args.protocol) if args.protocol else None,
            )
            _print({"ok": True, **result})
            return 0
        if args.retrieval_action == "download-plan":
            _print({"ok": True, **download_preflight(pathlib.Path(args.destination))})
            return 0
        if args.retrieval_action == "download-s":
            result = download_longmemeval_s(
                pathlib.Path(args.destination),
                approval_token=args.approve_token,
            )
            if getattr(args, "research_data_dir", None) or getattr(args, "dev", False):
                from .research import ResearchWorkspace

                data_dir = _research_data_dir(args)
                research = ResearchWorkspace(data_dir)
                state = research.state()
                dataset = next(
                    row for row in state["datasets"]
                    if row["title"] == "LongMemEval-S cleaned full-history"
                )
                research.update_dataset(dataset["id"], {
                    "size_bytes": result["bytes"],
                    "sha256": result["sha256"],
                    "source_state": "FULL_TEXT_RETRIEVED",
                    "download_gate": "DATASET_VERIFIED",
                    "download_preflight_status": "DATASET_VERIFIED",
                })
            _print({
                "ok": True,
                **result,
            })
            return 0
        if args.retrieval_action == "run":
            data_dir = _research_data_dir(args)
            from .research import ResearchWorkspace

            research = ResearchWorkspace(data_dir)
            state = research.state()
            project = next(
                row for row in state["projects"]
                if row["title"] == "Agent Memory & Context Continuity"
            )
            protocol = state["protocols"][0]
            question = next(
                row for row in state["questions"]
                if row["id"] == protocol.get("question_id")
            )
            accepted_targets = {
                row.get("target_id")
                for row in state["decisions"]
                if row.get("decision") == "ACCEPTED"
                and row.get("decision_maker") == "USER"
            }
            if question["id"] not in accepted_targets or protocol["id"] not in accepted_targets:
                raise PermissionError(
                    "USER-accepted question and protocol decisions are required"
                )
            protocol_path = pathlib.Path(args.protocol)
            if not protocol_path.is_file():
                raise FileNotFoundError(protocol_path)
            protocol_digest = __import__("hashlib").sha256(
                protocol_path.read_bytes()
            ).hexdigest().upper()
            if protocol.get("protocol_hash") != protocol_digest:
                raise ValueError("protocol file hash does not match the persisted protocol")
            result = run_main_experiment(
                dataset_path=pathlib.Path(args.dataset),
                output_root=pathlib.Path(args.output),
                protocol_path=protocol_path,
                approval_token=args.approve_token,
            )
            recorded_run = record_completed_research_run(
                research,
                project_id=project["id"],
                protocol_id=protocol["id"],
                result=result,
            )
            _print({
                "ok": True,
                "result_status": result["result_status"],
                "run_dir": result["run_dir"],
                "research_data_dir": str(data_dir),
                "metrics_by_method": result["metrics_by_method"],
                "paired_primary_ci": result["paired_primary_ci"],
                "paired_recall20_ci": result["paired_recall20_ci"],
                "research_run_id": recorded_run["id"],
            })
            return 0
    except PermissionError as exc:
        _print({"ok": False, "code": "APPROVAL_REQUIRED", "error": str(exc)})
        return 2
    except (ValueError, FileNotFoundError, OSError, RuntimeError) as exc:
        _print({"ok": False, "code": "PREFLIGHT_OR_RUN_ERROR", "error": str(exc)})
        return 1
    _print({"ok": False, "code": "UNKNOWN_RETRIEVAL_ACTION"})
    return 1


def _print(obj):
    if isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def _force_utf8_console() -> None:
    """输出里有中文；Windows 上重定向到管道时默认编码可能是 cp1252，会崩。

    这里只放宽输出端：输入与文件读写不受影响。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="university-os", description="Personal University OS V1")
    p.add_argument("--data-dir", default=None, help="个人数据目录（默认 personal/）")
    p.add_argument("--offline", action="store_true", help="不连 Cairn / Pigeon（离线模式）")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("selftest")

    learning = sub.add_parser("learning", help="本地 Learning Workspace")
    learning.add_argument("--dev", action="store_true", help="使用隔离开发数据目录")
    learning.add_argument(
        "--data-dir", dest="learning_data_dir", default=None,
        help="显式指定隔离数据目录（不能省略）",
    )
    learning_sub = learning.add_subparsers(dest="sub", required=True)
    learning_status = learning_sub.add_parser("status", help="查看真实持久化学习状态")
    learning_status.add_argument("--dev", action="store_true", default=argparse.SUPPRESS)
    learning_status.add_argument(
        "--data-dir", dest="learning_data_dir", default=argparse.SUPPRESS
    )
    learning_status.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    learning_serve = learning_sub.add_parser("serve", help="启动本地 Learning Workspace")
    learning_serve.add_argument("--dev", action="store_true", default=argparse.SUPPRESS)
    learning_serve.add_argument(
        "--data-dir", dest="learning_data_dir", default=argparse.SUPPRESS
    )
    learning_serve.add_argument("--port", type=int, default=8765)
    learning_serve.add_argument("--no-open", action="store_true")
    learning_api = learning_sub.add_parser("api", help="Cairn 用的受限 JSON 桥（stdin）")
    learning_api.add_argument("--dev", action="store_true", default=argparse.SUPPRESS)
    learning_api.add_argument(
        "--data-dir", dest="learning_data_dir", default=argparse.SUPPRESS
    )
    learning_api.add_argument("--stdin", action="store_true")

    research = sub.add_parser("research", help="本地 Research Workspace")
    research.add_argument("--dev", action="store_true", help="使用隔离研究数据目录")
    research.add_argument(
        "--data-dir", dest="research_data_dir", default=None,
        help="显式指定研究数据目录（不能省略）",
    )
    research_sub = research.add_subparsers(dest="sub", required=True)
    research_status = research_sub.add_parser("status", help="查看研究项目状态")
    research_status.add_argument("--dev", action="store_true", default=argparse.SUPPRESS)
    research_status.add_argument(
        "--data-dir", dest="research_data_dir", default=argparse.SUPPRESS
    )
    research_status.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    research_api = research_sub.add_parser("api", help="Cairn 用的受限研究桥（stdin）")
    research_api.add_argument("--dev", action="store_true", default=argparse.SUPPRESS)
    research_api.add_argument(
        "--data-dir", dest="research_data_dir", default=argparse.SUPPRESS
    )
    research_api.add_argument("--stdin", action="store_true")
    research_retrieval = research_sub.add_parser(
        "retrieval", help="RQ3 retrieval pilot implementation"
    )
    retrieval_sub = research_retrieval.add_subparsers(
        dest="retrieval_action", required=True
    )
    retrieval_fixture = retrieval_sub.add_parser("test-fixtures")
    retrieval_fixture.add_argument("--fixture", required=True)
    retrieval_fixture.add_argument("--output", required=True)
    retrieval_fixture.add_argument("--protocol")
    retrieval_fixture.add_argument("--budget", type=int, default=None)
    retrieval_fixture.add_argument("--folds", type=int, default=None)
    retrieval_preflight = retrieval_sub.add_parser("preflight")
    retrieval_preflight.add_argument("--dataset")
    retrieval_preflight.add_argument("--output", required=True)
    retrieval_preflight.add_argument("--protocol")
    retrieval_plan = retrieval_sub.add_parser("download-plan")
    retrieval_plan.add_argument("--destination", required=True)
    retrieval_download = retrieval_sub.add_parser("download-s")
    retrieval_download.add_argument("--destination", required=True)
    retrieval_download.add_argument("--approve-token", required=True)
    retrieval_download.add_argument(
        "--dev", action="store_true", default=argparse.SUPPRESS
    )
    retrieval_download.add_argument(
        "--data-dir", dest="research_data_dir", default=argparse.SUPPRESS
    )
    retrieval_run = retrieval_sub.add_parser("run")
    retrieval_run.add_argument("--dataset", required=True)
    retrieval_run.add_argument("--protocol", required=True)
    retrieval_run.add_argument("--output", required=True)
    retrieval_run.add_argument("--approve-token", required=True)
    retrieval_run.add_argument(
        "--dev", action="store_true", default=argparse.SUPPRESS
    )
    retrieval_run.add_argument(
        "--data-dir", dest="research_data_dir", default=argparse.SUPPRESS
    )

    sp = sub.add_parser("export")
    sp.add_argument("--to", required=True)
    sp = sub.add_parser("purge")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--all", action="store_true",
                    help="连审计日志与 outbox 里的简报一起删（彻底清空个人数据）")

    # 上下文
    c = sub.add_parser("ctx")
    cs = c.add_subparsers(dest="sub", required=True)
    a = cs.add_parser("add")
    a.add_argument("type", choices=CONTEXT_TYPES)
    a.add_argument("content")
    a.add_argument("--key", default="")
    a.add_argument("--domain", default="general")
    a.add_argument("--source", default="user")
    a.add_argument("--confidence", type=float, default=0.0)
    cs.add_parser("list").add_argument("--type", default=None, choices=CONTEXT_TYPES)
    for name in ("confirm", "stale", "delete"):
        cs.add_parser(name).add_argument("id")
    cs.add_parser("conflicts")
    im = cs.add_parser("import")
    im.add_argument("file")

    # 记忆
    m = sub.add_parser("mem")
    ms = m.add_subparsers(dest="sub", required=True)
    a = ms.add_parser("add")
    a.add_argument("content")
    a.add_argument("--tier", default="semantic", choices=["working", "episodic", "semantic"])
    a.add_argument("--type", default="note")
    a.add_argument("--source", default="user")
    a.add_argument("--key", default="")
    a.add_argument("--tags", default="")
    a.add_argument("--relevance", type=float, default=0.5)
    a = ms.add_parser("list")
    a.add_argument("--tier", default=None)
    s = ms.add_parser("search")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=8)
    for name in ("confirm", "archive", "delete", "get"):
        ms.add_parser(name).add_argument("id")
    ms.add_parser("export").add_argument("--to", required=True)
    ms.add_parser("conflicts")

    # 规划
    g = sub.add_parser("goal")
    gs = g.add_subparsers(dest="sub", required=True)
    a = gs.add_parser("add")
    a.add_argument("title")
    a.add_argument("--why", default="")
    a.add_argument("--horizon", default="")
    gs.add_parser("list")
    a = gs.add_parser("outcome")
    a.add_argument("id")
    a.add_argument("evidence")

    pr = sub.add_parser("project")
    prs = pr.add_subparsers(dest="sub", required=True)
    a = prs.add_parser("add")
    a.add_argument("title")
    a.add_argument("--goal", default="")
    a.add_argument("--domain", default="projects")
    a = prs.add_parser("update")
    a.add_argument("id")
    a.add_argument("text")
    prs.add_parser("list")

    t = sub.add_parser("task")
    ts = t.add_subparsers(dest="sub", required=True)
    a = ts.add_parser("add")
    a.add_argument("title")
    a.add_argument("--project", default="")
    a.add_argument("--due", default="")
    a.add_argument("--priority", type=int, default=3)
    a = ts.add_parser("done")
    a.add_argument("id")
    ts.add_parser("list")
    ts.add_parser("duplicates")
    a = ts.add_parser("evaluate")
    a.add_argument("id")
    a.add_argument("--apply", action="store_true", help="把结论写回任务状态（留痕：哪几条证据支撑）")
    a = ts.add_parser("why")
    a.add_argument("id")

    # ---- Phase 16：证据与同步层 ----
    src = sub.add_parser("source")
    srcs = src.add_subparsers(dest="sub", required=True)
    srcs.add_parser("list")
    srcs.add_parser("adapters")
    srcs.add_parser("doctor")
    srcs.add_parser("coverage", help="registered-source coverage and freshness report")
    srcs.add_parser("show").add_argument("id")
    a = srcs.add_parser("register")
    a.add_argument("source_id")
    a.add_argument("--type", default=None,
                   help="USER/AGENT/FILESYSTEM/GIT/GITHUB/EMAIL/CALENDAR/BROWSER/DEVICE/EXTERNAL_API")
    a.add_argument("--adapter", default=None)
    a.add_argument("--scope", default="{}", help='JSON，例如 \'{"repo":"<EXAMPLE_REPO>"}\'')
    a.add_argument("--retention", type=int, default=90)
    a.add_argument("--device", default="")
    a.add_argument("--note", default="")
    a.add_argument("--disabled", action="store_true")
    srcs.add_parser("enable").add_argument("id")
    srcs.add_parser("disable").add_argument("id")

    ev = sub.add_parser("evidence")
    evs = ev.add_subparsers(dest="sub", required=True)
    a = evs.add_parser("list")
    a.add_argument("--task", default="")
    a.add_argument("--subject", default="")
    a.add_argument("--source-type", default="")
    a.add_argument("--event", default="")
    a.add_argument("--confidence", default="")
    a.add_argument("--all", action="store_true", help="含被取代 / 过期的")
    evs.add_parser("show").add_argument("id")
    a = evs.add_parser("add")
    a.add_argument("--subject", required=True)
    a.add_argument("--event", required=True)
    a.add_argument("--source-type", default="USER")
    a.add_argument("--source", default="user-input")
    a.add_argument("--task", default="")
    a.add_argument("--project", default="")
    a.add_argument("--goal", default="")
    a.add_argument("--confidence", default="")
    a.add_argument("--data", default="{}")
    a.add_argument("--timestamp", default="")
    evs.add_parser("why").add_argument("target")
    evs.add_parser("conflicts")
    evs.add_parser("summary")
    # 采集（2026-10-16）：真实的 Git 事实 / 白名单测试套件 → 证据，并**显式**挂到任务上
    a = evs.add_parser("collect", help="把真实 Git / 测试结果采成证据并挂到任务上")
    a.add_argument("--task", required=True, help="ext:cairn:task:<uuid> 或 uos:task:<id>")
    a.add_argument("--repo", default="", help="Git 仓库路径（读最新提交）")
    a.add_argument("--suite", default="", help="白名单测试套件：cairn-portable / uos")
    a.add_argument("--source", default="local")
    a.add_argument("--json", action="store_true")

    dev = sub.add_parser("device")
    devs = dev.add_subparsers(dest="sub", required=True)
    devs.add_parser("list")
    a = devs.add_parser("register")
    a.add_argument("id")
    a.add_argument("--type", default="OTHER")
    a.add_argument("--capabilities", default="")
    a.add_argument("--note", default="")
    a = devs.add_parser("heartbeat")
    a.add_argument("id")
    a.add_argument("--at", default="")
    devs.add_parser("sweep")

    syn = sub.add_parser("sync")
    syns = syn.add_subparsers(dest="sub", required=True)
    a = syns.add_parser("run")
    a.add_argument("--source", action="append", default=[])
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--retention", action="store_true", help="同时执行保留期（过期证据标 STALE）")
    syns.add_parser("status")

    tab = sub.add_parser("tablet", help="平板单向增量同步、版本清单与轮询状态")
    tabs = tab.add_subparsers(dest="tablet_cmd", required=True)
    a = tabs.add_parser("discover", help="只读发现 ADB 设备并检查授权与共享存储")
    a.add_argument("--adb-path", default="")
    a = tabs.add_parser("source", help="平板来源配置（复用 SourceRegistry）")
    tsrc = a.add_subparsers(dest="tablet_source_cmd", required=True)
    tsrc.add_parser("list")
    tsrc.add_parser("template")
    a = tsrc.add_parser("register")
    a.add_argument("--config", required=True, help="tablet_sync_source JSON 文件")
    a.add_argument("--serial", default="", help="仅用于派生 device_id_ref；不会落盘")
    a = tabs.add_parser("run", help="执行一轮手动同步")
    a.add_argument("--source", action="append", default=[])
    a.add_argument("--trigger", default="manual")
    tabs.add_parser("status")
    a = tabs.add_parser("artifact")
    tarts = a.add_subparsers(dest="tablet_artifact_cmd", required=True)
    a = tarts.add_parser("show")
    a.add_argument("artifact_id")
    a = tabs.add_parser("daemon", help="每 15 分钟检查一次的后台轮询")
    tdaemon = a.add_subparsers(dest="tablet_daemon_cmd", required=True)
    a = tdaemon.add_parser("start")
    a.add_argument("--interval", type=int, default=900)
    tdaemon.add_parser("stop")
    tdaemon.add_parser("status")
    a = tdaemon.add_parser("_worker")
    a.add_argument("--interval", type=int, default=900)

    obs = sub.add_parser("observe", help="统一观察：同步已注册来源 → 规范化 → 去重 → 候选")
    obss = obs.add_subparsers(dest="sub", required=True)
    a = obss.add_parser("run", help="跑一轮观察（只读来源，写 UOS 自己的观察）")
    a.add_argument("--source", action="append", default=[])
    a.add_argument("--expire-hours", type=int, default=168)
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("list", help="查看规范化观察")
    a.add_argument("--status", default="")
    a.add_argument("--limit", type=int, default=50)
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("show")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("transition", help="推进观察生命周期")
    a.add_argument("id")
    a.add_argument("--to", required=True,
                   choices=["ACTIVE", "ACKNOWLEDGED", "ACTIONABLE", "SCHEDULED",
                            "RESOLVED", "ARCHIVED", "EXPIRED", "DISMISSED"])
    a.add_argument("--reason", default="")
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("summary")
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("device", help="设备连上时触发显式注册的只读设备来源")
    a.add_argument("--json", action="store_true")
    a = obss.add_parser("daemon", help="单实例定时运行世界观察工作流")
    das = a.add_subparsers(dest="daemon_action", required=True)
    a = das.add_parser("start")
    a.add_argument("--interval", type=int, default=900, help="间隔秒数（60..604800）")
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--json", action="store_true")
    a = das.add_parser("stop")
    a.add_argument("--json", action="store_true")
    a = das.add_parser("ensure", help="若未运行则启动（供系统看护任务调用）")
    a.add_argument("--interval", type=int, default=900)
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--quiet", action="store_true")
    a = das.add_parser("status")
    a.add_argument("--json", action="store_true")
    a = das.add_parser("logs")
    a.add_argument("-n", type=int, default=40)
    a.add_argument("--json", action="store_true")
    a = das.add_parser("_run")
    a.add_argument("--interval", type=int, default=900)
    a.add_argument("--timeout", type=int, default=900)

    sch = sub.add_parser("schedule", help="无日期任务的系统排期提议（不改 Cairn）")
    schs = sch.add_subparsers(dest="sub", required=True)
    a = schs.add_parser("propose")
    a.add_argument("--horizon-days", type=int, default=7)
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--json", action="store_true")
    a = schs.add_parser("list")
    a.add_argument("--status", default="")
    a.add_argument("--json", action="store_true")
    a = schs.add_parser("show")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")
    a = schs.add_parser("confirm", help="用户确认提议（仍然不改 Cairn）")
    a.add_argument("id")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = schs.add_parser("reject")
    a.add_argument("id")
    a.add_argument("--reason", default="")
    a.add_argument("--json", action="store_true")
    a = schs.add_parser("invalidate", help="内部：作废未获用户确认的系统误报")
    a.add_argument("id")
    a.add_argument("--reason", required=True)
    a.add_argument("--json", action="store_true")

    evt = sub.add_parser("event")
    evts = evt.add_subparsers(dest="sub", required=True)
    a = evts.add_parser("tail")
    a.add_argument("-n", type=int, default=20)
    evts.add_parser("stats")
    evts.add_parser("replay")

    crit = sub.add_parser("criteria")
    crits = crit.add_subparsers(dest="sub", required=True)
    a = crits.add_parser("set")
    a.add_argument("task_id")
    a.add_argument("--spec", dest="spec", required=True, help="JSON 数组")
    a = crits.add_parser("show")
    a.add_argument("task_id")
    a = crits.add_parser("clear")
    a.add_argument("task_id")

    stt = sub.add_parser("state")
    stts = stt.add_subparsers(dest="sub", required=True)
    stts.add_parser("verify")
    stts.add_parser("repair")
    stts.add_parser("rebuild")

    # ---- Phase 17：Agent ↔ University OS 协议 ----
    a = sub.add_parser("agent", help="跑一次自适应流水线（Agent 视角，14 步按需跳步）")
    a.add_argument("request")
    a.add_argument("--agent", default="codex")
    a.add_argument("--session", default="")
    a.add_argument("--sync-policy", default=None)
    a.add_argument("--limit", type=int, default=12)
    a.add_argument("--domain", action="append", default=[])
    a.add_argument("--type", action="append", default=[])
    a.add_argument("--action", action="append", default=[],
                   help="要执行的动作（JSON），例如 {\"action\":\"created_file\",\"target\":\"x\"}")
    a.add_argument("--execute", action="store_true")
    a.add_argument("--approval", default=None)
    a.add_argument("--memory", action="store_true", help="额外产出记忆候选（不会写入）")
    a.add_argument("--json", action="store_true")

    a = sub.add_parser("api", help="标准工具面 uos.*：JSON 进、JSON 出")
    a.add_argument("tool", nargs="?", default="")
    a.add_argument("--payload", default="{}")
    a.add_argument("--list", action="store_true")
    a.add_argument("--batch", action="store_true", help="从 stdin 逐行读 {tool,input}")
    a.add_argument("--session", default="")
    a.add_argument("--agent", default="agent")
    a.add_argument("--approval", default=None)
    a.add_argument("--json", action="store_true")

    mc = sub.add_parser("mcp", help="Agent Adapter：给外部 Agent / MCP 客户端用的接口")
    mcs = mc.add_subparsers(dest="sub", required=True)
    a = mcs.add_parser("manifest", help="工具清单：名字 / 说明 / 入参 schema / 权限档")
    a.add_argument("--json", action="store_true")
    a = mcs.add_parser("serve", help="stdio 上的 MCP 兼容服务端（换行分隔的 JSON-RPC 2.0）")
    a.add_argument("--agent", default="agent")
    a.add_argument("--read-only", action="store_true",
                   help="服务端只读边界：只暴露已审计的只读工具，写工具在 tools/list 与 tools/call 都被拒绝")
    a = mcs.add_parser("smoke", help="端到端演练：请求 → 上下文 → 同步 → 推理 → 证据 → 会话 → 回答")
    a.add_argument("--keep", action="store_true", help="保留演练用的临时数据目录")
    a.add_argument("--json", action="store_true")

    # ---- 显示层只读面（Phase 10A：给 Cairn 这类界面用）----
    itg = sub.add_parser("integration", help="显示层只读面：固定形状、带版本、只读（给 Cairn 用）")
    its = itg.add_subparsers(dest="sub", required=True)
    a = its.add_parser("views", help="列出允许的视图（白名单）")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("today_summary", help="今天最值得关注的 ≤3 项 + 截止 + 风险 + 依据")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("status_snapshot", help="长期目标 / 项目 / 风险 / 缺口")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("projects_overview", help="项目与机会（含与外部任务的只读关联）")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("evidence_list", help="证据列表（可按任务/主题过滤）")
    a.add_argument("--task", default="")
    a.add_argument("--subject", default="")
    a.add_argument("--limit", type=int, default=50)
    a.add_argument("--json", action="store_true")
    a = its.add_parser("evidence_detail", help="一条证据、或一个任务的「为什么」")
    a.add_argument("--id", dest="evidence_id", default="")
    a.add_argument("--task", default="")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("sessions_summary", help="最近的 Agent 会话")
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--json", action="store_true")
    a = its.add_parser("health_snapshot", help="来源 / 同步 / 会话 / 待审批 / 未决问题")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("attention_inputs", help="给 Cairn 注意力投影的有界只读观察输入")
    a.add_argument("--limit", type=int, default=80)
    a.add_argument("--json", action="store_true")
    a = its.add_parser("snapshot-tasks", help="取一次 Cairn 任务快照（每天一次，供「顺延」分析用）")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("postponements", help="从快照里算「真·顺延次数」（观察天数越多越准）")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("install-cairn", help="把适配器与两个模块装到 Cairn（默认只预演，加 --apply 才写）")
    a.add_argument("--cairn", default="", help="Cairn 仓库目录（默认从 integrations.json / 环境变量取）")
    a.add_argument("--apply", action="store_true")
    a.add_argument("--force", action="store_true", help="覆盖「不像我们装的」同名文件（默认拒绝）")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("uninstall-cairn", help="从 Cairn 卸掉集成的文件（默认只预演）")
    a.add_argument("--cairn", default="")
    a.add_argument("--apply", action="store_true")
    a.add_argument("--json", action="store_true")

    fo = sub.add_parser("focus", help="专注时段复盘（读 Cairn 的专注记录；不采集键盘/截屏）")
    fos = fo.add_subparsers(dest="sub", required=True)
    a = fos.add_parser("sessions", help="看 Cairn 里的专注记录")
    a.add_argument("--json", action="store_true")
    a = fos.add_parser("capture", help="抓一次：新开的记 pre 快照，结束的做复盘")
    a.add_argument("--json", action="store_true")
    a = fos.add_parser("show", help="看某个时段的复盘")
    a.add_argument("ref")
    a.add_argument("--json", action="store_true")
    a = fos.add_parser("checkin", help="人补一句话（用户声明/观察；不直接改任务）")
    a.add_argument("ref")
    a.add_argument("--note", required=True)
    a.add_argument("--task", default="",
                   help="明确关联的任务引用：ext:cairn:task:<uuid> 或 uos:task:<id>")
    a.add_argument("--json", action="store_true")

    sv = sub.add_parser("supervise", help="任务监督：评估结论 + 剩余工作 + 延期归因（只读，不改 Cairn）")
    sv.add_argument("--limit", type=int, default=12)
    sv.add_argument("--days", type=int, default=14, help="看多少天内的证据")
    sv.add_argument("--json", action="store_true")

    it = sub.add_parser("interests", help="兴趣标签（参考文档给的初始标签，可改/可关/可删）")
    its = it.add_subparsers(dest="sub", required=True)
    a = its.add_parser("list")
    a.add_argument("--json", action="store_true")
    a = its.add_parser("add")
    a.add_argument("label")
    a.add_argument("--kind", default="music",
                   choices=["music", "artist", "anime", "game", "research", "place"])
    a.add_argument("--alias", action="append", default=[])
    a.add_argument("--weight", type=float, default=1.0)
    a.add_argument("--json", action="store_true")
    a = its.add_parser("mute", help="先别推荐这个（保留，可恢复）")
    a.add_argument("id")
    a = its.add_parser("unmute")
    a.add_argument("id")
    a = its.add_parser("rm")
    a.add_argument("id")
    a = its.add_parser("seed", help="写入参考文档给的初始标签（已有标签时不会动）")
    a.add_argument("--json", action="store_true")

    lb = sub.add_parser("library", help="统一资料库（推荐与其状态：待审阅/已收藏/已完成/已忽略）")
    lbs = lb.add_subparsers(dest="sub", required=True)
    a = lbs.add_parser("list")
    a.add_argument("--status", default="")
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--json", action="store_true")
    a = lbs.add_parser("status", help="用户反馈：改一条的状态")
    a.add_argument("id")
    a.add_argument("--status", required=True, choices=["待审阅", "已收藏", "已完成", "已忽略"])
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = lbs.add_parser("stats")
    a.add_argument("--json", action="store_true")

    rc = sub.add_parser("recommend", help="每周兴趣推荐（Prompt 5）：只读 + 只提案")
    rc.add_argument("--week", default="")
    rc.add_argument("--music-cap", type=int, default=20)
    rc.add_argument("--video-cap", type=int, default=10)
    rc.add_argument("--no-write", action="store_true", help="只预览，不收进资料库")
    rc.add_argument("--no-catalog", action="store_true",
                    help="不用 Apple Music 官方目录搜曲目（默认配了凭据就搜）")
    rc.add_argument("--json", action="store_true")

    pl = sub.add_parser("playlist", help="对外写入：把提案做成 Apple Music 歌单（**默认只出计划**）")
    pls = pl.add_subparsers(dest="sub", required=True)
    a = pls.add_parser("plan", help="按资料库里的音乐出一份歌单计划（不建、不查、不联网）")
    a.add_argument("--name", default="")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("list")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("show")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("approve", help="批准并尝试执行（RED：一次一用）")
    a.add_argument("id")
    a.add_argument("--allow-network", action="store_true",
                   help="真的发出去（默认不联网，只给预演请求）")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("reject")
    a.add_argument("id")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("credentials", help="看凭据有没有配好（**不会显示令牌内容**）")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("verify", help="用官方接口验一次令牌（会联网；最便宜的一次调用）")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("auto", help="自动执行：有常设授权就直接做，没有就退回等你批")
    a.add_argument("id")
    a.add_argument("--allow-network", action="store_true")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("login", help="把两份令牌写进本地文件并立刻自检（**不打印内容**）")
    a.add_argument("--dev-token", required=True, help="MusicKit 开发者令牌")
    a.add_argument("--user-token", required=True, help="你的 Apple Music 用户令牌")
    a.add_argument("--storefront", default="")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("howto", help="怎么拿到这两份令牌（浏览器控制台一行搞定）")
    a.add_argument("--json", action="store_true")
    a = pls.add_parser("status", help="凭据 + 自检 + 歌单总览：一眼看还缺什么")
    a.add_argument("--json", action="store_true")

    dl = sub.add_parser("download", help="对外写入：下载（策略默认全关）")
    dls = dl.add_subparsers(dest="sub", required=True)
    a = dls.add_parser("policy", help="看/改下载策略（**只有人能改**）")
    a.add_argument("--auto", choices=["on", "off"], default=None)
    a.add_argument("--network", choices=["on", "off"], default=None)
    a.add_argument("--max-size-mb", type=int, default=None)
    a.add_argument("--allow-source", action="append", default=None,
                   help="允许下载的主机名（可重复；只对人开放）")
    a.add_argument("--backend", choices=["direct_http", "yt_dlp", "qbittorrent_webui"],
                   default=None)
    a.add_argument("--target-dir", default=None)
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("plan", help="下载计划：默认什么都不下，并说明为什么")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("backends", help="看看这台机器上有哪些下载通道可用")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("run", help="真的下载（默认 dry-run；要 --yes 才动手）")
    a.add_argument("--yes", action="store_true")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("qb-status", help="qBittorrent：进程 / WebUI 端口 / 配置在哪")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("start-qb", help="（重新）启动 qBittorrent 并等 WebUI 就绪（独立 profile）")
    a.add_argument("--port", type=int, default=0)
    a.add_argument("--save-path", default="")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("stop-qb", help="关掉 qBittorrent")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("qb-add", help="把一条 magnet/.torrent URL 交给 qBittorrent")
    a.add_argument("url")
    a.add_argument("--save-path", default="")
    a.add_argument("--json", action="store_true")
    a = dls.add_parser("qb-list", help="看 qBittorrent 现在在做什么")
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--json", action="store_true")

    gr = sub.add_parser("grant", help="常设授权：人给一次、有范围有上限、可撤销")
    grs = gr.add_subparsers(dest="sub", required=True)
    a = grs.add_parser("create", help="**只有人能建**（Agent 调用会被拒）")
    a.add_argument("kind", choices=["apple_music_playlist", "resource_download"])
    a.add_argument("--target", default="")
    a.add_argument("--weekly-cap", type=int, default=1)
    a.add_argument("--expires-at", default="")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = grs.add_parser("list")
    a.add_argument("--json", action="store_true")
    a = grs.add_parser("show")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")
    a = grs.add_parser("revoke")
    a.add_argument("id")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")

    ms = sub.add_parser("music", help="Apple Music 资料库导出（离线的那份底账）")
    mss = ms.add_subparsers(dest="sub", required=True)
    a = mss.add_parser("playlists", help="列出导出里的所有歌单与曲目数")
    a.add_argument("--path", default="")
    a.add_argument("--json", action="store_true")
    a = mss.add_parser("export", help="把一个歌单写成 markdown")
    a.add_argument("name")
    a.add_argument("--out", default="")
    a.add_argument("--path", default="")
    a.add_argument("--json", action="store_true")
    a = mss.add_parser("find", help="在本地导出里找一首歌（拿到 Apple id）")
    a.add_argument("title")
    a.add_argument("--artist", default="")
    a.add_argument("--path", default="")
    a.add_argument("--json", action="store_true")
    a = mss.add_parser("cache", help="缓存导出摘要（带来源与时间）")
    a.add_argument("--json", action="store_true")

    bg = sub.add_parser("bangumi", help="Bangumi 收藏（想看 / 在看 / 看过）")
    bgs = bg.add_subparsers(dest="sub", required=True)
    a = bgs.add_parser("import")
    a.add_argument("--path", default="")
    a.add_argument("--json", action="store_true")
    a = bgs.add_parser("show")
    a.add_argument("title")
    a.add_argument("--json", action="store_true")
    a = bgs.add_parser("list")
    a.add_argument("--status", default="")
    a.add_argument("--limit", type=int, default=40)
    a.add_argument("--json", action="store_true")
    a = bgs.add_parser("api-subject", help="按条目 id 查官方 API（集数/首播/评分）")
    a.add_argument("id", type=int)
    a.add_argument("--json", action="store_true")
    a = bgs.add_parser("enrich", help="给动画需求补上「共几集 / 首播日 / 评分」（写回条目）")
    a.add_argument("--limit", type=int, default=20)
    a.add_argument("--json", action="store_true")

    yc = sub.add_parser("yici", help="《每周推荐》导入 / 每周歌单 / 动画需求")
    ycs = yc.add_subparsers(dest="sub", required=True)
    a = ycs.add_parser("import")
    a.add_argument("--dir", default="")
    a.add_argument("--json", action="store_true")
    a = ycs.add_parser("weeks")
    a.add_argument("--json", action="store_true")
    a = ycs.add_parser("playlist", help="某一期的音乐 → 出歌单计划")
    a.add_argument("--week", default="")
    a.add_argument("--json", action="store_true")
    a = ycs.add_parser("anime", help="动画需求清单：已有 / 还缺 / 怎么拿")
    a.add_argument("--json", action="store_true")
    a.add_argument("--register-tv", action="store_true",
                   help="把配置里的动画落点（tv_anime_dir）登记为媒体库目录")
    a = ycs.add_parser("anime-source", help="给某个缺的作品挂一条来源链接（只有人能挂）")
    a.add_argument("title")
    a.add_argument("--url", required=True)
    a.add_argument("--authorization", default="authorized")
    a.add_argument("--json", action="store_true")

    wt = sub.add_parser("watch", help="盯歌单有没有更新（Example Playlist这类）")
    wts = wt.add_subparsers(dest="sub", required=True)
    a = wts.add_parser("add")
    a.add_argument("name")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = wts.add_parser("list")
    a.add_argument("--json", action="store_true")
    a = wts.add_parser("check")
    a.add_argument("name", nargs="?", default="")
    a.add_argument("--json", action="store_true")
    a = wts.add_parser("show")
    a.add_argument("name")
    a.add_argument("--json", action="store_true")
    a = wts.add_parser("rm")
    a.add_argument("name")
    a.add_argument("--json", action="store_true")
    a = wts.add_parser("export", help="把某个歌单的**当前快照**写成 markdown（真读自你的账号）")
    a.add_argument("name")
    a.add_argument("--out", default="")
    a.add_argument("--json", action="store_true")

    gw = sub.add_parser("gateway", help="助理对话的后端：问一次 / 看会话 / 看 Runtime")
    gws = gw.add_subparsers(dest="sub", required=True)
    a = gws.add_parser("ask", help="问一句（只读；真调模型，调不到就如实报）")
    a.add_argument("message")
    a.add_argument("--conversation", default="")
    a.add_argument("--request", default="", help="relevant_context_request：想让它看什么")
    a.add_argument("--allow-deterministic", action="store_true",
                   help="Runtime 不可用时，把规则摘要也作为 answer 返回（status=deterministic）")
    a.add_argument("--timeout", type=float, default=180.0)
    a.add_argument("--json", action="store_true")
    a = gws.add_parser("runtime", help="本机有没有可用的 Agent Runtime")
    a.add_argument("--json", action="store_true")
    a = gws.add_parser("conversations", help="看最近的对话")
    a.add_argument("--limit", type=int, default=10)
    a.add_argument("--json", action="store_true")
    a = gws.add_parser("show", help="看一轮对话的完整记录（含来源与证据）")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")

    dy = sub.add_parser("daily", help="2.3 晨报：昨日实际 vs 今日调整（只建议，不改你的日程）")
    dys = dy.add_subparsers(dest="sub", required=True)
    a = dys.add_parser("yesterday", help="昨天计划 vs 实际（含真·顺延次数）")
    a.add_argument("--day", default="")
    a.add_argument("--json", action="store_true")
    a = dys.add_parser("today", help="今天该做什么 + 调整建议")
    a.add_argument("--json", action="store_true")
    a = dys.add_parser("brief", help="完整晨报（昨日 + 今日 + 建议）")
    a.add_argument("--json", action="store_true")

    bp = sub.add_parser("briefing", help="真实早报/晚报产物、自动调度状态与手动生成")
    bps = bp.add_subparsers(dest="sub", required=True)
    a = bps.add_parser("show", help="按日期查询 MORNING/EVENING 简报")
    a.add_argument("kind", nargs="?", default="MORNING", choices=["MORNING", "EVENING"])
    a.add_argument("--date", default="")
    a.add_argument("--json", action="store_true")
    a = bps.add_parser("generate", help="手动生成一次（同日同类型幂等）")
    a.add_argument("kind", nargs="?", default="MORNING", choices=["MORNING", "EVENING"])
    a.add_argument("--date", default="")
    a.add_argument("--json", action="store_true")
    a = bps.add_parser("status", help="计划时间、下一次窗口与当前到期状态")
    a.add_argument("--json", action="store_true")

    df = sub.add_parser("draft", help="2.4 可编辑回复草稿（**永远只停在草稿**）")
    dfs = df.add_subparsers(dest="sub", required=True)
    a = dfs.add_parser("list")
    a.add_argument("--status", default="")
    a.add_argument("--json", action="store_true")
    a = dfs.add_parser("show")
    a.add_argument("id")
    a.add_argument("--json", action="store_true")
    a = dfs.add_parser("new", help="手写一份草稿（人或 Agent 都能起草）")
    a.add_argument("--to", default="")
    a.add_argument("--subject", default="")
    a.add_argument("--body", default="")
    a.add_argument("--kind", default="reply",
                   choices=["reply", "inquiry", "followup", "thanks", "note"])
    a.add_argument("--json", action="store_true")
    a = dfs.add_parser("edit", help="改草稿（会记下是谁改的）")
    a.add_argument("id")
    a.add_argument("--body", default="")
    a.add_argument("--append", default="")
    a.add_argument("--subject", default="")
    a.add_argument("--by", default="user")
    a.add_argument("--json", action="store_true")
    a = dfs.add_parser("status", help="推进状态（**只有人能改**）")
    a.add_argument("id")
    a.add_argument("--status", required=True, choices=["草稿", "待确认", "已复制", "已作废"])
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = dfs.add_parser("export", help="导出成 markdown（方便复制去发）")
    a.add_argument("id")
    a.add_argument("--out", default="")
    a.add_argument("--json", action="store_true")

    nf = sub.add_parser("notify", help="通知通道状态与待投递内容（通道未接：A15）")
    nfs = nf.add_subparsers(dest="sub", required=True)
    a = nfs.add_parser("status")
    a.add_argument("--json", action="store_true")
    a = nfs.add_parser("prepare", help="把最新晨报/晚报准备成一条待投递通知（不投递）")
    a.add_argument("kind", choices=["morning", "evening"])
    a.add_argument("--json", action="store_true")

    ct = sub.add_parser("contract", help="任务的完成条件（只有人能写；Agent 只能起草）")
    cts = ct.add_subparsers(dest="sub", required=True)
    a = cts.add_parser("set", help="给一个任务写完成条件")
    a.add_argument("ref", help="ext:cairn:task:<uuid> 或 uos:task:<id>")
    a.add_argument("--objective", default="")
    a.add_argument("--done", action="append", default=[], help="完成条件描述（可重复）")
    a.add_argument("--evidence", action="append", default=[],
                   help="需要的证据类型，例如 tests_passed / file_exists / user_confirmation（可重复）")
    a.add_argument("--deadline", default="")
    a.add_argument("--effort", type=float, default=None, help="预计投入小时数")
    a.add_argument("--policy", default="evidence_and_user",
                   choices=["evidence_only", "evidence_and_user"])
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = cts.add_parser("show", help="看一个任务的完成条件")
    a.add_argument("ref")
    a.add_argument("--json", action="store_true")
    a = cts.add_parser("list", help="已确认的完成条件")
    a.add_argument("--json", action="store_true")
    a = cts.add_parser("rm", help="删掉一个完成条件")
    a.add_argument("ref")

    sl = sub.add_parser("sleep", help="睡眠记录与感知排期（第一版：手动/文件，不接设备）")
    sls = sl.add_subparsers(dest="sub", required=True)
    a = sls.add_parser("add", help="手动补录一条（入睡/起床时间）")
    a.add_argument("--start", required=True, help="入睡时间，例如 2026-10-11 23:40")
    a.add_argument("--wake", required=True, help="起床时间，例如 2026-10-12 07:10")
    a.add_argument("--confidence", default="CONFIRMED")
    a.add_argument("--estimated", action="store_true", help="标成推断值（不参与基线）")
    a.add_argument("--note", default="")
    a.add_argument("--json", action="store_true")
    a = sls.add_parser("import", help="导入规范化文件（.json / .csv）")
    a.add_argument("path")
    a.add_argument("--json", action="store_true")
    a = sls.add_parser("list", help="最近记录")
    a.add_argument("-n", type=int, default=14)
    a.add_argument("--json", action="store_true")
    a = sls.add_parser("baseline", help="最近 7 天的稳健基线（中位数）")
    a.add_argument("--days", type=int, default=7)
    a.add_argument("--json", action="store_true")
    a = sls.add_parser("plan", help="今天的排期建议（只建议，不改日历）")
    a.add_argument("--days", type=int, default=7)
    a.add_argument("--json", action="store_true")

    wf = sub.add_parser("workflow", help="工作流运行器：跑一次、落账、幂等（蓝图 §5/§6）")
    wfs = wf.add_subparsers(dest="sub", required=True)
    a = wfs.add_parser("list", help="有哪些工作流已经能跑、哪些还没做")
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("run", help="跑一次工作流（带幂等键与 run 记录）")
    a.add_argument("name")
    a.add_argument("--scheduled-at", default="", help="计划时间（默认现在；同档只跑一次）")
    a.add_argument("--trigger", default="manual", help="manual / schedule / event / mail")
    a.add_argument("--isolate", action="store_true", help="在子进程里跑（超时能真杀掉）")
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--date", default="")
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("_exec", help="内部：子进程里真正执行的那一半")
    a.add_argument("name")
    a.add_argument("--scheduled-at", default="")
    a.add_argument("--date", default="")
    a.add_argument("--job-id", default="")
    a.add_argument("--trigger", default="isolated")
    a.add_argument("--next-run-at", default="")
    a.add_argument("--source", action="append", default=[])
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("runs", help="最近的运行记录（谁在什么时候跑过、成没成）")
    a.add_argument("-n", type=int, default=10)
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("show", help="看某一条运行的细节")
    a.add_argument("job_id")
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("runtime", help="运行控制面：活动会话、熔断与终止状态")
    a.add_argument("name", nargs="?", default="world_observation_loop")
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("receipts", help="查看尝试级只追加 Receipt")
    a.add_argument("name", nargs="?", default="world_observation_loop")
    a.add_argument("-n", type=int, default=20)
    a.add_argument("--json", action="store_true")
    a = wfs.add_parser("recover", help="显式开启一次手动恢复代次（不删除旧历史）")
    a.add_argument("name", nargs="?", default="world_observation_loop")
    a.add_argument("--reason", default="用户从 Runtime 页面要求手动恢复")
    a.add_argument("--principal", default="user")
    a.add_argument("--scheduled-at", default="")
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--json", action="store_true")

    a = sub.add_parser("context", help="取一个 Agent Context Packet")
    a.add_argument("request")
    a.add_argument("--limit", type=int, default=12)
    a.add_argument("--sync-policy", default=None)
    a.add_argument("--no-sync", action="store_true")
    a.add_argument("--domain", action="append", default=[])
    a.add_argument("--type", action="append", default=[])
    a.add_argument("--json", action="store_true")

    frp = sub.add_parser("freshness", help="状态与来源的新鲜度（State Freshness）")
    frp.add_argument("--json", action="store_true")

    tlp = sub.add_parser("timeline", help="「X 最近发生了什么？」——只由证据 + 会话拼出来")
    tlp.add_argument("query", nargs="?", default="")
    tlp.add_argument("--days", type=int, default=30)
    tlp.add_argument("--limit", type=int, default=40)
    tlp.add_argument("--json", action="store_true")

    se = sub.add_parser("session", help="Agent Session（刚才做了什么）")
    ses = se.add_subparsers(dest="sub", required=True)
    ses.add_parser("list")
    ses.add_parser("show").add_argument("id")
    a = ses.add_parser("tail")
    a.add_argument("-n", type=int, default=5)

    pr = sub.add_parser("propose", help="提议：Agent 不能直接写的东西（§6/§7）")
    prs = pr.add_subparsers(dest="sub", required=True)
    a = prs.add_parser("memory")
    a.add_argument("content")
    a.add_argument("--tier", default="semantic")
    a.add_argument("--tags", default="")
    a.add_argument("--key", default="")
    a = prs.add_parser("observation")
    a.add_argument("content")
    a.add_argument("--domain", default="general")
    a.add_argument("--tags", default="")
    for kind in ("fact", "preference", "goal", "constraint", "decision"):
        a = prs.add_parser(kind)
        a.add_argument("content")
        a.add_argument("--key", default="")
        a.add_argument("--domain", default="general")
        a.add_argument("--tags", default="")
    prs.add_parser("list")
    prs.add_parser("pending")
    prs.add_parser("confirm").add_argument("id")
    a = prs.add_parser("reject")
    a.add_argument("id")
    a.add_argument("--reason", default="")

    # ---- Phase 6：多设备 ----
    devs.add_parser("scope").add_argument("id")
    a = devs.add_parser("set-scope")
    a.add_argument("id")
    a.add_argument("--channels", default="")
    a.add_argument("--may-push", default="")
    a.add_argument("--may-execute", default="")
    a = devs.add_parser("token")
    a.add_argument("id")
    a = devs.add_parser("revoke")
    a.add_argument("id")
    a.add_argument("--reason", default="")
    devs.add_parser("queues")

    q = sub.add_parser("queue", help="设备离线队列（设备侧写、系统侧读）")
    qs = q.add_subparsers(dest="sub", required=True)
    a = qs.add_parser("push", help="设备侧：把一条本地事件排进队列（离线也能做）")
    a.add_argument("device_id")
    a.add_argument("--channel", required=True,
                   help="notes / reading_notes / task_inbox / documents / calendar")
    a.add_argument("--event", default="")
    a.add_argument("--data", default="{}")
    a.add_argument("--token", default="")
    a.add_argument("--at", default="")
    a = qs.add_parser("show")
    a.add_argument("device_id")
    a = qs.add_parser("pull", help="系统侧：把队列里待同步的事件变成证据")
    a.add_argument("device_id")

    cf = sub.add_parser("conflict", help="设备之间的冲突：列出与裁决（不静默覆盖）")
    cfs = cf.add_subparsers(dest="sub", required=True)
    cfs.add_parser("list")
    a = cfs.add_parser("resolve")
    a.add_argument("subject")
    a.add_argument("--strategy", default="timestamp", choices=["timestamp", "evidence", "user"])
    a.add_argument("--choose", default="", help="strategy=user 时要给证据 id")
    a.add_argument("--note", default="")

    rm = sub.add_parser("remote", help="通过 Pigeon 让设备执行（默认演练；真跑要批准）")
    rms = rm.add_subparsers(dest="sub", required=True)
    a = rms.add_parser("exec")
    a.add_argument("device_id")
    a.add_argument("action")
    a.add_argument("--params", default="{}")
    a.add_argument("--real", action="store_true", help="真的执行（需要 --approved）")
    a.add_argument("--approved", action="store_true")
    a = rms.add_parser("jobs")
    a.add_argument("device_id", nargs="?", default="")

    # ---- Phase 7：资源层 ----
    res = sub.add_parser("resource", help="资源层：跨来源查资源（只查询、不下载）")
    rs = res.add_subparsers(dest="sub", required=True)
    rs.add_parser("providers")
    a = rs.add_parser("search")
    a.add_argument("query", nargs="?", default="")
    a.add_argument("--provider", action="append", default=[])
    a.add_argument("--category", default="")
    a.add_argument("--limit", type=int, default=20)
    a = rs.add_parser("show")
    a.add_argument("provider")
    a.add_argument("resource_id")
    a = rs.add_parser("account")
    a.add_argument("provider", nargs="?", default="")
    a = rs.add_parser("options")
    a.add_argument("provider")
    a.add_argument("resource_id")
    a = rs.add_parser("bridge-ingest", help="把一页 HTML 交给桥（扩展/脚本都能用）")
    a.add_argument("--kind", required=True, choices=["torrents", "details", "usercp", "page"])
    a.add_argument("--url", required=True)
    a.add_argument("--file", default="")
    a.add_argument("--captured-at", default="")
    a.add_argument("--note", default="")
    a = rs.add_parser("bridge-init", help="生成 Edge 扩展使用的本地桥令牌与配置")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=3212)
    a.add_argument("--extension-dir", default="")
    a = rs.add_parser("bridge-serve", help="启动仅监听本机的浏览器桥接收服务")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=3212)
    a.add_argument("--extension-dir", default="")
    rs.add_parser("captures")

    # ---- 插件：附件自动归档 ----
    att = sub.add_parser("attach", help="插件：邮件附件按名称自动归位")
    atts = att.add_subparsers(dest="sub", required=True)
    a = atts.add_parser("rules")
    a.add_argument("--init", action="store_true", help="写一份默认规则文件")
    a.add_argument("--overwrite", action="store_true")
    a = atts.add_parser("plan", help="预演：会放到哪里（不动任何文件）")
    a.add_argument("--source", default="")
    a.add_argument("--limit", type=int, default=0)
    a = atts.add_parser("apply", help="真的归位")
    a.add_argument("--source", default="")
    a.add_argument("--limit", type=int, default=0)
    a.add_argument("--evidence", action="store_true", help="同时写一条证据（Phase 16）")
    atts.add_parser("pending")
    a = atts.add_parser("resolve")
    a.add_argument("id")
    a.add_argument("--to", dest="to_dir", required=True)
    a.add_argument("--name", default="")
    a = atts.add_parser("log")
    a.add_argument("-n", type=int, default=20)

    o = sub.add_parser("opp")
    os_ = o.add_subparsers(dest="sub", required=True)
    a = os_.add_parser("add")
    a.add_argument("title")
    a.add_argument("--source", default="user")
    a.add_argument("--deadline", default="")
    a.add_argument("--relevance", type=float, default=3)
    a.add_argument("--effort", type=float, default=3)
    a.add_argument("--value", type=float, default=3)
    a.add_argument("--fit", type=float, default=3)
    a.add_argument("--risk", type=float, default=3)
    a.add_argument("--basis", default="")
    a.add_argument("--tags", default="")
    os_.add_parser("list")
    a = os_.add_parser("show")
    a.add_argument("id")

    # 工具 / 权限 / 审计 / 成本
    tl = sub.add_parser("tools")
    tl.add_argument("sub", nargs="?", default="list")
    tr = sub.add_parser("tool")
    tr.add_argument("name")
    tr.add_argument("--payload", default="{}")
    tr.add_argument("--approval", default=None)

    pm = sub.add_parser("perm")
    pms = pm.add_subparsers(dest="sub", required=True)
    pms.add_parser("pending")
    for name in ("approve", "deny"):
        pms.add_parser(name).add_argument("id")

    au = sub.add_parser("audit")
    aus = au.add_subparsers(dest="sub", required=True)
    a = aus.add_parser("tail")
    a.add_argument("-n", type=int, default=10)
    a = aus.add_parser("explain")
    a.add_argument("-n", type=int, default=1)

    cd = sub.add_parser("cost")
    cd.add_argument("--session", default=None)
    cd.add_argument("--limit", type=float, default=50.0)
    cd.add_argument("--json", action="store_true")

    # 工作流
    a = sub.add_parser("morning")
    a.add_argument("--date", default="")
    a = sub.add_parser("evening")
    a.add_argument("--note", default="")
    a.add_argument("--commit-memory", action="store_true")
    sub.add_parser("weekly")
    a = sub.add_parser("plan")
    a.add_argument("target", nargs="?", default="")
    a.add_argument("--constraint", default="")
    a.add_argument("--hours", type=float, default=0.0)
    a = sub.add_parser("review")
    a.add_argument("target", nargs="?", default="")
    a = sub.add_parser("decision")
    a.add_argument("question")
    a = sub.add_parser("opportunity")
    a.add_argument("target", nargs="?", default="")

    # 编排器
    orc = sub.add_parser("ask")
    orc.add_argument("request")
    orc.add_argument("--execute", action="store_true")
    orc.add_argument("--approval", default=None)
    orc.add_argument("--write-memory", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_console()
    args = build_parser().parse_args(argv)
    cmd = args.cmd

    if cmd == "init":
        import pathlib
        d = pathlib.Path(args.data_dir).expanduser() if args.data_dir else config.data_dir()
        for sub in ("store", "audit", "outbox", "events", "inbox"):
            (d / sub).mkdir(parents=True, exist_ok=True)
        svc = build_services(d, with_adapters=False)
        added = _bootstrap_defaults(svc)
        print(f"已就绪。个人数据目录：{d}\n代码与个人数据是分开的 —— 导出/删除只要对这个目录做一次操作。")
        if added:
            print("已登记的自有来源（只读、范围仅限本系统自己的数据）："
                  + "、".join(added))
        print("要接外部来源（文件 / Git / 邮箱 / 日历）需要显式注册，见 SOURCE_REGISTRY.md。")
        return 0

    if cmd == "learning":
        return _learning_cmd(args)

    if cmd == "research":
        return _research_cmd(args)

    svc = _svc(args)

    if cmd == "status":
        state = svc.state.get()
        info = {
            "data_dir": str(config.data_dir()),
            "semester": state.get("semester"),
            "counts": {"context": len(svc.ctx.all()), "memory": len(svc.mem.all()),
                       "goals": len(svc.plan.col("goals").all()),
                       "projects": len(svc.plan.col("projects").all()),
                       "tasks_open": len(svc.plan.open_tasks()),
                       "opportunities": len(svc.opp.col.all()),
                       "pending_permissions": len(svc.gate.pending()),
                       "conflicts": len(svc.ctx.unresolved_conflicts()) + len(svc.mem.conflicts())},
            "cairn": (svc.cairn.health() if svc.cairn else {"ok": False}),
            "pigeon": {"available": bool(svc.pigeon and svc.pigeon.available)},
            "cost": cost.report(limit_cny=svc.cost_limit_cny),
            "state": state,
        }
        if args.json:
            _print(info)
        else:
            _print(svc.state.render())
            _print(f"\n数据目录：{info['data_dir']}\n"
                   f"context {info['counts']['context']} · memory {info['counts']['memory']} · "
                   f"goals {info['counts']['goals']} · projects {info['counts']['projects']} · "
                   f"open tasks {info['counts']['tasks_open']} · opportunities {info['counts']['opportunities']}")
            _print(cost.render(info["cost"]))
        return 0

    if cmd == "cost":
        r = cost.report(args.session, limit_cny=args.limit)
        _print(r if (args.json or getattr(args, "json", False)) else cost.render(r))
        return 0

    if cmd == "ctx":
        return _ctx(args, svc)
    if cmd == "mem":
        return _mem(args, svc)
    if cmd == "goal":
        if args.sub == "add":
            _print(svc.plan.add_goal(args.title, why=args.why, horizon=args.horizon))
        elif args.sub == "list":
            _print(svc.plan.col("goals").all())
        else:
            _print(svc.plan.record_outcome(args.id, args.evidence))
        return 0
    if cmd == "project":
        if args.sub == "add":
            _print(svc.plan.add_project(args.title, goal_id=args.goal, domain=args.domain))
        elif args.sub == "update":
            _print(svc.plan.log_project_update(args.id, args.text, memory=svc.mem))
        else:
            _print(svc.plan.col("projects").all())
        return 0
    if cmd == "task":
        if args.sub == "add":
            _print(svc.plan.add_task(args.title, project_id=args.project, due_at=args.due,
                                     priority=args.priority))
        elif args.sub == "done":
            _print(svc.plan.complete_task(args.id))
            svc.state.rebuild()
        elif args.sub == "duplicates":
            _print(svc.plan.duplicates())
        elif args.sub in ("evaluate", "why"):
            res = (svc.evaluator.apply(args.id) if getattr(args, "apply", False)
                   else svc.evaluator.evaluate(args.id))
            _print(res if args.json else svc.evaluator.render(res))
        else:
            _print(svc.plan.open_tasks())
        return 0
    if cmd == "source":
        return _source(args, svc)
    if cmd == "evidence":
        return _evidence(args, svc)
    if cmd == "device":
        return _device(args, svc)
    if cmd == "queue":
        return _queue_cmd(args, svc)
    if cmd == "conflict":
        return _conflict_cmd(args, svc)
    if cmd == "remote":
        return _remote_cmd(args, svc)
    if cmd == "resource":
        return _resource_cmd(args, svc)
    if cmd == "sync":
        if args.sub == "status":
            st = svc.sync.status()
            _print(st if args.json else _render_source_status(st))
        elif args.dry_run:
            r = svc.sync.sync(args.source or None, dry_run=True)
            _print(r if args.json else "\n".join(
                ["# 演练（没有写入任何证据）", *[f"- {s['source_id']}: {s['detail']}"
                                              for s in r["sources"]]])) 
        else:
            r = svc.sync.sync(args.source or None, apply_retention=args.retention)
            _print(r if args.json else svc.sync.render(r))
        return 0
    if cmd == "tablet":
        return _tablet_cmd(args, svc)
    if cmd == "observe":
        return _observe_cmd(args, svc)
    if cmd == "schedule":
        return _schedule_cmd(args, svc)
    if cmd == "event":
        if args.sub == "tail":
            _print(svc.events.tail(args.n))
        elif args.sub == "stats":
            _print(svc.events.stats())
        else:
            _print(svc.events.replay())
        return 0
    if cmd == "criteria":
        if args.sub == "show":
            _print(svc.criteria.get(args.task_id))
        elif args.sub == "clear":
            _print({"cleared": bool(svc.criteria.clear(args.task_id))})
        else:
            spec = json.loads(args.spec)
            if isinstance(spec, dict):
                spec = [spec]
            out = svc.criteria.set(args.task_id, spec)
            _print((out or {}).get("completion_criteria") if out else {"error": "没有这个任务"})
        return 0
    if cmd == "state":
        if args.sub == "verify":
            _print(svc.state.verify())
        elif args.sub == "repair":
            _print(svc.state.repair())
        else:
            svc.state.rebuild_full()
            _print(svc.state.render())
        return 0
    if cmd == "attach":
        return _attach(args, svc)
    if cmd == "freshness":
        from .protocol import freshness as fr
        info = fr.state_freshness(svc)
        _print(info if args.json else fr.render(info))
        return 0
    if cmd == "timeline":
        from .protocol import timeline as tl
        res = tl.build(svc, args.query, days=args.days, limit=args.limit)
        _print(res if args.json else tl.render(res))
        return 0
    if cmd == "api":
        return _api(args, svc)
    if cmd == "mcp":
        return _mcp(args, svc)
    if cmd == "integration":
        return _integration(args, svc)
    if cmd == "workflow":
        return _workflow(args, svc)
    if cmd == "sleep":
        return _sleep(args, svc)
    if cmd == "supervise":
        return _supervise(args, svc)
    if cmd == "focus":
        return _focus(args, svc)
    if cmd == "interests":
        return _interests(args, svc)
    if cmd == "library":
        return _library(args, svc)
    if cmd == "recommend":
        return _recommend(args, svc)
    if cmd == "playlist":
        return _playlist(args, svc)
    if cmd == "download":
        return _download(args, svc)
    if cmd == "grant":
        return _grant(args, svc)
    if cmd == "music":
        return _music(args, svc)
    if cmd == "bangumi":
        return _bangumi(args, svc)
    if cmd == "yici":
        return _yici(args, svc)
    if cmd == "watch":
        return _watch(args, svc)
    if cmd == "daily":
        return _daily(args, svc)
    if cmd == "briefing":
        return _briefing(args, svc)
    if cmd == "gateway":
        return _gateway(args, svc)
    if cmd == "draft":
        return _draft(args, svc)
    if cmd == "notify":
        return _notify(args, svc)
    if cmd == "contract":
        return _contract(args, svc)
    if cmd == "context":
        from .protocol import context_packet as cp
        from .protocol import freshness as fr
        policy = fr.SYNC_NEVER if args.no_sync else (args.sync_policy or fr.SYNC_IF_STALE)
        packet = cp.build(svc, args.request, domains=args.domain or None,
                          types=args.type or None, limit=args.limit, sync_policy=policy)
        _print(packet if args.json else cp.render(packet))
        return 0
    if cmd == "agent":
        return _agent(args, svc)
    if cmd == "session":
        return _session_cmd(args, svc)
    if cmd == "propose":
        return _propose(args, svc)
    if cmd == "opp":
        if args.sub == "add":
            _print(svc.opp.add(args.title, source=args.source, deadline=args.deadline,
                               relevance=args.relevance, effort=args.effort,
                               expected_value=args.value, fit=args.fit, risk=args.risk,
                               basis=args.basis,
                               tags=[t for t in args.tags.split(",") if t]))
        elif args.sub == "show":
            _print(svc.opp.render(args.id))
        else:
            _print([{**{k: o.get(k) for k in ("id", "title", "deadline", "status")},
                     "net": svc.opp.score(o)["net"]} for o in svc.opp.col.all()])
        return 0
    if cmd == "tools":
        _print(svc.registry.listing())
        return 0
    if cmd == "tool":
        _print(svc.registry.invoke(args.name, json.loads(args.payload),
                                   request=f"cli:tool {args.name}", approval_id=args.approval))
        return 0
    if cmd == "perm":
        if args.sub == "pending":
            _print(svc.gate.pending())
        elif args.sub == "approve":
            _print(svc.gate.approve(args.id))
        else:
            _print(svc.gate.deny(args.id))
        return 0
    if cmd == "audit":
        if args.sub == "tail":
            _print(svc.audit.tail(args.n))
        else:
            _print(svc.audit.explain_last(args.n))
        return 0
    if cmd in ("morning", "evening", "weekly", "plan", "review", "decision", "opportunity"):
        from . import workflows
        mod = getattr(workflows, {"plan": "plan", "review": "review", "decision": "decision",
                                  "opportunity": "opportunity"}.get(cmd, cmd))
        kwargs = {}
        if cmd == "morning":
            kwargs["date"] = args.date
        if cmd == "evening":
            kwargs["note"] = args.note
        if cmd == "plan":
            kwargs.update(target=args.target, constraint=args.constraint, hours=args.hours)
        if cmd == "review":
            kwargs["target"] = args.target
        if cmd == "decision":
            kwargs["question"] = args.question
        if cmd == "opportunity":
            tgt = args.target
            kwargs["opp_id"] = tgt if tgt.startswith("opp_") else ""
            kwargs["title"] = "" if tgt.startswith("opp_") else tgt
        res = mod.run(svc, **kwargs)
        if cmd == "evening" and getattr(args, "commit_memory", False):
            written = workflows.evening.commit_memory(svc, res["data"]["memory_candidates"])
            res["data"]["memory_committed"] = [w["id"] for w in written]
        _print(res["data"] if args.json else res["markdown"] + f"\n\n（已保存：{res['path']}）")
        return 0
    if cmd == "ask":
        orc = Orchestrator(svc)
        res = orc.handle(args.request, execute=args.execute, approval_id=args.approval,
                         write_memory=args.write_memory)
        if args.json:
            _print({"intent": res.intent, "recommendation": res.recommendation,
                    "options": res.options, "missing": res.missing_info,
                    "context_selected": [c["id"] for c in res.context_selected],
                    "steps": res.steps, "state_changed": res.state_changed,
                    "memory_written": res.memory_written})
        else:
            _print(res.report)
        return 0
    if cmd == "export":
        n = _export(svc, args.to)
        print(f"已导出 {n} 个文件 → {args.to}")
        return 0
    if cmd == "purge":
        if not args.yes:
            print("这会删除全部个人数据。确认请加 --yes")
            return 1
        n = _purge(svc, everything=bool(getattr(args, "all", False)))
        print(f"已清空 {n} 条记录（代码未动）"
              + ("，审计与简报也已删除。" if getattr(args, "all", False) else "；审计日志保留（要一起删加 --all）。"))
        return 0
    if cmd == "selftest":
        from .selftest import main as selftest_main
        return selftest_main([])
    return 2


def _ctx(args, svc) -> int:
    if args.sub == "add":
        item = ContextItem(type=args.type, content=args.content, key=args.key,
                           domain=args.domain, source=args.source, confidence=args.confidence)
        rec = svc.ctx.add(item)
        _print(rec)
        print(f"\n状态是否受影响：{svc.state.consider(rec)}", file=sys.stderr)
    elif args.sub == "list":
        _print(svc.ctx.by_type(args.type) if args.type else svc.ctx.all())
    elif args.sub == "confirm":
        _print(svc.ctx.confirm(args.id))
    elif args.sub == "stale":
        _print(svc.ctx.mark_stale(args.id))
    elif args.sub == "delete":
        _print({"deleted": svc.ctx.delete(args.id)})
    elif args.sub == "conflicts":
        _print(svc.ctx.unresolved_conflicts())
    elif args.sub == "import":
        _print(_import_context(svc, args.file))
    return 0


def _bootstrap_defaults(svc) -> list[str]:
    from .evidence.bootstrap import bootstrap_defaults
    return bootstrap_defaults(svc)


def _api(args, svc) -> int:
    """标准工具面：一次调用 / 批量（子进程协议）/ 列清单。"""
    from .protocol import tools as ptools
    if args.list:
        _print(ptools.tool_specs())
        return 0
    if args.batch:
        # 子进程协议：每行一个 {"tool","input","session","agent","request","approval_id"}
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                result = ptools.call(svc, req.get("tool", ""), req.get("input") or {},
                                     session_id=req.get("session", ""),
                                     agent=req.get("agent", "agent"),
                                     request=req.get("request", ""),
                                     approval_id=req.get("approval_id"))
            except Exception as exc:                                   # noqa: BLE001
                result = {"ok": False, "schema": "uos.tool_result.v1",
                          "error": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0
    if not args.tool:
        _print(ptools.tool_specs())
        return 0
    result = ptools.call(svc, args.tool, json.loads(args.payload), session_id=args.session,
                         agent=args.agent, request=f"api:{args.tool}",
                         approval_id=args.approval)
    _print(result if args.json else ptools.render(result))
    return 0


def _interests(args, svc) -> int:
    """兴趣标签：用户可改/可关/可删（Prompt 5 明确要求）。"""
    from .interests import InterestStore
    store = InterestStore(getattr(svc, "data_dir", None))
    if args.sub == "list":
        rows = store.all()
        _print(rows if args.json else
               (f"# 兴趣标签（{len(rows)} 个，在用 "
                f"{len([r for r in rows if r.get('status') != 'muted'])}）\n"
                + "\n".join(f"- [{r['kind']}] {r['label']}"
                            f"{'（已关）' if r.get('status') == 'muted' else ''}　`{r['id']}`"
                            for r in rows) or "（还没有标签；跑 `interests seed` 写入初始标签）"))
        return 0
    if args.sub == "add":
        try:
            rec = store.add(args.label, kind=args.kind, aliases=args.alias, weight=args.weight)
        except ValueError as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        _print(rec if args.json else f"已加入：{rec['label']}（{rec['kind']}）`{rec['id']}`")
        return 0
    if args.sub == "seed":
        rows = store.seed_if_empty()
        _print(rows if args.json else
               (f"已写入 {len(rows)} 个初始标签" if rows else "（已有标签，没动）"))
        return 0
    if args.sub in ("mute", "unmute"):
        rec = store.set_status(args.id, "muted" if args.sub == "mute" else "active")
        if not rec:
            _print({"ok": False, "error": f"没有这个标签：{args.id}"})
            return 2
        _print({"ok": True, "id": args.id, "status": rec["status"]})
        return 0
    ok = store.remove(args.id)
    _print({"ok": ok, "id": args.id})
    return 0 if ok else 2


def _library(args, svc) -> int:
    """统一资料库：看推荐、给反馈（状态变更会留历史）。"""
    from .media_library import MediaLibrary
    lib = MediaLibrary(getattr(svc, "data_dir", None))
    if args.sub == "list":
        rows = lib.by_status(args.status) if args.status else lib.all()
        rows = rows[: max(1, args.limit)]
        _print(rows if args.json else
               (f"# 资料库（{len(rows)} 条）\n" + "\n".join(
                   f"- [{r['status']}] {r['title']}"
                   + (f" — {r['artist']}" if r.get("artist") else "")
                   + f"　{r.get('availability') or ''}　`{r['id']}`" for r in rows)
                or "（空）"))
        return 0
    if args.sub == "stats":
        stats = lib.stats()
        _print(stats if args.json else
               f"# 资料库统计\n- 共 {stats['count']} 条　"
               + "、".join(f"{k} {v}" for k, v in stats["by_status"].items())
               + f"\n- 分类：" + "、".join(f"{k} {v}" for k, v in stats["by_kind"].items()))
        return 0
    rec = lib.set_status(args.id, args.status, note=args.note)
    if not rec:
        _print({"ok": False, "error": f"没有这条：{args.id}"})
        return 2
    _print(rec if args.json else f"已更新：{rec['title']} → {rec['status']}")
    return 0


def _gateway(args, svc) -> int:
    """助理对话后端（Sprint：交互闭环）。**只读**：不碰任务/日历/上下文。"""
    from . import gateway as gw_mod
    if args.sub == "runtime":
        info = gw_mod.detect_runtime()
        _print(info if args.json else
               (f"- Runtime：{'可用' if info.get('available') else '**不可用**'}"
                f"（{info.get('kind')}）\n- {info.get('detail')}"))
        return 0 if info.get("available") else 1
    if args.sub == "conversations":
        from .store import Collection
        store = Collection(gw_mod.conversations_path(getattr(svc, "data_dir", None)))
        rows = sorted(store.all(), key=lambda r: str(r.get("updated_at") or ""),
                      reverse=True)[: max(1, args.limit)]
        if args.json:
            _print(rows)
        elif not rows:
            _print("# 对话（0）\n- 还没有对话")
        else:
            _print("# 对话（最近 %d）\n" % len(rows)
                   + "\n".join(f"- {r['id']}：{len(r.get('turns') or [])} 轮，"
                               f"最后更新 {str(r.get('updated_at'))[:16]}　"
                               f"（{str((r.get('turns') or [{}])[-1].get('user_message'))[:40]}）"
                               for r in rows))
        return 0
    if args.sub == "show":
        from .store import Collection
        rec = Collection(gw_mod.conversations_path(getattr(svc, "data_dir", None))).get(args.id)
        if not rec:
            _print({"ok": False, "error": f"没有这个对话：{args.id}"})
            return 2
        if args.json:
            _print(rec)
            return 0
        lines = [f"# 对话 {rec['id']}（{len(rec.get('turns') or [])} 轮）"]
        for turn in rec.get("turns") or []:
            lines += ["", f"## 你：{turn.get('user_message')}",
                      f"- 状态：{turn.get('status')}　Runtime：{turn.get('agent_runtime')}"
                      f"　来源：{'、'.join(turn.get('relevant_sources') or []) or '（无）'}",
                      "", (turn.get("answer") or ("（没有回答：" + str(turn.get("error")) + "）"))]
        _print("\n".join(lines))
        return 0
    res = gw_mod.ask(svc, args.message, conversation_id=args.conversation,
                     relevant_context_request=args.request,
                     allow_deterministic=args.allow_deterministic,
                     timeout=args.timeout)
    if args.json:
        _print(res)
        return 0 if res["status"] == "ok" else 1
    head = {"ok": "✅ 模型回答", "deterministic": "⚙️ 规则摘要（非模型）",
            "runtime_unavailable": "❌ Runtime 不可用"}[res["status"]]
    lines = [f"{head}（runtime={res['agent_runtime']}，turn={res['turn_id']}）"]
    if res.get("answer"):
        lines += ["", res["answer"]]
    if res.get("error"):
        lines += ["", f"- 说明：{res['error']}"]
    if res.get("fallback"):
        lines += ["", "（下面是**规则摘要**，不是模型回答；要看它请加 --allow-deterministic）",
                  res["fallback"]["answer"]]
    lines += ["", f"- 来源：{'、'.join(res['relevant_sources']) or '（无）'}"
                  f"　证据：{'、'.join(res['evidence_ids']) or '（无）'}"]
    if res.get("unknowns"):
        lines += ["- 未知："] + [f"    - {u}" for u in res["unknowns"]]
    _print("\n".join(lines))
    return 0 if res["status"] in ("ok", "deterministic") else 1


def _daily(args, svc) -> int:
    """2.3 晨报：昨日实际 vs 今日调整（**只建议，绝不自己改你的日程**）。"""
    """2.3 晨报：昨日实际 vs 今日调整（**只建议，绝不自己改你的日程**）。"""
    from . import daily_review as dr
    if args.sub == "yesterday":
        res = dr.yesterday(svc, day=args.day)
        if args.json:
            _print(res)
        else:
            lines = [f"# 昨天（{res['day']}）实际",
                     f"- 计划 {res['numbers']['计划']}｜完成 {res['numbers']['完成']}"
                     f"｜没做 {res['numbers']['没做']}｜顺延过 {res['numbers']['顺延过']}"
                     f"｜专注 {res['numbers']['专注段']} 段/{res['numbers']['专注分钟']} 分钟"]
            lines += [f"- ✅ {r['title']}" for r in res["completed"][:10]]
            lines += [f"- ⬜ {r['title']}（{r['status']}，截止 {r.get('due') or '—'}）"
                      for r in res["missed"][:10]]
            if res["postponed"]:
                lines.append("- 被顺延过的：")
                lines += [f"    - {r['title']}：{r['times']} 次（{r['from']} → {r['to']}）"
                          for r in res["postponed"]]
            if res["unknowns"]:
                lines += ["- 不知道的事："] + [f"    - {u}" for u in res["unknowns"]]
            _print("\n".join(lines))
        return 0 if res.get("ok") else 1
    if args.sub == "today":
        res = dr.today(svc)
        _print(res if args.json else
               (f"# 今天（{res['day']}）\n"
                + ("**已逾期**：\n" + "\n".join(f"- {r['title']}（{r['due']}）"
                                                for r in res["overdue"])
                   if res["overdue"] else "- 没有逾期")
                + ("\n**今天到期**：\n" + "\n".join(f"- {r['title']}"
                                                    for r in res["due_today"])
                   if res["due_today"] else "\n- 今天没有到期任务")
                + ("\n\n## 调整建议（只是建议）\n" + "\n".join(
                    f"- **{s['kind']}**：{'、'.join(s['target'])}\n"
                    f"    - 为什么：{s['why']}\n    - 怎么做：{s['how']}"
                    for s in res["suggestions"]) if res["suggestions"] else "")))
        return 0 if res.get("ok") else 1
    res = dr.brief(svc)
    _print(res if args.json else res["markdown"])
    return 0


def _briefing(args, svc) -> int:
    from . import briefings

    if args.sub == "status":
        result = briefings.schedule_status(getattr(svc, "data_dir", None))
        _print(result if args.json else (
            "# 简报调度\n"
            f"- 模式：{result['trigger_mode']}\n"
            f"- 早报：{result['schedule']['morning']}｜晚报：{result['schedule']['evening']}\n"
            f"- 当前到期：{len(result['due_now'])} 项\n"
            + "\n".join(f"- 下次 {row['kind']}：{row['scheduled_at']}"
                        for row in result["next_slots"])))
        return 0
    if args.sub == "generate":
        rec = briefings.generate_now(svc, args.kind, target_date=args.date)
        if args.json:
            _print(rec)
        else:
            _print(f"# {args.kind} 生成：{rec.get('status')}")
            _print(f"- run_id: {rec.get('job_id') or '（幂等命中旧运行）'}")
            _print(f"- briefing_id: {rec.get('briefing_id') or '（见查询）'}")
            _print(f"- report: {rec.get('report_path') or '（无）'}")
        return 0 if rec.get("status") in ("done", "skipped") else 1
    target_date = args.date or ""
    record = briefings.BriefingStore(getattr(svc, "data_dir", None)).query(
        args.kind, target_date or dt.datetime.now(briefings.LOCAL_TZ).date().isoformat())
    if args.json:
        _print(record)
    else:
        _print(f"# {record['kind']} · {record['target_date']} · {record['status']}")
        _print(f"- generated_at: {record.get('generated_at') or '—'}")
        _print(f"- generation_run_id: {record.get('generation_run_id') or '—'}")
        if record.get("summary"):
            _print(f"- {record['summary']}")
        for item in record.get("top_items") or []:
            _print(f"- {item.get('title')}：{item.get('why')} → {item.get('next_step')}")
        for unknown in record.get("unknowns") or []:
            _print(f"- 不知道：{unknown}")
    return 0 if record.get("status") != briefings.FAILED else 1


def _draft(args, svc) -> int:
    """2.4 可编辑回复草稿：能改、能导出，但**永远只停在草稿**。"""
    from .drafts import DraftStore, render as render_draft
    store = DraftStore(getattr(svc, "data_dir", None))
    if args.sub == "list":
        rows = store.by_status(args.status) if args.status else store.all()
        _print(rows if args.json else
               (f"# 草稿（{len(rows)} 份）\n" + "\n".join(render_draft(r) for r in rows)
                if rows else "# 草稿（0 份）\n- （还没有；有临近机会时晚报会自动起草）"))
        return 0
    if args.sub == "new":
        try:
            rec = store.create(kind=args.kind, to=args.to, subject=args.subject,
                               body=args.body, by="user", source="cli")
        except ValueError as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        _print(rec if args.json else f"已起草：{rec.get('subject') or rec['kind']}　`{rec['id']}`")
        return 0
    rec = store.get(args.id)
    if not rec:
        _print({"ok": False, "error": f"没有这份草稿：{args.id}"})
        return 2
    if args.sub == "show":
        _print(rec if args.json else store.to_markdown(args.id))
        return 0
    if args.sub == "edit":
        updated = store.edit(args.id, body=args.body, append=args.append,
                             subject=args.subject, by=args.by)
        _print({"ok": bool(updated), "id": args.id,
                "length": len(updated["body"]) if updated else 0})
        return 0
    if args.sub == "status":
        try:
            updated = store.set_status(args.id, args.status, by="user", note=args.note)
        except (PermissionError, ValueError) as exc:
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 2
        _print({"ok": bool(updated), "id": args.id,
                "status": updated["status"] if updated else ""})
        return 0
    out = args.out or str(pathlib.Path(config.data_dir()) / "outbox"
                          / f"draft-{args.id}.md")
    target = pathlib.Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(store.to_markdown(args.id), encoding="utf-8")
    _print({"ok": True, "path": str(target)} if args.json else f"已导出：{target}")
    return 0


def _notify(args, svc) -> int:
    """通知通道：准备内容（**不投递** —— 通道未接，A15）。"""
    from . import daily_review as dr
    from . import evening as ev
    if args.sub == "status":
        plan = {"cairn_email_digest": "Cairn 本来就在发（07:00 / 21:00）—— 用不用它挂 UOS 内容由你定",
                "cairn_today_card": "Phase 10A 已能显示 UOS 卡片（只读）",
                "uos_outbox": "可以准备现成内容（`notify prepare`），但**不投递**",
                "connected": False, "decision": "A15"}
        _print(plan if args.json else
               ("# 通知通道\n"
                + "\n".join(f"- {k}：{v}" for k, v in plan.items() if k != "connected")
                + "\n- **有没有接上：没有**（等你选哪条路）"))
        return 0
    if args.kind == "morning":
        res = dr.brief(svc)
        title = f"晨报 · {res['data']['today']['day']}"
    else:
        res = ev.brief(svc)
        title = f"晚报 · {res['data']['evidence']['day']}"
    out = ev.outbox_payload(args.kind, title, res["markdown"].splitlines())
    _print(out if args.json else
           (f"已准备：{out['path']}\n- 投递：**没有**（通道未接，A15；"
            f"`delivered=false` 就是实话）"))
    return 0


def _playlist_login(args, svc) -> int:
    """写入两份令牌 → 立刻用官方接口自检（**不打印令牌内容**）。"""
    from . import apple_music as am
    saved = am.save_credentials(args.dev_token, args.user_token,
                               storefront=args.storefront,
                               data_dir=getattr(svc, "data_dir", None))
    if not saved.get("ok"):
        _print({"ok": False, "error": saved.get("reason")})
        return 2
    check = am.client_for(getattr(svc, "data_dir", None)).verify()
    out = {"saved": {k: v for k, v in saved.items() if k != "path"}, "verify": check}
    if args.json:
        _print(out)
    else:
        _print("- 凭据已写入本地文件；内容不会被打印\n"
               f"- 自检：{'✅ ' if check.get('ok') else '❌ '}{check.get('reason')}")
    return 0 if check.get("ok") else 1


def _playlist_howto() -> str:
    """给"怎么拿到两串令牌"的一段可复制说明（浏览器控制台一行）。"""
    return "\n".join([
        "# 怎么拿到 Apple Music 的两份令牌（2 分钟）",
        "",
        "1. 浏览器打开 https://music.apple.com/ 并确认**已登录你的账号**",
        "   （如果页面是英文/日文商店，就先把页面切到音乐的首页，能播放即可）",
        "2. 按 F12 打开开发者工具 → 切到 **Console（控制台）** 标签",
        "3. 粘贴下面这一行、回车：",
        "",
        '   JSON.stringify({developer_token: MusicKit.getInstance().developerToken,'
        ' user_token: MusicKit.getInstance().musicUserToken})',
        "",
        "4. 会打印一行 JSON，形如",
        '   {"developer_token":"eyJhbGciOi…","user_token":"Ae…"}',
        "   把**整行**发给我（或自己填进 personal/secrets/apple_music.json）",
        "",
        "5. 如果不巧 MusicKit 没暴露（回 undefined），就用兜底办法：",
        "   开发者工具 → **Network** → 刷新页面 → 随便点一首歌开始播放 →",
        "   找 `api.music.apple.com` 的请求 → Request Headers 里的",
        "   `Authorization: Bearer …`（这是**开发者令牌**）和",
        "   `Music-User-Token: …`（这是**用户令牌**）—— 各复制冒号后面的那串。",
        "",
        "拿到之后你可以直接给我，我执行：",
        "   python run.py playlist login --dev-token \"…\" --user-token \"…\"",
        "它会写完立刻自检；通了就能：读你的歌单（含「Example Playlist」）、监测它有没有更新、",
        "把《每周推荐》那一期建成歌单、往歌单里加曲目。",
    ])


def _playlist_status(svc) -> dict:
    """凭据 + 自检 + 歌单总览。**一眼看还缺什么。**"""
    from . import apple_music as am
    from .watchers import WatchStore
    shape = am.credentials_shape(getattr(svc, "data_dir", None))
    out: dict = {"credentials": shape, "verify": None, "playlists": None,
                 "watch": [r.get("name") for r in
                           WatchStore(getattr(svc, "data_dir", None)).all()]}
    if not shape["ok"]:
        out["next"] = "python run.py playlist howto（拿令牌）→ playlist login（存令牌）"
        return out
    client = am.client_for(getattr(svc, "data_dir", None))
    out["verify"] = client.verify()
    if out["verify"].get("ok"):
        res = client._call("GET", "/v1/me/library/playlists", params={"limit": 100})
        if res.get("ok"):
            rows = (res["data"] or {}).get("data") or []
            names = [(r.get("attributes") or {}).get("name") for r in rows]
            out["playlists"] = {"count": len(rows), "names": names[:40],
                                "has_ai_bu_shi_er": any("Example Playlist" in str(n) for n in names)}
    return out


def _music(args, svc) -> int:
    """Apple Music 资料库导出（离线底账）：列歌单 / 写 markdown / 查 Apple id。"""
    """Apple Music 资料库导出（离线底账）：列歌单 / 写 markdown / 查 Apple id。"""
    from . import music_library as ml
    if args.sub == "playlists":
        loaded = ml.load(getattr(args, "path", ""))
        if not loaded["ok"]:
            _print({"ok": False, "error": loaded["reason"]})
            return 1
        rows = [{"playlist": name, "tracks": len(items)}
                for name, items in sorted(loaded["playlists"].items(),
                                          key=lambda kv: -len(kv[1]))]
        _print(rows if args.json else
               (f"# 导出里的歌单（共 {loaded['count']} 首）\n"
                + "\n".join(f"- {r['playlist']}：{r['tracks']} 首" for r in rows)
                + f"\n- 来源：`{loaded['path']}`（导出时间 {loaded['exported_at']}）"))
        return 0
    if args.sub == "export":
        out = args.out or str(pathlib.Path(config.data_dir()) / "reports" / "music"
                              / f"{args.name}.md")
        res = ml.export_markdown(args.name, out, path=args.path)
        _print(res if args.json else
               (f"已写出：{res['path']}（{res['bytes']} 字节）" if res["ok"]
                else f"**没写成**：导出里没有「{args.name}」"))
        return 0 if res["ok"] else 1
    if args.sub == "find":
        hit = ml.resolve(args.title, args.artist, path=args.path)
        _print(hit if args.json else
               (f"{hit['title']} — {hit['artist']}　《{hit['album']}》"
                f"　Apple id = {hit['apple_id']}（{hit['how']}）" if hit
                else f"本地导出里没有「{args.title}」"))
        return 0 if hit else 1
    res = ml.cache(getattr(svc, "data_dir", None))
    _print(res if args.json else
           (f"已缓存：{res.get('cache')}\n- 来源：{res.get('source')}"
            f"（导出时间 {res.get('exported_at')}）\n- 歌单：{res.get('playlists')}"
            if res.get("ok") else f"**没缓存**：{res.get('reason')}"))
    return 0 if res.get("ok") else 1


def _bangumi(args, svc) -> int:
    """Bangumi 收藏：判断一部番该不该下、下完算不算补上。"""
    from . import bangumi as bgm
    if args.sub == "import":
        res = bgm.import_json(getattr(svc, "data_dir", None), args.path)
        _print(res if args.json else
               (f"已导入 {res['imported']} 条（库内 {res['store_count']} 条）\n"
                f"- 分布：{res['by_status']}\n- 来源：{res['source']}" if res.get("ok")
                else f"**没导入**：{res.get('reason')}"))
        return 0 if res.get("ok") else 1
    if args.sub == "api-subject":
        from . import bangumi_api
        res = bangumi_api.subject(args.id)
        if args.json:
            _print(res)
        elif res.get("ok"):
            _print(f"- {res.get('name_cn') or res.get('name')}（{res.get('name')}）\n"
                   f"- 首播 {res.get('air_date') or '?'}｜共 {res.get('eps') or '?'} 集"
                   f"｜评分 {res.get('score') or '?'}")
        else:
            _print(f"**查不到**：{res.get('reason')}")
        return 0 if res.get("ok") else 1
    if args.sub == "enrich":
        from . import bangumi_api
        res = bangumi_api.enrich_demand(getattr(svc, "data_dir", None), limit=args.limit)
        if args.json:
            _print(res)
        else:
            lines = [f"- 补上 {res['counts']['补上']} 部、没查到 {res['counts']['没查到']} 部"]
            lines += [f"- ✅ {r['title']}：共 {r['eps'] or '?'} 集"
                      f"（首播 {r['air_date'] or '?'}，评分 {r['score'] or '?'}）"
                      for r in res["enriched"][:12]]
            lines += [f"- ⬜ {r['title']}：{r['why']}" for r in res["unknown"][:6]]
            _print("\n".join(lines))
        return 0
    store = bgm.BangumiStore(getattr(svc, "data_dir", None))
    if args.sub == "show":
        item = store.find(args.title)
        _print(item if args.json else bgm.render(item))
        return 0 if item else 1
    rows = store.by_status(args.status) if args.status else store.all()
    rows = rows[: max(1, args.limit)]
    _print(rows if args.json else
           (f"# Bangumi（{len(rows)} 条）\n" + "\n".join(bgm.render(r) for r in rows)))
    return 0


def _yici(args, svc) -> int:
    """《每周推荐》：导入 / 每周歌单计划 / 动画需求。"""
    from . import yici as yc
    if args.sub == "import":
        res = yc.import_dir(getattr(svc, "data_dir", None), args.dir)
        _print(res if args.json else
               (f"# 导入完成：{len(res['weeks'])} 期\n"
                + "\n".join(f"- {w['date']}：音乐 {w['music']} · 动画 {w['anime']}"
                            for w in res["weeks"])
                + f"\n- 库内：音乐 {res['store']['music']} · 动画 {res['store']['anime']}"))
        return 0 if res.get("ok") else 1
    if args.sub == "weeks":
        store = yc.YiCiStore(getattr(svc, "data_dir", None))
        weeks = sorted({r.get("week") for r in store.all() if r.get("week")})
        rows = [{"week": w,
                 "music": len([r for r in store.by_kind("music") if r.get("week") == w]),
                 "anime": len([r for r in store.by_kind("anime") if r.get("week") == w])}
                for w in weeks]
        _print(rows if args.json else
               (f"# 已导入的期（{len(rows)}）\n"
                + "\n".join(f"- {r['week']}：音乐 {r['music']} · 动画 {r['anime']}"
                            for r in rows)))
        return 0
    if args.sub == "playlist":
        data = yc.music_playlist(getattr(svc, "data_dir", None), week=args.week)
        if not data.get("ok"):
            _print({"ok": False, "error": data.get("reason")})
            return 1
        from .external_writes import plan_playlist_from_tracks
        out = plan_playlist_from_tracks(svc, name=data["playlist_name"],
                                        tracks=data["tracks"],
                                        reason=f"《每周推荐》{data['week']} 那一期")
        if args.json:
            _print({**out, "week": data["week"]})
            return 0
        if not out.get("ok"):
            _print(f"**出不了计划**：{out.get('reason')}")
            return 1
        plan = out["plan"]
        _print(f"# 每周推荐歌单计划（{data['week']}）\n"
               f"- 计划名：{plan['target']}（{plan['payload']['track_count']} 首，"
               f"其中 {plan['payload'].get('with_id')} 首已有 Apple id）\n"
               f"- 还需要联网搜 id 的：{data['need_catalog_search']} 首\n"
               f"- 状态：{plan['status']}｜approval {plan['approval']}｜"
               f"executed {plan['executed']}　`{plan['id']}`\n"
               f"- 下一步：`python run.py playlist auto {plan['id']} --allow-network`"
               f"（要先配凭据 + 常设授权）")
        return 0
    if args.sub == "anime-source":
        try:
            res = yc.attach_source(getattr(svc, "data_dir", None), title=args.title,
                                   url=args.url, authorization=args.authorization)
        except (PermissionError, ValueError) as exc:
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 2
        _print(res if args.json else
               (f"已给「{res['title']}」挂上来源（{res['authorization']}）\n"
                f"- 下一步：`python run.py download run --yes`（会过五道前置条件）"
                if res.get("ok") else f"**没挂上**：{res.get('reason')}"))
        return 0 if res.get("ok") else 1
    register = yc.register_tv_dir(getattr(svc, "data_dir", None)) if args.register_tv else None
    status = yc.anime_status(getattr(svc, "data_dir", None))
    _print({**status, "register": register} if args.json else _render_anime(status, register))
    return 0


def _render_anime(status: dict, register: dict | None) -> str:
    lines = [f"# 动画需求清单（共 {status['summary']['总需求']} 部："
             f"已有 {status['summary']['已有']}，缺 {status['summary']['缺']}）"]
    if register:
        lines.append(f"- 动画落点 `{register.get('path')}` 登记："
                     f"{'新加进媒体库目录' if register['added'] else '已在目录里'}"
                     f"（{'存在' if register['exists'] else '**不存在**'}）")
    lines.append(f"- 扫了 {status['scanned']} 个文件；目录：{'、'.join(status['dirs'])}")
    for row in status["items"]:
        mark = "✅ 已有" if row["have"] else "⬜ 缺"
        bgm = row.get("bangumi") or {}
        lines.append(f"- {mark} **{row['title']}**"
                     + (f"（{len(row.get('variants') or [])} 种写法）" if row.get("variants") else "")
                     + (f"　BGM:{bgm.get('status')}"
                        + (f"/{bgm['ep_status']} 集" if bgm.get("ep_status") else "")
                        if bgm else "")
                     + f"　首提 {row.get('first_week')}"
                     + (f"　{row['file_count']} 个文件" if row["have"] else "")
                     + (f"\n     ↳ {row['how']}" if not row["have"] else ""))
    lines.append("\n- 说明：清单来自《每周推荐》里提到过的作品；「缺」的那些"
                 "**没有可用来源**就不会自己下 —— 要么你把链接挂上"
                 "（`yici anime-source`），要么先把下载器/浏览器桥打开。")
    return "\n".join(lines)


def _watch(args, svc) -> int:
    """盯歌单更新（Example Playlist这类）：有变化才留证据。"""
    from . import apple_music as am
    from . import watchers as wt
    store = wt.WatchStore(getattr(svc, "data_dir", None))
    if args.sub == "add":
        try:
            rec = store.add(args.name, note=args.note, by="user")
        except (PermissionError, ValueError) as exc:
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 2
        _print(rec if args.json else
               f"已登记监测：{rec['name']}（快照为空，第一次 check 会记下基线）　`{rec['id']}`")
        return 0
    if args.sub == "list":
        rows = store.all()
        _print(rows if args.json else
               ("# 在盯的歌单（%d）\n" % len(rows)
                + "\n".join(f"- {r['name']}：快照 {len(r.get('snapshot') or [])} 首，"
                            f"上次检查 {str(r.get('checked_at'))[:16]}"
                            f"（变化记录 {len(r.get('changes') or [])} 次）" for r in rows)
                if rows else "# 在盯的歌单（0）\n- （还没有；`watch add Example Playlist`）"))
        return 0
    if args.sub == "show":
        rec = store.by_name(args.name)
        _print(rec if args.json else
               (f"# {rec['name']}\n- 快照 {len(rec.get('snapshot') or [])} 首\n"
                f"- 上次检查：{rec.get('checked_at')}\n"
                f"- 历史变化：{rec.get('changes') or '（还没有）'}" if rec
                else f"没有在盯「{args.name}」"))
        return 0 if rec else 2
    if args.sub == "rm":
        rec = store.by_name(args.name)
        ok = store.remove(rec["id"]) if rec else False
        _print({"ok": ok, "name": args.name})
        return 0 if ok else 2
    if args.sub == "export":
        rec = store.by_name(args.name)
        if not rec:
            _print({"ok": False, "error": f"没有在盯「{args.name}」"})
            return 2
        out = args.out or str(pathlib.Path(config.data_dir()) / "reports" / "music"
                              / f"{args.name}.md")
        target = pathlib.Path(out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(wt.to_markdown(rec), encoding="utf-8")
        _print({"ok": True, "path": str(target),
                "tracks": len(rec.get("snapshot") or [])} if args.json
               else f"已写出：{target}（{len(rec.get('snapshot') or [])} 首，"
                    f"读自你的账号）")
        return 0
    targets = [store.by_name(args.name)] if args.name else store.all()
    targets = [t for t in targets if t]
    if not targets:
        _print({"ok": False, "error": f"没有在盯「{args.name}」"})
        return 2
    client = am.client_for(getattr(svc, "data_dir", None))
    results = [wt.check(svc, t["id"], client=client) for t in targets]
    if args.json:
        _print(results)
    else:
        _print("# 歌单检查\n" + "\n".join(wt.render(r) for r in results))
    return 0 if all(r.get("ok") for r in results) else 1


def _recommend(args, svc) -> int:
    """每周兴趣推荐：只读 + 只提案（写只写进 UOS 自己的资料库）。"""
    from . import recommend as rec
    catalog = None
    if not args.no_catalog:
        catalog = _catalog_client(svc)
    result = rec.weekly(svc, week=args.week, music_cap=args.music_cap,
                        video_cap=args.video_cap, write=not args.no_write, catalog=catalog)
    _print(result if args.json else rec.render(result))
    return 0


def _catalog_client(svc):
    """有凭据就给一个只读的目录客户端；没有就返回 None（并让推荐流程如实说明）。"""
    from . import apple_music as am
    if not am.credentials_shape(getattr(svc, "data_dir", None))["ok"]:
        return None
    return am.client_for(getattr(svc, "data_dir", None))


def _playlist(args, svc) -> int:
    """对外写入（Prompt 5 第 5 步）：计划可以自动出，执行要你批一次。"""
    from . import external_writes as ew
    store = ew.WritePlanStore(getattr(svc, "data_dir", None))
    if args.sub == "plan":
        out = ew.plan_playlist(svc, name=args.name)
        if args.json:
            _print(out)
        elif not out["ok"]:
            _print(f"**出不了计划**：{out['reason']}")
        else:
            plan = out["plan"]
            _print(f"# 歌单计划（**还没建，也不会自动建**）\n"
                   f"- 名字：{plan['target']}\n"
                   f"- 曲目：{plan['payload'].get('track_count')} 首\n"
                   f"- 状态：{plan['status']}　`{plan['id']}`\n"
                   f"- 下一步：批准后执行（RED，一次一用）→ "
                   f"`python run.py playlist approve {plan['id']}`\n"
                   + (f"- 跳过的：{len(out['skipped'])} 条（来源未验证）\n"
                      if out.get("skipped") else ""))
        return 0 if out["ok"] else 1
    if args.sub == "list":
        rows = store.all()
        if args.json:
            _print(rows)
        elif rows:
            _print("# 写入计划（%d 份）\n" % len(rows)
                   + "\n".join(f"- [{r['status']}] {r['kind']} → {r['target']}"
                               f"　`{r['id']}`" for r in rows))
        else:
            _print("# 写入计划（0 份）\n- （还没有计划；先 `playlist plan`）")
        return 0
    if args.sub == "show":
        rec = store.get(args.id)
        if not rec:
            _print({"ok": False, "error": f"没有这份计划：{args.id}"})
            return 2
        _print(rec if args.json else
               (f"# {rec['kind']} → {rec['target']}\n"
                f"- 状态：{rec['status']}（approval={rec['approval']}，"
                f"executed={rec['executed']}）\n"
                f"- 曲目：{', '.join(t['title'] for t in rec['payload'].get('tracks') or [])}\n"
                f"- 历史：" + "；".join(f"{h['to']}（{h['note']}）"
                                        for h in rec.get("history") or []) or "-"))
        return 0
    if args.sub == "credentials":
        creds = ew.apple_music_credentials(getattr(svc, "data_dir", None))
        from . import apple_music as am
        shape = am.credentials_shape(getattr(svc, "data_dir", None))
        _print(shape if args.json else
               (f"- 令牌：{'两个都在' if shape['ok'] else '**没配齐**'}"
                f"（developer={shape['developer_token']} user={shape['user_token']}）\n"
                f"- 店面：{shape['storefront']}\n"
                f"- 位置：{shape['path']}\n"
                f"- {shape['reason'] or '内容不会被打印、不会被写进任何报告'}"))
        return 0 if creds["ok"] else 1
    if args.sub == "login":
        return _playlist_login(args, svc)
    if args.sub == "howto":
        text = _playlist_howto()
        _print({"steps": text.splitlines()} if args.json else text)
        return 0
    if args.sub == "status":
        res = _playlist_status(svc)
        if args.json:
            _print(res)
            return 0 if res["credentials"]["ok"] else 1
        lines = [f"- 凭据：{'配齐了' if res['credentials']['ok'] else '**还没配**'}"
                 f"（{res['credentials']['reason'] or '两个都在'}）"]
        if res.get("verify"):
            lines.append(f"- 自检：{'✅ ' if res['verify'].get('ok') else '❌ '}"
                         f"{res['verify'].get('reason')}")
        if res.get("playlists"):
            pl = res["playlists"]
            lines.append(f"- 你的资料库歌单：{pl['count']} 个"
                         f"（含「Example Playlist」：{'是' if pl['has_ai_bu_shi_er'] else '没有找到'}）")
            lines.append("  " + "、".join(str(n) for n in pl["names"][:12]))
        if res.get("watch"):
            lines.append(f"- 正在监测的歌单：{'、'.join(res['watch'])}")
        if res.get("next"):
            lines.append(f"- 下一步：{res['next']}")
        _print("\n".join(lines))
        return 0 if res["credentials"]["ok"] else 1
    if args.sub == "verify":
        from . import apple_music as am
        out = am.client_for(getattr(svc, "data_dir", None)).verify()
        _print(out if args.json else
               (f"- {'✅ 令牌可用' if out.get('ok') else '❌ 令牌不可用'}："
                f"{out.get('reason')}"))
        return 0 if out.get("ok") else 1
    if args.sub == "auto":
        from . import apple_music as am
        client = None
        if args.allow_network:
            client = am.client_for(getattr(svc, "data_dir", None))
        out = ew.execute_auto(svc, args.id, allow_network=args.allow_network, client=client)
        _print(out if args.json else _render_execute({"execute": out}))
        return 0 if out.get("ok") else 1
    rec = store.get(args.id)
    if not rec:
        _print({"ok": False, "error": f"没有这份计划：{args.id}"})
        return 2
    if args.sub == "reject":
        store.set_status(args.id, "已拒绝", note=args.note or "用户拒绝")
        _print({"ok": True, "id": args.id, "status": "已拒绝"})
        return 0
    # approve：先申请 RED 批准（一次一用），再尝试执行
    first = ew.execute(svc, args.id)
    if first.get("need_approval"):
        req = first.get("request_id")
        svc.gate.approve(req, by="user")            # 你在命令行里点这一下 = 你的确认
        second = ew.execute(svc, args.id, approval_id=req,
                            allow_network=args.allow_network)
        out = {"approval": {"request_id": req, "fingerprint": first.get("fingerprint")},
               "execute": second}
        _print(out if args.json else _render_execute(out))
        return 0 if second.get("ok") else 1
    _print(first if args.json else _render_execute({"execute": first}))
    return 0 if first.get("ok") else 1


def _render_execute(out: dict) -> str:
    ex = out.get("execute") or {}
    lines = []
    if out.get("approval"):
        lines.append(f"- 已批准：`{out['approval']['request_id']}`（指纹 {out['approval']['fingerprint'][:12]}…，一次一用）")
    if ex.get("ok"):
        lines.append("- **已经执行**：" + str(ex.get("reason") or "成功"))
    else:
        lines.append("- **没有执行**：" + str(ex.get("reason") or "未知原因"))
    for key, label in (("need_credentials", "缺凭据"), ("need_client", "缺客户端"),
                       ("need_network", "默认不联网"), ("need_approval", "等批准")):
        if ex.get(key):
            lines.append(f"- 卡在：{label}")
    if ex.get("prepared_request"):
        lines.append("- 预演请求（**没有发出去**）："
                     + json.dumps(ex["prepared_request"], ensure_ascii=False)[:400])
    return "\n".join(lines)


def _download(args, svc) -> int:
    """对外写入（Prompt 5 第 6 步）：策略默认全关，只有人能开。"""
    from . import external_writes as ew
    from . import downloaders as dl
    if args.sub in ("qb-status", "start-qb", "stop-qb", "qb-add", "qb-list"):
        return _qb(args, svc)
    policy = ew.DownloadPolicy(getattr(svc, "data_dir", None))
    if args.sub == "policy":
        changes = {}
        if args.auto is not None:
            changes["auto_download"] = args.auto == "on"
        if args.network is not None:
            changes["network"] = args.network
        if args.max_size_mb is not None:
            changes["max_size_mb"] = args.max_size_mb
        if args.allow_source is not None:
            changes["allowed_sources"] = args.allow_source
        if args.backend is not None:
            changes["backend"] = args.backend
        if args.target_dir is not None:
            changes["target_dir"] = args.target_dir
        if changes:
            cur = policy.set(by="user", **changes)
        else:
            cur = policy.get()
        _print(cur if args.json else
               ("# 下载策略（**默认全关**，只有人能改）\n"
                f"- auto_download：{cur['auto_download']}\n"
                f"- network：{cur['network']}\n"
                f"- max_size_mb：{cur['max_size_mb']}\n"
                f"- backend：{cur['backend']}\n"
                f"- target_dir：{cur['target_dir'] or dl.default_target_dir(getattr(svc, 'data_dir', None))}\n"
                f"- allowed_sources：{cur['allowed_sources'] or '（空 —— 一条都下不了）'}"))
        return 0
    if args.sub == "backends":
        rows = dl.detect_backends()
        _print(rows if args.json else
               ("# 下载通道\n" + "\n".join(
                   f"- [{'可用' if r['available'] else '不可用'}] {r['id']}（{r['title']}）：{r['detail']}"
                   for r in rows)))
        return 0
    if args.sub == "run":
        items = _download_candidates(svc)
        out = dl.run(svc, items, dry_run=not args.yes)
        if args.json:
            _print(out)
        else:
            lines = ["# 下载" + ("（dry-run：**没动手**）" if out["dry_run"] else "（真跑）"),
                     f"- 结论：{out['reason']}"]
            for row in out["checked"]:
                lines.append(f"- [{'通过' if row['ok'] else '跳过'}] {row.get('title')}"
                             f"　{row['reason']}")
            for row in out["done"]:
                lines.append(f"- [{'成功' if row.get('ok') else '失败'}] {row.get('title')}"
                             f"　{row.get('reason')}")
            if out.get("library_hint"):
                lines.append("- " + out["library_hint"])
            _print("\n".join(lines))
        return 0
    out = ew.plan_downloads(svc)
    _print(out if args.json else
           ("# 下载计划\n"
            f"- 能不能执行：{'能' if out['executable'] else '**不能**'}\n"
            f"- 为什么：{out['reason']}\n"
            f"- 下载器：{out['client']['detail']}\n"
            f"- 候选：{len(out['candidates'])} 条（**没有一条被下载**）"))
    return 0


def _qb(args, svc) -> int:
    """qBittorrent 控制面：状态 / 启动 / 关闭 / 提交 / 列表。

    **它自己的配置与口令都不进本系统** —— 我们只在自己那份独立 profile 里写配置，
    口令落在 `personal/secrets/qbittorrent.json` 或那份 profile 的 `secrets.txt`。
    """
    from . import qbittorrent as qb
    data = getattr(svc, "data_dir", None)
    if args.sub == "qb-status":
        conf = qb.settings(data)
        info = {"running": qb.is_running(), "pids": qb.app_pids(),
                "ports": qb.listening_ports(), "webui_port": qb.webui_port(),
                "profile": conf["profile"], "config_dir": conf["config_dir"],
                "port_config": conf["port"], "exe": conf["exe"],
                "credentials": qb.load_credentials(data)["ok"]}
        _print(info if args.json else
               (f"- 进程：{'在跑' if info['running'] else '**没在跑**'}"
                f"（pid {info['pids'] or '—'}）\n"
                f"- 监听端口：{info['ports'] or '（没有）'}\n"
                f"- 认出的 WebUI 端口：{info['webui_port'] or '（没有应答）'}\n"
                f"- 独立 profile：{info['profile']}\n"
                f"- 口令：{'已在本地配好' if info['credentials'] else '**还没配**'}"
                f"（`download start-qb` 会生成一份）"))
        return 0 if info["webui_port"] else 1
    if args.sub == "start-qb":
        conf = qb.settings(data)
        port = args.port or conf["port"]
        save = args.save_path or conf["save_path"] or ""
        prepared = qb.write_profile_config(conf["profile"], port=port, username="uos",
                                           save_path=save, exe=conf["exe"])
        secret_file = pathlib.Path(prepared["secrets"])
        password = ""
        for line in secret_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("password="):
                password = line.split("=", 1)[1]
        qb.write_secrets(data, username="uos", password=password, port=port,
                         profile=conf["profile"], save_path=save)
        out = qb.start(data, port=port)
        _print(out if args.json else
               (f"- {'✅ WebUI 就绪' if out.get('ok') else '❌ 没起来'}："
                f"端口 {out.get('port') or '—'}\n"
                f"- 配置目录：{prepared['config_dir']}\n"
                f"- 口令文件：{prepared['secrets']}（内容不会被打印）"
                + ("" if out.get("ok") else f"\n- 原因：{out.get('reason')}"
                   f"　当前端口：{out.get('ports')}")))
        return 0 if out.get("ok") else 1
    if args.sub == "stop-qb":
        qb._ps("Stop-Process -Name qbittorrent -Force -ErrorAction SilentlyContinue")
        time.sleep(3)
        still = qb.is_running()
        qb.clear_lock(qb.settings(data)["profile"])
        _print({"ok": not still, "still_running": still})
        return 0 if not still else 1
    creds = qb.load_credentials(data)
    port = qb.webui_port()
    if not port:
        _print({"ok": False, "error": "WebUI 没在应答；先 `download start-qb`"})
        return 1
    session = qbittorrent_login(qb, port, creds)
    if not session.get("ok"):
        _print({k: v for k, v in session.items() if k != "call"})
        return 1
    if args.sub == "qb-add":
        dest = pathlib.Path(args.save_path or qb.settings(data)["save_path"] or
                            pathlib.Path(config.data_dir()) / "downloads")
        out = qbittorrent_add(qb, session, args.url, dest)
    else:
        out = qbittorrent_list(qb, session, args.limit)
    _print(out if args.json else _render_qb(args.sub, out))
    return 0 if out.get("ok") else 1


def qbittorrent_login(qb, port: int, creds: dict) -> dict:
    """登录（把 downloaders 里那份 cookie-aware 会话拿过来复用）。"""
    from .downloaders import qbittorrent_session
    return qbittorrent_session(f"http://127.0.0.1:{port}",
                               username=creds.get("username", ""),
                               password=creds.get("password", ""))


def qbittorrent_add(qb, session: dict, url: str, dest) -> dict:
    from .downloaders import qbittorrent_add as add
    return add(session, url, dest)


def qbittorrent_list(qb, session: dict, limit: int) -> dict:
    from .downloaders import qbittorrent_list as listing
    return listing(session, limit=limit)


def _render_qb(sub: str, out: dict) -> str:
    if sub == "qb-list":
        rows = out.get("items") or []
        if not rows:
            return f"- qBittorrent 里现在没有任务（共 {out.get('count', 0)} 条）"
        return "\n".join(f"- [{r.get('state')}] {r.get('name')}"
                         f"（{float(r.get('progress') or 0) * 100:.0f}%，→ {r.get('save_path')}）"
                         for r in rows)
    return ("- ✅ 已提交给 qBittorrent" if out.get("ok")
            else f"- ❌ 没提交成：{out.get('reason')}")


def _download_candidates(svc) -> list[dict]:
    """候选 = 资料库里"待审阅且不在本地"的条目（来源与授权照实带过去）。"""
    from .media_library import MediaLibrary
    lib = MediaLibrary(getattr(svc, "data_dir", None))
    return [{"title": r.get("title"), "url": r.get("url") or "",
             "authorization": r.get("authorization") or "unknown",
             "item_id": r.get("id")}
            for r in lib.all()
            if r.get("status") == "待审阅" and r.get("availability") != "本地已有"
            and r.get("url")]


def _grant(args, svc) -> int:
    """常设授权：**人**给一次、有范围有上限、可撤销。Agent 只能读。"""
    from .grants import GrantStore
    store = GrantStore(getattr(svc, "data_dir", None))
    if args.sub == "create":
        try:
            rec = store.create(args.kind, target=args.target, weekly_cap=args.weekly_cap,
                               expires_at=args.expires_at, by="user", note=args.note)
        except (PermissionError, ValueError) as exc:
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 2
        _print(rec if args.json else
               (f"已建常设授权：{rec['kind']} → {rec['target'] or '（所有目标）'}"
                f"　每周上限 {rec['weekly_cap']}　`{rec['id']}`"
                + (f"　到期 {rec['expires_at']}" if rec["expires_at"] else "　（不过期）")))
        return 0
    if args.sub == "list":
        rows = store.all()
        _print(rows if args.json else
               ("# 常设授权（%d 条）\n" % len(rows)
                + "\n".join(f"- [{'已撤销' if r.get('revoked_at') else '有效'}] {r['kind']}"
                            f" → {r.get('target') or '（所有目标）'}"
                            f"　本周已用 {store.uses_this_week(r['id'])}/{r['weekly_cap']}"
                            f"　`{r['id']}`" for r in rows)
                if rows else "# 常设授权（0 条）\n- （没有：所有对外写入都会停下来等你批）"))
        return 0
    rec = store.get(args.id)
    if not rec:
        _print({"ok": False, "error": f"没有这条授权：{args.id}"})
        return 2
    if args.sub == "revoke":
        store.revoke(args.id, by="user", note=args.note)
        _print({"ok": True, "id": args.id, "revoked": True})
        return 0
    _print(rec if args.json else
           (f"# {rec['kind']} → {rec.get('target') or '（所有目标）'}\n"
            f"- 每周上限：{rec['weekly_cap']}（本周已用 {store.uses_this_week(rec['id'])}）\n"
            f"- 到期：{rec.get('expires_at') or '（不过期）'}\n"
            f"- 撤销：{rec.get('revoked_at') or '（未撤销）'}\n"
            f"- 用过的次数：{len(rec.get('uses') or [])}"))
    return 0


def _focus(args, svc) -> int:
    """专注时段复盘（Prompt 3 前半）：读 Cairn、抓快照、要一句话确认。"""
    from . import focus as focus_mod
    store = focus_mod.FocusStore(getattr(svc, "data_dir", None))
    if args.sub == "sessions":
        view = focus_mod.cairn_focus(svc)
        _print(view if args.json else
               (f"# Cairn 里的专注记录：{len(view['items'])} 条\n"
                + ("\n".join(f"- {str(r.get('started_at'))[:16]} → "
                             f"{str(r.get('ended_at') or '进行中')[:16]}　{r.get('label') or ''}"
                             for r in view["items"]) or "（没有记录）")
                if view.get("available") else f"**没取到**：{view.get('reason')}"))
        return 0 if view.get("available") else 1
    if args.sub == "capture":
        res = focus_mod.capture(svc, store=store)
        _print(res if args.json else focus_mod.render(res))
        return 0 if res.get("ok") else 1
    if args.sub == "show":
        rec = store.get(args.ref)
        if not rec:
            _print({"ok": False, "error": f"没有这个时段的复盘：{args.ref}"})
            return 2
        _print(rec if args.json else focus_mod.render_session(rec))
        return 0
    try:
        res = focus_mod.check_in(svc, args.ref, args.note,
                                 task_ref=args.task, store=store)
    except (KeyError, ValueError) as exc:
        _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return 2
    _print(res if args.json else
           f"已记录你的说明（{res['verdict']}）：{res['user_checkin']}"
           + (f"\n任务：{res['task_ref']}" if res.get("task_ref") else "")
           + (f"\n证据：{res['evidence_id']}（{res['evidence_event']}）"
              if res["evidence_id"] else "")
           + (f"\n证据写入失败：{res['evidence_error']}" if res.get("evidence_error") else "")
           + "\n任务状态未改动。")
    return 0


def _supervise(args, svc) -> int:
    """任务监督（参考文档 Prompt 3）：只读 Cairn、只写 UOS 自己的账。"""
    from . import supervision as sup
    result = sup.supervise(svc, limit=args.limit, days=args.days)
    _print(result if args.json else sup.render(result))
    return 0


def _contract(args, svc) -> int:
    """完成条件的写入面：**只有人能写**（`by="user"`），Agent 只能起草。"""
    from .task_contracts import POLICIES, TaskContractStore
    store = TaskContractStore(getattr(svc, "data_dir", None))
    if args.sub == "set":
        # 2026-10-16：`--evidence` 支持两种写法 ——
        #   `--evidence tests_passed`                     只判"有没有这类证据"
        #   `--evidence '{"kind":"file_exists","params":{"path__endswith":"lib/x.mjs"}}'`  精确判某一份
        # 后者才会走确定性判定（证据按 related_task 挂上任务，不靠标题词）。
        criteria, required = [], []
        for desc in args.done or []:
            criteria.append({"description": desc})
        for item in args.evidence or []:
            text = str(item).strip()
            if text.startswith("{"):
                try:
                    data = json.loads(text)
                except json.JSONDecodeError as exc:
                    _print({"ok": False, "error": f"--evidence 不是合法 JSON：{exc}"})
                    return 2
                if not isinstance(data, dict) or not data.get("kind"):
                    _print({"ok": False, "error": "--evidence 的 JSON 里必须带 kind"})
                    return 2
                required.append(data)
                criteria.append({"kind": data["kind"],
                                 "description": data.get("description") or f"需要证据：{data['kind']}"})
            else:
                required.append(text)
                criteria.append({"kind": text, "description": f"需要证据：{text}"})
        try:
            rec = store.set(args.ref, by="user", objective=args.objective,
                            definition_of_done=criteria, deadline=args.deadline,
                            estimated_effort_hours=args.effort,
                            required_evidence=required,
                            permitted_completion_policy=args.policy, note=args.note)
        except (ValueError, PermissionError) as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        _print(rec if args.json else
               f"已写入完成条件：{rec['ref']}\n"
               f"- 完成条件 {len(rec.get('definition_of_done') or [])} 条"
               f"　证据要求 {len(rec.get('required_evidence') or [])} 项"
               f"　策略 {rec.get('permitted_completion_policy')}")
        return 0
    if args.sub == "show":
        rec = store.get(args.ref)
        if not rec:
            _print({"ok": False, "error": f"这个任务还没有完成条件：{args.ref}"})
            return 2
        _print(rec if args.json else
               f"# {rec['ref']}\n- 目标：{rec.get('objective') or '（未写）'}\n"
               f"- 完成条件：{rec.get('definition_of_done') or '（未写）'}\n"
               f"- 需要的证据：{rec.get('required_evidence') or '（未写）'}\n"
               f"- 策略：{rec.get('permitted_completion_policy')}\n"
               f"- 状态：{rec.get('status')}"
               + ("\n- ⚠ 策略已不受支持：请用 contract set 重新确认"
                  if rec.get("permitted_completion_policy")
                  and rec.get("permitted_completion_policy") not in POLICIES
                  else "")
               + (f"\n- 草案 {len(rec.get('drafts') or [])} 份待确认"
                  if (rec.get("drafts") or []) else ""))
        return 0
    if args.sub == "list":
        rows = [r for r in store.all() if r.get("status") == "confirmed"]
        _print(rows if args.json else
               f"# 已确认的完成条件（{len(rows)} 个）\n" + "\n".join(
                   f"- {r['ref']}　{(r.get('objective') or '')[:40]}" for r in rows)
               or "（还没有）")
        return 0
    ok = store.remove(args.ref)
    _print({"ok": ok, "ref": args.ref})
    return 0 if ok else 2


def _sleep(args, svc) -> int:
    """睡眠第一版：手动补录 + 规范化文件导入；**不接设备**（参考文档 Prompt 1）。"""
    from . import sleep as sleep_mod
    store = sleep_mod.SleepStore(getattr(svc, "data_dir", None))
    if args.sub == "add":
        try:
            rec = store.add(sleep_start=args.start, wake_time=args.wake,
                            confidence=args.confidence, is_estimated=args.estimated,
                            note=args.note)
        except ValueError as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        _print(rec if args.json else
               f"已记录：{rec['sleep_start'][:16]} → {rec['wake_time'][:16]}"
               f"（{rec['duration_hours']} h，来源 {rec['source']}"
               f"{'，推断值' if rec['is_estimated'] else ''}）")
        return 0
    if args.sub == "import":
        try:
            res = store.import_file(args.path)
        except (OSError, ValueError) as exc:
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 2
        _print(res if args.json else
               f"导入完成：{res['imported']} 条"
               + (f"，跳过 {len(res['skipped'])} 条（{res['skipped'][0]['why']}…）"
                  if res["skipped"] else ""))
        return 0
    if args.sub == "list":
        rows = store.all()[-max(1, args.n):]
        _print(rows if args.json else "\n".join(
            f"- {r['wake_date']}　{r['sleep_start'][11:16]}→{r['wake_time'][11:16]}"
            f"　{r['duration_hours']} h　{r['source']}"
            f"{'　[推断]' if r.get('is_estimated') else ''}" for r in rows) or "（还没有记录）")
        return 0
    if args.sub == "baseline":
        base = sleep_mod.baseline(store, days=args.days)
        _print(base if args.json else sleep_mod.render_baseline(base))
        return 0
    plan = sleep_mod.plan_adjustment(store, days=args.days)
    _print(plan if args.json else sleep_mod.render_plan(plan))
    return 0


def _workflow(args, svc) -> int:
    """工作流运行器（Phase B1）。它自己做幂等、超时、落账与证据，不做业务。"""
    from . import workflow_runner
    from .workflow_runs import WorkflowRunStore
    from .workflow_runtime import WorkflowRuntimeStore
    if args.sub == "list":
        info = workflow_runner.list_workflows()
        if args.json:
            _print(info)
        else:
            _print("# 已能跑的工作流")
            for name in info["implemented"]:
                _print(f"- {name}")
            _print("\n# 还没做的（按参考文档的顺序）")
            for name, why in info["not_yet"].items():
                _print(f"- {name}：{why}")
        return 0
    if args.sub == "_exec":
        # 子进程里真正干活的那一半：只产出结果，不写 run 账（父进程写）
        try:
            svc._workflow_context = {
                "name": args.name,
                "job_id": args.job_id,
                "scheduled_at": args.scheduled_at,
                "trigger": args.trigger,
                "next_run_at": args.next_run_at,
                "observation_source_ids": list(args.source or []),
            }
            if args.next_run_at:
                svc._observation_next_run_at = args.next_run_at
            try:
                res = workflow_runner.WORKFLOWS[args.name](svc, date=args.date)
            finally:
                try:
                    delattr(svc, "_workflow_context")
                except AttributeError:
                    pass
                try:
                    delattr(svc, "_observation_next_run_at")
                except AttributeError:
                    pass
            _print({"ok": True, "name": args.name, "report_path": res.get("report_path") or "",
                    "markdown": res.get("markdown") or "", "data": res.get("data") or {},
                    "briefing_id": res.get("briefing_id") or "",
                    "actions_proposed": list(res.get("actions_proposed") or []),
                    "tools_called": list(res.get("tools_called") or [])})
            return 0
        except Exception as exc:                                     # noqa: BLE001
            _print({"ok": False, "name": args.name, "error": f"{type(exc).__name__}: {exc}"})
            return 1
    if args.sub == "run":
        try:
            rec = workflow_runner.run(svc, args.name, scheduled_at=args.scheduled_at,
                                      trigger=args.trigger, isolate=args.isolate,
                                      timeout_sec=args.timeout, date=args.date)
        except ValueError as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        if args.json:
            _print(rec)
        else:
            store = WorkflowRunStore(svc.data_dir)
            _print(store.render(rec))
            if rec.get("markdown"):
                _print("\n（报告已落到 outbox：%s）" % rec.get("report_path"))
        return 0 if rec.get("status") in ("done", "skipped") else 1
    if args.sub == "runtime":
        runtime = WorkflowRuntimeStore(svc.data_dir).projection(args.name)
        _print(runtime if args.json else (
            f"# Workflow Runtime · {args.name}\n"
            f"- 状态：{runtime['status']}\n"
            f"- 熔断：{runtime['circuit_state']}（连续失败 {runtime['consecutive_failures']} 次）\n"
            f"- 当前尝试：{(runtime.get('active') or {}).get('attempt_ref') or '—'}\n"
            f"- 上次 Receipt：{(runtime.get('last_receipt') or {}).get('receipt_ref') or '—'}\n"
            f"- 进程终止：{runtime.get('process_termination')}\n"
            f"- 手动恢复可用：{'是' if runtime.get('manual_recovery_available') else '否'}\n"
            f"- 说明：{runtime.get('failure_summary') or '—'}"
        ))
        return 0
    if args.sub == "receipts":
        rows = WorkflowRuntimeStore(svc.data_dir).receipts_tail(args.name, args.n)
        _print(rows if args.json else "\n".join(
            f"- {r.get('attempt_number')} [{r.get('status')}] "
            f"{r.get('failure_code') or '-'} · {r.get('termination_state')} · "
            f"{r.get('receipt_ref')}" for r in rows
        ))
        return 0
    if args.sub == "recover":
        try:
            rec = workflow_runner.run(
                svc, args.name,
                scheduled_at=args.scheduled_at or "",
                trigger="manual_recovery", isolate=True, timeout_sec=args.timeout,
                managed=True, manual_recovery=True,
                recovery_reason=args.reason, principal=args.principal,
            )
        except Exception as exc:  # noqa: BLE001
            _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return 1
        _print(rec if args.json else (
            f"# 手动恢复 {args.name}\n"
            f"- 状态：{rec.get('status')}\n"
            f"- 新尝试：{(rec.get('attempt_receipt') or {}).get('attempt_ref') or '—'}\n"
            f"- Receipt：{(rec.get('attempt_receipt') or {}).get('receipt_ref') or '—'}\n"
            f"- 熔断：{(rec.get('runtime') or {}).get('circuit_state') or '—'}\n"
            f"- 错误：{rec.get('error') or '—'}"
        ))
        return 0 if rec.get("status") in ("done", "skipped") else 1
    store = WorkflowRunStore(svc.data_dir)
    if args.sub == "runs":
        rows = store.tail(args.n)
        if args.json:
            _print(rows)
        else:
            _print(f"# 最近 {len(rows)} 次工作流运行")
            for row in rows:
                _print(f"- [{row.get('status')}] {row.get('workflow_name')}"
                       f"　计划 {row.get('scheduled_at')}　{row.get('note') or ''}"
                       f"　{row.get('report_path') or ''}")
        return 0
    # show
    hit = next((r for r in store.merged() if r.get("job_id") == args.job_id), None)
    if not hit:
        _print({"ok": False, "error": f"没有这条运行记录：{args.job_id}"})
        return 2
    _print(hit if args.json else store.render(hit))
    return 0


def _integration(args, svc) -> int:
    """显示层只读面（Phase 10A）。

    只认白名单里的视图名；参数只有 `--id` / `--task` / `--subject` / `--limit`
    （形状还会再校验一次）—— **不接受任何路径、命令或工具名**。
    """
    from . import integration
    sub = args.sub
    if sub == "views":
        _print({"schema": "uos.integration.views.v1", "views": list(integration.VIEWS),
                "source": "University OS",
                "note": "这是白名单：适配器与 CLI 都只认这几个名字"})
        return 0
    if sub == "install-cairn":
        from . import integration_install
        plan = integration_install.install(getattr(args, "cairn", "") or "", apply=args.apply,
                                           force=getattr(args, "force", False))
        _print(plan if args.json else integration_install.render(plan))
        return 0 if plan.get("ok") else 1
    if sub == "uninstall-cairn":
        from . import integration_install
        plan = integration_install.uninstall(getattr(args, "cairn", "") or "", apply=args.apply)
        _print(plan if args.json else integration_install.render(plan))
        return 0 if plan.get("ok") else 1
    if sub == "snapshot-tasks":
        from . import integration_snapshot
        res = integration_snapshot.snapshot_tasks(svc)
        _print(res if args.json else integration_snapshot.render(res))
        return 0 if res.get("ok") else 1
    if sub == "postponements":
        from . import integration_snapshot
        res = integration_snapshot.postponements()
        if args.json:
            _print(res)
        else:
            rows = res.get("rows") or []
            _print(f"# 顺延分析：{res['tasks']} 个任务被观察过，其中 {res['with_changes']} 个改过截止日期")
            for row in rows[:12]:
                if row["due_changes"]:
                    _print(f"- 改了 {row['due_changes']} 次：{row['title']}"
                           f"　（观察 {row['observed_days']} 天，时间线 {row['due_timeline']}）")
            if not res.get("with_changes"):
                _print("（还没有观察到改期 —— 快照要连续跑几天才有意义）")
            _print("\n" + res["note"])
        return 0
    try:
        payload = integration.build(svc, sub,
                                    evidence_id=getattr(args, "evidence_id", "") or "",
                                    task=getattr(args, "task", "") or "",
                                    subject=getattr(args, "subject", "") or "",
                                    limit=getattr(args, "limit", None))
    except (ValueError, KeyError) as exc:
        _print({"ok": False, "schema": "uos.integration.error.v1",
                "source": "University OS", "error": str(exc)})
        return 2
    _print(payload if args.json else integration.render(payload))
    return 0


def _mcp(args, svc) -> int:
    """Agent Adapter：清单 / MCP 服务端 / 端到端演练。"""
    from .adapters.agent import manifest, mcp_server, smoke
    if args.sub == "manifest":
        tools = manifest.build()
        if args.json:
            _print(tools)
        else:
            _print(f"# Agent Adapter 工具清单：{len(tools)} 个（权限档来自 tool registry，不是另写一份）")
            for t in tools:
                required = (t["inputSchema"].get("required") or [])
                one_of = [g.get("required") or [] for g in (t["inputSchema"].get("anyOf") or [])]
                _print(f"- **{t['name']}**　[{t['_meta']['uos.permission']}]　{t['description']}")
                props = list((t["inputSchema"].get("properties") or {}))
                _print("    入参：" + (", ".join(f"{p}*" if p in required else p
                                              for p in props) or "（无）")
                       + "　（* = 必填"
                       + ("；" + " / ".join("、".join(g) for g in one_of) + " 至少给一个"
                          if one_of else "") + "）")
            _print("\n在这台机器上把服务端挂给外部 Agent：")
            _print("  python run.py mcp serve     # stdio，换行分隔的 JSON-RPC 2.0")
            _print("  python run.py mcp serve --read-only   # 只读白名单边界")
        return 0
    if args.sub == "smoke":
        record = smoke.run_smoke(keep=args.keep)
        _print(record if args.json else smoke.render(record))
        return 0 if record["ok"] else 1
    return mcp_server.cli_serve(getattr(args, "data_dir", None), agent=args.agent,
                                read_only=bool(getattr(args, "read_only", False)))


def _agent(args, svc) -> int:
    from .protocol import pipeline
    actions = [json.loads(x) for x in (args.action or [])]
    res = pipeline.run(svc, args.request, agent=args.agent, session_id=args.session,
                       sync_policy=args.sync_policy, limit=args.limit,
                       domains=args.domain or None, types=args.type or None,
                       execute=args.execute, actions=actions, approval_id=args.approval,
                       propose_memory=args.memory)
    if args.json:
        _print({"session_id": res.session_id, "intent": res.intent,
                "recommendation": res.recommendation, "options": res.options,
                "sync": res.sync, "evidence": res.evidence_ids,
                "memory_candidates": res.memory_candidates, "permission": res.permission,
                "state_changed": res.state_changed, "steps": res.steps,
                "cost": res.cost,
                "packet": res.packet})
    else:
        _print(res.render())
        _print(f"\n（这次会话：python run.py session show {res.session_id}）")
    return 0


def _session_cmd(args, svc) -> int:
    if args.sub == "list":
        _print([{k: r.get(k) for k in ("id", "agent", "intent", "status", "started_at",
                                       "finished_at")} for r in svc.sessions.all()])
    elif args.sub == "show":
        rec = svc.sessions.get(args.id)
        _print(rec if args.json else svc.sessions.render(args.id))
    else:
        rows = svc.sessions.all()[-max(1, args.n):]
        _print([{"id": r["id"], "request": r.get("request"), "result": r.get("result"),
                 "evidence": len(r.get("evidence_created") or []),
                 "tools": len(r.get("tools_used") or []),
                 "sources_synced": r.get("sources_synced") or []} for r in rows])
    return 0


def _propose(args, svc) -> int:
    from .protocol import boundary
    b = boundary.WriteBoundary(svc)
    if args.sub == "list":
        _print(b.proposals.all())
    elif args.sub == "pending":
        _print(b.proposals.pending())
    elif args.sub == "confirm":
        _print(b.confirm(args.id))
    elif args.sub == "reject":
        _print(b.reject(args.id, reason=args.reason))
    elif args.sub == "observation":
        _print(b.propose_observation(args.content, domain=args.domain,
                                     tags=[t for t in args.tags.split(",") if t]))
    elif args.sub == "memory":
        _print(b.propose_memory(args.content, tier=args.tier, key=args.key,
                                tags=[t for t in args.tags.split(",") if t]))
    else:
        _print(b.request_confirmation(
            args.sub,
            {"content": args.content, "key": args.key, "domain": args.domain,
             "tags": [t for t in args.tags.split(",") if t]},
            reason=f"由 Agent 提议的 {args.sub}"))
    return 0


def _source(args, svc) -> int:
    from .evidence.adapters import DEFAULT_SOURCE_TYPE, adapter_names
    if args.sub == "list":
        _print([{k: r.get(k) for k in ("id", "source_type", "adapter", "enabled", "status",
                                       "device", "retention_days", "last_pull", "last_result")}
                for r in svc.sources.all()])
    elif args.sub == "adapters":
        _print([{"adapter": n, "default_source_type": DEFAULT_SOURCE_TYPE[n]}
                for n in adapter_names()])
    elif args.sub == "show":
        rec = svc.sources.get(args.id)
        _print(svc.sources.describe(rec) if rec else {"error": "没有这个来源"})
    elif args.sub == "doctor":
        _print(_render_source_status(svc.sync.status()))
    elif args.sub == "coverage":
        from .protocol.freshness import source_coverage
        _print(source_coverage(svc))
    elif args.sub in ("enable", "disable"):
        out = svc.sources.set_enabled(args.id, args.sub == "enable")
        _print({"id": args.id, "enabled": out.get("enabled")} if out else {"error": "没有这个来源"})
    else:  # register
        scope_obj = json.loads(args.scope)
        adapter = args.adapter or _guess_adapter(args.type, scope_obj)
        stype = (args.type or DEFAULT_SOURCE_TYPE.get(adapter) or "EXTERNAL_API").upper()
        rec = svc.sources.register(
            args.source_id, source_type=stype, adapter=adapter,
            scope=scope_obj, retention_days=args.retention,
            enabled=not args.disabled, device=args.device, note=args.note)
        _print(svc.sources.describe(rec))
        print("\n提示：注册只是「允许它进来」；真正拉数据要跑 `sync run`。")
    return 0


def _guess_adapter(stype: str | None, scope: dict | None = None) -> str:
    # DEVICE 有两个适配器：设备心跳（heartbeat_file）与设备离线队列（devices/device）。
    # 按 scope 自动挑，省得注册成错的那一个。
    s = scope or {}
    if str(stype or "").upper() == "DEVICE":
        if s.get("devices") or s.get("device"):
            return "device-inbox"
        return "device"
    return {
        "USER": "user-input", "AGENT": "agent-action", "FILESYSTEM": "filesystem",
        "GIT": "git", "GITHUB": "github", "EMAIL": "email", "CALENDAR": "calendar",
        "DEVICE": "device", "EXTERNAL_API": "synthetic", "BROWSER": "synthetic",
    }.get(str(stype or "").upper(), "filesystem")


def _render_source_status(st: dict) -> str:
    lines = ["# 来源体检"]
    rows = st.get("sources") or []
    if not rows:
        lines.append("- （还没有注册任何来源 —— 这是默认状态）")
    for row in rows:
        state = "可用" if row.get("available") else "不可用"
        if row.get("device_offline"):
            state = "设备离线"
        lines.append(f"- {row['source']} [{row['source_type']}] {state}")
        detail = row.get("detail") or row.get("reason") or ""
        if detail:
            lines.append(f"    {detail}")
    ev = st.get("evidence") or {}
    lines.append("")
    lines.append(f"证据：{ev.get('total', 0)} 条（有效 {ev.get('active', 0)}、"
                 f"被取代 {ev.get('superseded', 0)}、过期 {ev.get('stale', 0)}、"
                 f"冲突 {ev.get('conflicted', 0)}）")
    if st.get("events"):
        lines.append(f"事件：{st['events'].get('count', 0)} 条")
    return "\n".join(lines)


def _evidence(args, svc) -> int:
    if args.sub == "list":
        recs = svc.evidence.query(task=args.task, subject=args.subject,
                                  source_type=args.source_type, event=args.event,
                                  min_confidence=args.confidence,
                                  include_inactive=args.all)
        _print(recs if args.json else svc.evidence.render(recs))
    elif args.sub == "show":
        _print(svc.evidence.get(args.id))
    elif args.sub == "summary":
        _print(svc.evidence.summary())
    elif args.sub == "conflicts":
        recs = svc.evidence.conflicts()
        _print(recs if args.json else svc.evidence.render(recs))
    elif args.sub == "why":
        target = args.target
        if svc.plan.col("tasks").get(target):
            res = svc.evaluator.evaluate(target)
            _print(res if args.json else svc.evaluator.render(res))
        else:
            recs = svc.evidence.query(subject=target, include_inactive=True)
            _print(recs if args.json else f"# 关于「{target}」的证据\n\n" + svc.evidence.render(recs))
    elif args.sub == "collect":
        from .evidence import collect as collector
        try:
            res = collector.collect(svc, args.task, repo=args.repo, suite=args.suite,
                                    source=args.source)
        except ValueError as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        if args.json:
            _print(res)
        else:
            lines = [f"采集到 {len(res['recorded'])} 条证据 → {res['task']}"]
            for r in res["recorded"]:
                lines.append(f"  · {r['event']}  {r.get('sha') or r.get('passed')}/{r.get('total') or ''}"
                             f"  {r['id']}")
            for e in res["errors"]:
                lines.append(f"  ! 没采到：{e}")
            _print("\n".join(lines))
        return 0 if res["ok"] else 1
    else:  # add
        ev = Evidence(source=args.source, source_type=args.source_type, subject=args.subject,
                      event=args.event, data=json.loads(args.data), timestamp=args.timestamp,
                      confidence=args.confidence, related_task=args.task,
                      related_project=args.project, related_goal=args.goal,
                      provenance={"adapter": "cli", "channel": "cli"})
        rec = svc.evidence.add(ev)
        _print(rec)
        print("\n注意：证据只是「观察」，不会自动改任务状态 —— "
              "用 `task evaluate <id>` 看它够不够，`task why <id>` 看为什么。")
    return 0


def _tablet_cmd(args, svc) -> int:
    from . import tablet_sync

    manager = tablet_sync.TabletSync(svc)
    if args.tablet_cmd == "discover":
        result = manager.discover(adb_path=args.adb_path)
        _print(result if args.json else _render_tablet_discovery(result))
        return 0 if result.get("status") in ("SUCCESS", "UNAVAILABLE", "UNAUTHORIZED") else 1

    if args.tablet_cmd == "source":
        if args.tablet_source_cmd == "template":
            _print(tablet_sync.source_template())
            return 0
        if args.tablet_source_cmd == "list":
            rows = []
            for rec in manager.source_records():
                try:
                    cfg = manager.source_config(rec)
                except ValueError as exc:
                    rows.append({"source_id": rec.get("id"), "error": str(exc)})
                    continue
                rows.append({
                    "source_id": cfg["source_id"],
                    "device_alias": cfg["device_alias"],
                    "device_id_ref": cfg["device_id_ref"],
                    "remote_root": cfg["remote_root"],
                    "local_target": cfg["local_target"],
                    "enabled": cfg["enabled"],
                    "allowed_extensions": cfg["allowed_extensions"],
                    "last_successful_cursor": cfg["last_successful_cursor"],
                    "poll_interval_sec": cfg["poll_interval_sec"],
                })
            _print(rows if args.json else "\n".join(
                f"- {row.get('source_id')} [{row.get('device_alias') or '-'}] "
                f"enabled={row.get('enabled')}"
                + (f" error={row['error']}" if row.get("error") else "")
                for row in rows
            ) or "（没有平板同步来源）")
            return 0
        path = pathlib.Path(args.config).expanduser()
        raw = json.loads(path.read_text(encoding="utf-8"))
        rec = manager.register_source(raw, serial_override=args.serial)
        _print({
            "ok": True,
            "source_id": rec.get("id"),
            "device_alias": rec.get("scope", {}).get("device_alias"),
            "device_id_ref": rec.get("scope", {}).get("device_id_ref"),
            "enabled": rec.get("enabled"),
            "note": "serial was not persisted" if args.serial else "",
        })
        return 0

    if args.tablet_cmd == "run":
        result = manager.sync(args.source or None, trigger_type=args.trigger)
        _print(result if args.json else tablet_sync.render_status(result))
        return 0 if result.get("status") in ("SUCCESS", "PARTIAL") else 1

    if args.tablet_cmd == "status":
        result = manager.status()
        _print(result if args.json else tablet_sync.render_status(result))
        return 0

    if args.tablet_cmd == "artifact":
        result = manager.artifact_detail(args.artifact_id)
        if not result:
            _print({"ok": False, "error": "artifact not found"})
            return 1
        _print(result)
        return 0

    if args.tablet_cmd == "daemon":
        if args.tablet_daemon_cmd == "start":
            result = tablet_sync.start_daemon(svc.data_dir, interval_sec=args.interval)
        elif args.tablet_daemon_cmd == "stop":
            result = tablet_sync.stop_daemon(svc.data_dir)
        elif args.tablet_daemon_cmd == "status":
            result = tablet_sync.daemon_status(svc.data_dir)
        else:
            return tablet_sync.run_daemon(svc, interval_sec=args.interval)
        _print(result)
        return 0
    return 2


def _render_tablet_discovery(result: dict) -> str:
    rows = [f"# Tablet discovery · {result.get('status')}"]
    if result.get("reason"):
        rows.append(result["reason"])
    if result.get("adb_version"):
        rows.append(f"ADB: {result['adb_version']}")
    for row in result.get("devices") or []:
        rows.append(
            f"- {row.get('device_alias')} [{row.get('state')}] "
            f"authorized={row.get('authorized')} "
            f"Android={row.get('android_version') or '-'} "
            f"shared_readable={row.get('shared_storage_readable')}"
        )
    return "\n".join(rows)


def _observe_cmd(args, svc) -> int:
    from . import observations
    store = observations.ObservationStore(getattr(svc, "data_dir", None))
    if args.sub == "daemon":
        from . import observation_daemon
        action = args.daemon_action
        if action == "start":
            result = observation_daemon.start(
                data_dir=getattr(svc, "data_dir", None),
                interval_sec=args.interval, timeout_sec=args.timeout,
            )
            _print(result if args.json else (
                ("已启动观察 daemon" if result.get("started") else "启动失败")
                + f"；pid={result.get('pid') or '-'}；间隔={result.get('interval_sec')}s"
                + (f"；{result.get('error')}" if result.get("error") else "")
                + f"；日志：{result.get('log_path')}"))
            return 0 if result.get("started") or result.get("running") else 1
        if action == "stop":
            result = observation_daemon.stop(data_dir=getattr(svc, "data_dir", None))
            _print(result if args.json else
                   ("已停止观察 daemon" if result.get("stopped") else "停止失败")
                   + (f"（pid {result.get('pid')}）" if result.get("pid") else ""))
            return 0 if result.get("stopped") else 1
        if action == "ensure":
            result = observation_daemon.ensure(
                data_dir=getattr(svc, "data_dir", None),
                interval_sec=args.interval, timeout_sec=args.timeout,
            )
            if not args.quiet:
                _print(result if args.json else (
                    f"观察 daemon：{'运行中' if result.get('ensured') else '启动失败'}"
                    f"；pid={result.get('pid') or '-'}"
                    + (f"；{result.get('error')}" if result.get("error") else "")))
            return 0 if result.get("ensured") else 1
        if action == "logs":
            text = observation_daemon.tail_log(
                getattr(svc, "data_dir", None), lines=args.n)
            _print({"lines": text} if args.json else (text or "（还没有日志）"))
            return 0
        if action == "_run":
            return observation_daemon.run_forever(
                svc, interval_sec=args.interval, timeout_sec=args.timeout)
        result = observation_daemon.status(getattr(svc, "data_dir", None))
        _print(result if args.json else (
            f"观察 daemon：{'运行中' if result.get('running') else '未运行'}"
            f"；pid={result.get('pid') or '-'}；上次结果={result.get('last_status') or '-'}"
            f"；日志={result.get('log_path')}"))
        return 0
    if args.sub == "run":
        result = observations.observe(svc, source_ids=args.source or None,
                                      expire_hours=args.expire_hours)
        _print(result if args.json else observations.render(result))
        return 0 if result.get("ok") else 1
    if args.sub == "device":
        result = observations.observe_device_triggers(svc)
        if args.json:
            _print(result)
        elif result.get("blocked"):
            _print("# 设备触发未执行\n- " + str(result.get("reason")))
        else:
            _print("设备已连接并完成受限观察；新增观察 "
                   + str(len((result.get("observe") or {}).get("observations_created") or [])))
        return 0 if result.get("ok") else 1
    if args.sub == "list":
        rows = store.all()
        if args.status:
            rows = [r for r in rows if r.get("status") == args.status.upper()]
        rows = rows[:max(1, args.limit)]
        if args.json:
            _print(rows)
        else:
            if not rows:
                _print("（没有符合条件的观察）")
            for row in rows:
                _print(f"- [{row.get('status')}] {row.get('source')} · "
                       f"{row.get('change_type')} · {row.get('summary')}")
        return 0
    if args.sub == "show":
        row = store.get(args.id)
        if not row:
            _print({"ok": False, "error": f"没有这个观察：{args.id}"})
            return 2
        _print(row)
        return 0
    if args.sub == "transition":
        try:
            row = store.transition(args.id, args.to, by="user", reason=args.reason)
        except (KeyError, ValueError, PermissionError) as exc:
            _print({"ok": False, "error": str(exc)})
            return 2
        _print(row)
        return 0
    summary = store.summary()
    if args.json:
        _print(summary)
    else:
        _print(f"# 观察层\n- 总计 {summary['total']}；开放 {summary['open']}；"
               f"待判断 {summary['needs_review']}；候选任务 "
               f"{summary['with_possible_task']}；候选截止 {summary['with_possible_deadline']}")
    return 0


def _schedule_cmd(args, svc) -> int:
    from . import scheduling
    data_dir = getattr(svc, "data_dir", None)
    store = scheduling.ScheduleProposalStore(data_dir)
    if args.sub == "propose":
        result = scheduling.propose_undated(
            svc, horizon_days=args.horizon_days, limit=args.limit)
        if args.json:
            _print(result)
        else:
            _print(f"# 排期提议\n- 新建 {len(result.get('created') or [])}；"
                   f"已有 {len(result.get('existing') or [])}；"
                   f"待确认 {result.get('summary', {}).get('pending', 0)}")
            for unknown in result.get("unknowns") or []:
                _print(f"- ⚠️ {unknown}")
        return 0
    if args.sub == "list":
        result = scheduling.list_proposals(data_dir, status=args.status)
        _print(result if args.json else scheduling.render(result))
        return 0
    if args.sub == "show":
        row = store.get(args.id)
        if not row:
            _print({"ok": False, "error": f"没有这个排期提议：{args.id}"})
            return 2
        _print(row)
        return 0
    try:
        if args.sub == "confirm":
            row = store.confirm(args.id, by="user", note=args.note)
        elif args.sub == "reject":
            row = store.reject(args.id, by="user", reason=args.reason)
        else:
            row = store.invalidate(args.id, reason=args.reason)
    except (KeyError, PermissionError) as exc:
        _print({"ok": False, "error": str(exc)})
        return 2
    _print(row)
    return 0


def _device(args, svc) -> int:
    if args.sub == "list":
        _print(svc.devices.all() if args.json else svc.devices.render())
    elif args.sub == "sweep":
        _print(svc.devices.sweep())
    elif args.sub == "heartbeat":
        _print(svc.devices.heartbeat(args.id, at=args.at))
    elif args.sub == "scope":
        _print({"device": args.id, "permission_scope": svc.devices.scope_of(args.id),
                "revoked": bool((svc.devices.get(args.id) or {}).get("revoked_at"))})
    elif args.sub == "set-scope":
        patch = {}
        if args.channels:
            patch["channels"] = [c.strip() for c in args.channels.split(",") if c.strip()]
        for key, raw in (("may_push", args.may_push), ("may_execute", args.may_execute)):
            if raw:
                patch[key] = str(raw).lower() in ("1", "true", "yes", "on")
        out = svc.devices.set_scope(args.id, patch)
        _print({"device": args.id, "permission_scope": (out or {}).get("permission_scope")})
    elif args.sub == "token":
        token = svc.devices.issue_token(args.id)
        _print({"device": args.id, "token": token,
                "note": "明文只显示这一次；库里只存哈希。设备侧把它放进每条队列条目的 token 字段"})
    elif args.sub == "revoke":
        out = svc.devices.revoke(args.id, reason=args.reason)
        svc.events.append(source=f"device:{args.id}", event_type="device_revoked",
                          payload={"reason": args.reason})
        _print({"device": args.id, "revoked_at": (out or {}).get("revoked_at"),
                "note": "历史证据保留；该设备不能再推事件、也不能再接收任务"})
    elif args.sub == "queues":
        _print([{"device": d["id"], "pending": svc.device_queue.pending(d["id"]),
                 "total": len(svc.device_queue.all(d["id"]))} for d in svc.devices.all()])
    else:
        _print(svc.devices.register(
            args.id, dtype=args.type, note=args.note,
            capabilities=[c for c in args.capabilities.split(",") if c]))
    return 0


def _queue_cmd(args, svc) -> int:
    if args.sub == "push":
        _print(svc.device_queue.append(args.device_id, channel=args.channel,
                                       event=args.event, data=json.loads(args.data),
                                       at=args.at, token=args.token))
    elif args.sub == "show":
        _print({"pending": svc.device_queue.drain(args.device_id)} if args.json
               else svc.device_queue.render(args.device_id))
    else:  # pull：走同步引擎（读队列 → 验身份/通道 → 去重 → 入库 → 确认消费）
        src_id = f"device-inbox:{args.device_id}"
        if not svc.sources.get(src_id):
            svc.sources.register(src_id, source_type="DEVICE", adapter="device-inbox",
                                 scope={"devices": [args.device_id]}, retention_days=365,
                                 device=args.device_id,
                                 note="设备离线队列（设备不保存 Canonical State）")
        r = svc.sync.sync([src_id])
        _print(r if args.json else svc.sync.render(r))
    return 0


def _conflict_cmd(args, svc) -> int:
    from .evidence import conflicts as cf
    if args.sub == "list":
        groups_list = cf.groups(svc)
        _print(groups_list if args.json else cf.render(groups_list))
    else:
        _print(cf.resolve(svc, args.subject, strategy=args.strategy,
                          chosen_id=args.choose, note=args.note))
    return 0


def _remote_cmd(args, svc) -> int:
    if args.sub == "jobs":
        _print(svc.remote.jobs_of(args.device_id))
        return 0
    _print(svc.remote.execute(args.device_id, args.action, json.loads(args.params),
                              dry_run=not args.real, approved=args.approved))
    return 0


def _resource_cmd(args, svc) -> int:
    from .resources.provider import ProviderUnavailable
    reg = svc.resources
    if args.sub == "providers":
        _print(reg.health_all())
    elif args.sub == "search":
        filters = {"category": args.category} if args.category else None
        try:
            out = reg.search(args.query, providers=args.provider or None,
                             filters=filters, limit=args.limit)
        except Exception as exc:                                     # noqa: BLE001
            _print({"error": f"{type(exc).__name__}: {exc}"})
            return 1
        if args.json:
            _print({"count": out["count"],
                    "resources": [r.to_dict() for r in out["resources"]],
                    "errors": out["errors"]})
        else:
            _print(f"# 资源搜索：{args.query or '（全部）'}　命中 {out['count']} 条")
            for r in out["resources"]:
                _print(f"- [{r.provider}/{r.category}] {r.title}"
                       + (f"　{r.size}" if r.size else "")
                       + (f"　seeders={r.seeders}" if r.seeders else "")
                       + f"　`{r.id}`　授权={r.authorization_status} 版权={r.copyright_status}")
            for e in out["errors"]:
                _print(f"⚠️ {e['provider']} 没给结果：{e['reason']}")
    elif args.sub == "show":
        p = reg.get(args.provider)
        resource = p.get_resource(args.resource_id)
        try:
            meta = p.get_metadata(args.resource_id)
        except ProviderUnavailable as exc:
            meta = {"ok": False, "detail": str(exc)}
        _print({"resource": resource.to_dict() if resource else None, "metadata": meta})
    elif args.sub == "account":
        _print({p.id: p.get_account_status() for p in reg.all()
                if not args.provider or p.id == args.provider})
    elif args.sub == "options":
        _print(reg.get(args.provider).get_download_options(args.resource_id))
    elif args.sub == "captures":
        _print(svc.resource_bridge.render())
    elif args.sub in ("bridge-init", "bridge-serve"):
        from .resources.bridge_http import (ensure_bridge_token, serve_bridge,
                                            write_extension_config)
        extension_dir = pathlib.Path(args.extension_dir) if args.extension_dir else (
            config.ROOT / "extensions" / "grape-bridge"
        )
        data_dir = svc.resource_bridge.dir.parent.parent
        token = ensure_bridge_token(data_dir)
        config_path = write_extension_config(
            extension_dir, token, host=args.host, port=args.port
        )
        if args.sub == "bridge-init":
            _print({
                "ok": True,
                "listen": f"http://{args.host}:{args.port}",
                "token_file": str(data_dir / "resources" / "bridge-token.txt"),
                "extension_config": str(config_path),
                "next": "在 Edge 扩展页加载该目录，然后运行 resource bridge-serve",
            })
            return 0
        return serve_bridge(
            svc.resource_bridge,
            host=args.host,
            port=args.port,
            token=token,
            extension_dir=extension_dir,
        )
    else:  # bridge-ingest
        if args.file:
            html = pathlib.Path(args.file).read_text(encoding="utf-8", errors="replace")
        else:
            html = sys.stdin.read()
        rec = svc.resource_bridge.ingest(url=args.url, kind=args.kind, html=html,
                                         captured_at=args.captured_at, note=args.note,
                                         session_label="manual")
        _print(rec)
        print("\n已交给桥。下一步：`python run.py resource search \"关键词\"`")
    return 0


def _attach(args, svc) -> int:
    """附件归档插件（plugins/attachment_router.py）的命令入口。"""
    from .plugins.attachment_router import AttachmentRouter
    router = AttachmentRouter(svc.data_dir, audit=svc.audit, evidence=svc.evidence)
    if args.sub == "rules":
        if args.init or not router.rules_path.exists():
            path = router.init_rules(overwrite=bool(getattr(args, "overwrite", False)))
            print(f"规则文件：{path}")
        rules = router.load_rules()
        _print(rules if args.json else _render_attach_rules(router, rules))
        return 0
    if args.sub == "plan":
        res = router.run(apply=False, source=args.source or None, limit=args.limit)
        _print(res if args.json else router.render(res))
        return 0
    if args.sub == "apply":
        res = router.run(apply=True, source=args.source or None, limit=args.limit,
                         emit_evidence=bool(getattr(args, "evidence", False)))
        _print(res if args.json else router.render(res))
        return 0
    if args.sub == "pending":
        rows = router.pending()
        if args.json:
            _print(rows)
        elif not rows:
            print("（没有待确认的附件）")
        else:
            for r in rows:
                print(f"- {r['id']}  {r.get('source_name')}\n    {r.get('path')}\n    原因：{r.get('reason')}")
        return 0
    if args.sub == "resolve":
        _print(router.resolve(args.id, target_dir=args.to_dir, name=args.name))
        return 0
    rows = router.ledger_tail(args.n)
    if args.json:
        _print(rows)
    elif not rows:
        print("（还没有归档记录）")
    else:
        for r in rows:
            print(f"- [{r.get('at')}] {r.get('action')}：{r.get('src')}  →  {r.get('dest')}")
    return 0


def _render_attach_rules(router, rules: dict) -> str:
    lines = [f"# 附件归档规则（{router.rules_path}）",
             f"学期代号 {rules.get('semester_tag')} · 开学日 {rules.get('semester_start')} "
             f"· 命名模板 {rules.get('filename_template')}", "", "## 收件目录（从哪扫）"]
    for s in rules.get("sources") or []:
        exists = "存在" if pathlib.Path(str(s.get("path"))).exists() else "不存在"
        lines.append(f"- {s.get('path')}（{exists}）{('　' + s['note']) if s.get('note') else ''}")
    lines += ["", "## 允许写入的根目录（之外一律拒绝）"]
    lines += [f"- {r}" for r in (rules.get("allowed_roots") or [])] or ["- （空 —— 一个都不许写）"]
    lines += ["", "## 规则（按 priority 从高到低匹配）"]
    for r in sorted(rules.get("rules") or [], key=lambda x: -(x.get("priority") or 0)):
        state = "启用" if r.get("enabled", True) else "停用"
        lines.append(f"- [{state}] {r.get('id')}  priority={r.get('priority')}  "
                     f"mode={r.get('mode') or 'copy'}")
        lines.append(f"    pattern: {r.get('pattern')}")
        lines.append(f"    target : {r.get('target')}")
        if r.get("note"):
            lines.append(f"    说明   : {r['note']}")
    return "\n".join(lines)


def _mem(args, svc) -> int:
    if args.sub == "add":
        _print(svc.mem.create(args.tier, args.content, mtype=args.type, source=args.source,
                              relevance=args.relevance, key=args.key,
                              tags=[t for t in args.tags.split(",") if t]))
    elif args.sub == "list":
        _print(svc.mem.all(args.tier))
    elif args.sub == "search":
        _print(svc.mem.retrieve(args.query, limit=args.limit))
    elif args.sub == "get":
        _print(svc.mem.read(args.id))
    elif args.sub == "confirm":
        _print(svc.mem.confirm(args.id))
    elif args.sub == "archive":
        _print(svc.mem.archive(args.id))
    elif args.sub == "delete":
        _print({"deleted": svc.mem.delete(args.id)})
    elif args.sub == "export":
        print(f"已导出 {svc.mem.export(args.to)} 条记忆 → {args.to}")
    elif args.sub == "conflicts":
        _print(svc.mem.conflicts())
    return 0


def _import_context(svc, path: str) -> dict:
    """导入 Personal Context：分类 → 校验 → 冲突标记 → 状态重建。

    每条可以带 `status`（例如把"已被取代的旧信息"直接标 STALE 保留）
    和 `note`（记来源/时间锚点）。**旧信息不会被删，只会被标记**。
    """
    import pathlib
    raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    items = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("导入文件应当是 [{type, content, ...}] 或 {items: [...]}")
    added, skipped = [], []
    for it in items:
        try:
            item = ContextItem(type=it["type"], content=it["content"],
                               key=it.get("key", ""), domain=it.get("domain", "general"),
                               source=it.get("source", "import"),
                               confidence=it.get("confidence", 0.0),
                               tags=it.get("tags") or [],
                               status=it.get("status", ""),
                               note=it.get("note", ""))
            added.append(svc.ctx.add(item, by="import")["id"])
        except (KeyError, ValueError) as exc:
            skipped.append({"item": it, "error": str(exc)})
    state = svc.state.rebuild()
    return {"added": len(added), "ids": added, "skipped": skipped,
            "conflicts": [c["id"] for c in svc.ctx.unresolved_conflicts()],
            "state_counts": state.get("built_from")}


def _export(svc, target: str) -> int:
    import pathlib
    import shutil
    dst = pathlib.Path(target)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(svc.data_dir or config.data_dir(), dst)
    return sum(1 for _ in dst.rglob("*") if _.is_file())


def _purge(svc, *, everything: bool = False) -> int:
    import pathlib
    n = 0
    n += len(svc.ctx.all()); svc.ctx.purge()
    n += len(svc.mem.all()); svc.mem.purge()
    for c in svc.plan.export().values():
        n += len(c)
    for col in svc.plan._cols.values():        # noqa: SLF001
        col.clear()
    n += len(svc.opp.col.all()); svc.opp.col.clear()
    svc.state.col.clear()
    svc.gate.col.clear()
    if everything:
        base = svc.data_dir or config.data_dir()
        for path in (pathlib.Path(base) / "audit" / "audit.jsonl",):
            if path.exists():
                n += sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))
                path.unlink()
        outbox = pathlib.Path(base) / "outbox"
        for f in pathlib.Path(outbox).glob("*.md"):
            f.unlink()
    return n


if __name__ == "__main__":
    raise SystemExit(main())

