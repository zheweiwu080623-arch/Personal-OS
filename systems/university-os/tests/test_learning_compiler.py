"""Deterministic Learning Prompt Compiler and single-Gateway execution tests."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, gateway  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_compiler import (  # noqa: E402
    LearningInteractionService,
    classify_intent,
    compile_learning_task,
    load_roles,
)
from university_os.learning_daily import LearningDailyService  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402


class CompilerBase(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-learning-compiler-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.data_dir)
        self.workspace.initialize()

    def transformer_context(self):
        project = self.workspace.create_project(
            title="Transformer 深度学习",
            objective="理解 attention、Transformer 和语言模型。",
            motivation="为 AI research 建立基础。",
            resource_refs=["Attention Is All You Need"],
        )
        unit = self.workspace.add_unit(
            project["id"],
            title="Attention 与缩放点积",
            objective="解释 Attention 的数学结构以及为什么除以 sqrt(d_k)。",
            materials=["Attention Is All You Need · §3.2"],
            practice="推导缩放项，并解释方差与 softmax。",
            success_criteria=["能说明缩放对数值稳定性的影响"],
        )
        session = self.workspace.start_session(unit["id"])
        evidence = self.workspace.save_evidence(
            session["id"],
            answer="缩放降低点积方差，避免 softmax 进入饱和区。",
            notes="待补完整推导。",
            self_assessment="UNDERSTOOD",
        )
        return project, unit, evidence

    def compile(self, message, **kwargs):
        return compile_learning_task(self.workspace, message, **kwargs)


class TestIntentAndRoles(CompilerBase):
    def test_versioned_roles_are_separate_and_replaceable(self):
        roles = load_roles()
        self.assertEqual(set(roles), {"tutor", "examiner", "mapper"})
        self.assertEqual(roles["tutor"]["version"], "1.1.0")
        self.assertIn("Do not mutate Learning state", " ".join(roles["tutor"]["forbidden"]))
        self.assertIn("four dimensions", " ".join(roles["examiner"]["instructions"]).lower())
        self.assertIn("prerequisite", " ".join(roles["mapper"]["instructions"]).lower())

    def test_case_a_conceptual_learning_uses_tutor_and_real_context(self):
        self.transformer_context()
        result = self.compile("为什么 Attention 要除以 sqrt(d_k)?")
        spec = result["spec"]
        self.assertEqual(spec["selected_agent_role"], "tutor")
        self.assertEqual(spec["task_type"], "EXPLAIN_CONCEPT")
        self.assertIn("Transformer", spec["learning_project_ref"] + str(result["context_summary"]["project"]))
        self.assertIn("Attention", spec["learning_unit_ref"] + str(result["context_summary"]["unit"]))
        self.assertIn("evidence_supported", spec["learner_level"])
        self.assertTrue(spec["relevant_learning_evidence_refs"])
        self.assertIn("mathematical", " ".join(spec["expected_output"]))

    def test_case_b_assessment_uses_examiner_without_answer_reveal(self):
        result = self.compile("我想测试一下自己是不是真的理解了 Attention.")
        self.assertEqual(result["spec"]["task_type"], "ASSESS_MASTERY")
        self.assertEqual(result["spec"]["selected_agent_role"], "examiner")
        self.assertIn("four-dimension", " ".join(result["spec"]["expected_output"]))
        self.assertIn("Do not reveal the answer", result["compiled_prompt"])

    def test_case_c_sequence_question_uses_mapper(self):
        self.transformer_context()
        result = self.compile("我应该先学概率论还是先学 Transformer?")
        self.assertEqual(result["spec"]["task_type"], "BUILD_LEARNING_PATH")
        self.assertEqual(result["spec"]["selected_agent_role"], "mapper")
        self.assertIn("tradeoffs", " ".join(result["spec"]["expected_output"]))
        self.assertIn("prerequisite", result["compiled_prompt"].lower())

    def test_case_d_debug_does_not_become_a_general_lecture(self):
        self.transformer_context()
        result = self.compile("我写的 attention mask 为什么结果不对?")
        self.assertEqual(result["spec"]["task_type"], "DEBUG_CODE")
        self.assertEqual(result["spec"]["selected_agent_role"], "tutor")
        self.assertTrue(result["spec"]["unresolved_questions"])
        self.assertIn("smallest code or error", " ".join(result["spec"]["unresolved_questions"]))
        self.assertNotIn("SOLVE_PROBLEM", result["spec"]["task_type"])

    def test_case_e_missing_context_marks_learner_level_unknown(self):
        result = self.compile("解释一下量子场论里的重整化")
        self.assertEqual(result["spec"]["learner_level"], "UNKNOWN")
        self.assertEqual(result["spec"]["learning_project_ref"], "UNKNOWN")
        self.assertIn("No specific Learning Project", " ".join(result["spec"]["unresolved_questions"]))
        self.assertIn("without pretending", result["compiled_prompt"])

    def test_case_f_mixed_intent_has_two_independent_role_phases(self):
        self.transformer_context()
        result = self.compile("先教我一下，再测试我会不会.")
        self.assertEqual(result["spec"]["task_type"], "TEACH_THEN_ASSESS")
        self.assertEqual(result["spec"]["selected_agent_role"], "tutor_then_examiner")
        self.assertIn("Role phase 1: Tutor", result["compiled_prompt"])
        self.assertIn("Role phase 2: Examiner", result["compiled_prompt"])
        self.assertIn("independent assessment", result["compiled_prompt"].lower())

    def test_case_g_correction_recompiles_without_losing_original_message(self):
        self.transformer_context()
        service = LearningInteractionService(self.workspace)
        interaction = service.compile("为什么 Attention 要除以 sqrt(d_k)?")
        original = interaction["original_user_message"]
        corrected = service.correct(interaction["id"], {
            "task_type": "DERIVE_MATHEMATICS",
        })
        self.assertEqual(corrected["original_user_message"], original)
        self.assertEqual(corrected["task_spec"]["task_type"], "DERIVE_MATHEMATICS")
        self.assertEqual(corrected["task_spec"]["selected_agent_role"], "tutor")
        self.assertTrue(corrected["correction_history"])
        self.assertIn("user_corrected", corrected["task_spec"][
            "preferred_teaching_or_assessment_strategy"
        ])

    def test_context_contains_recent_difficulty_and_relevant_handbook_section(self):
        project, unit, _ = self.transformer_context()
        self.workspace.record_handbook({
            "family_id": "attention-family",
            "project_id": project["id"],
            "title": "Attention 中文讲义",
            "markdown": (
                "# Attention\n\n## 缩放与方差\n\n"
                "点积方差随 d_k 增长，因此需要除以 sqrt(d_k)。\n\n"
                "## 其他主题\n\n这里是不相关的内容。\n"
            ),
            "resources": [],
            "metadata": {"source_coverage": "GENERAL_KNOWLEDGE"},
        })
        LearningDailyService(self.workspace).save({
            "original_text": "看完了缩放推导，但是还不懂 softmax 饱和。",
            "project_id": project["id"],
            "unit_id": unit["id"],
            "surface": "study",
        })
        result = self.compile("我还是不理解，能不能不用概率论解释 softmax 饱和？")
        self.assertEqual(
            result["spec"]["response_language"],
            "chinese_first_keep_standard_english_terms",
        )
        self.assertIn("softmax 饱和", result["spec"]["unresolved_learning_topics"])
        sections = result["spec"]["relevant_handbook_sections"]
        self.assertEqual(sections[0]["version"], 1)
        self.assertTrue(any(
            "缩放" in row["heading"] for row in sections[0]["sections"]
        ))
        self.assertIn("Do not reproduce", result["spec"]["response_contract"])

    def test_english_toefl_domain_uses_language_exception(self):
        project = self.workspace.create_project(
            title="英语与 TOEFL",
            objective="Prepare for academic English and TOEFL.",
        )
        project["kind"] = "LEARNING_DOMAIN"
        # Project kind is not directly patchable, but the title-based language
        # policy is also covered by _response_language.
        result = self.compile("请批改我的英文邮件并解释语法", project_id=project["id"])
        self.assertEqual(
            result["spec"]["response_language"],
            "english_practice_with_chinese_support_when_requested",
        )


class TestPersistenceAndGateway(CompilerBase):
    def test_compile_persists_original_and_compiled_trace(self):
        service = LearningInteractionService(self.workspace)
        interaction = service.compile("解释 attention mask")
        reopened = LearningWorkspace(self.data_dir).get_interaction(interaction["id"])
        self.assertEqual(reopened["original_user_message"], "解释 attention mask")
        self.assertEqual(reopened["task_spec"]["schema"], "uos.learning.task_spec.v1")
        self.assertIn("[TYPED LEARNING TASK SPEC", reopened["compiled_prompt"])
        self.assertEqual(reopened["status"], "COMPILED")
        self.assertEqual(len(service.list()), 1)

    def test_execute_uses_one_principal_gateway_call(self):
        self.transformer_context()
        svc = build_services(self.data_dir, with_adapters=False)
        service = LearningInteractionService(self.workspace, svc)
        interaction = service.compile("为什么 Attention 要除以 sqrt(d_k)?")
        calls = []

        def fake_runtime(runtime, prompt, *, timeout):
            calls.append({"runtime": runtime, "prompt": prompt, "timeout": timeout})
            return {"ok": True, "text": "Tutor answer", "runtime": runtime["kind"]}

        with mock.patch.object(gateway, "detect_runtime", return_value={
            "kind": "codex-cli", "available": True, "detail": "test",
        }), mock.patch.object(gateway, "_call_runtime", side_effect=fake_runtime):
            completed = service.execute(interaction["id"])

        self.assertEqual(len(calls), 1)
        self.assertIn("[ROLE LAYER", calls[0]["prompt"])
        self.assertIn("[ORIGINAL USER MESSAGE", calls[0]["prompt"])
        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(completed["result"]["answer"], "Tutor answer")
        self.assertTrue(completed["result"]["compiled_prompt_used"])
        self.assertEqual(completed["result"]["learning_agent_role"], "tutor")
        self.assertTrue(any(
            ref.startswith("uos:learning-project:")
            for ref in completed["result"]["relevant_sources"]
        ))


if __name__ == "__main__":
    unittest.main(verbosity=2)
