"""Staged G1-B project auto-builder, handbook, approval and resume tests."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_compiler import compile_learning_task  # noqa: E402
from university_os.learning_compiler import LearningInteractionService  # noqa: E402
from university_os.learning_project_builder import (  # noqa: E402
    LearningProjectBuilder,
    LearningProjectGenerationError,
)
from university_os.orchestrator import build_services  # noqa: E402


def blueprint_payload():
    return {
        "title": "Transformer 与基础 GPT 实现",
        "objective": "从注意力数学基础走到可运行的迷你 GPT。",
        "why_now": "服务于 ENGR1010J 课程项目并连接长期 AI research 目标。",
        "past_connections": ["已有 Python 与基础神经网络经验（来自上下文）"],
        "present_connections": ["ENGR1010J course project（来自上下文）"],
        "future_connections": ["AI/CS research 方向（来自上下文）"],
        "observable_outcomes": [
            "解释 Q/K/V 和 scaled dot-product attention",
            "推导 sqrt(d_k) 缩放原因",
            "实现多头注意力并用小例子检查",
            "识别并调试 attention mask 错误",
        ],
        "baseline_diagnosis": {
            "demonstrated": ["Python 实现经验"],
            "known_prerequisites": ["基础线性代数"],
            "missing_or_uncertain": ["Transformer 数学推导", "mask 实现"],
            "needs_diagnostic": ["反向传播与张量形状"],
            "reasons": ["只有实际 Learning Evidence 才计为已掌握"],
        },
        "rounds": [
            {
                "round_id": "round_1",
                "title": "Attention 数学与会话直觉",
                "reason": "先建立后续实现所需的数学语言。",
                "objective": "解释并推导 scaled dot-product attention。",
                "knowledge_topics": ["Q K V", "点积", "softmax", "sqrt(d_k)"],
                "prerequisites": [],
                "practice": "手写一个小矩阵 attention 例子。",
                "expected_output": "完整推导和数值例子。",
                "exit_criteria": ["能解释缩放与 softmax 饱和的关系"],
                "estimated_hours": 5,
            },
            {
                "round_id": "round_2",
                "title": "从单头 Attention 到多头",
                "reason": "连接数学与工程实现。",
                "objective": "实现单头和多头 attention。",
                "knowledge_topics": ["tensor shape", "head split", "mask"],
                "prerequisites": ["round_1"],
                "practice": "实现并用固定张量检查输出形状。",
                "expected_output": "可运行 attention 模块和测试。",
                "exit_criteria": ["所有形状断言通过", "错误 mask 能被定位"],
                "estimated_hours": 7,
            },
            {
                "round_id": "round_3",
                "title": "迷你 GPT 集成",
                "reason": "把 attention 放回真实课程项目。",
                "objective": "组合 embedding、attention、MLP 与输出头。",
                "knowledge_topics": ["residual", "layer norm", "causal mask", "training loop"],
                "prerequisites": ["round_2"],
                "practice": "训练一个极小字符级 GPT。",
                "expected_output": "课程项目原型与实验记录。",
                "exit_criteria": ["训练损失下降", "能生成连贯小样本"],
                "estimated_hours": 10,
            },
        ],
        "workload": {"pace_note": "建议每周 6-8 小时，不写入日历。"},
        "completion_criteria": ["完成可运行原型并记录 Evidence"],
        "assumptions": ["课程项目允许使用框架或 NumPy"],
        "unknowns": ["课程项目的最终评分 rubric 尚未记录"],
    }


class FakeSearch:
    def __init__(self, fail_once=False, fail_all=False):
        self.fail_once = fail_once
        self.fail_all = fail_all
        self.calls = []

    def search(self, query, *, limit=6):
        self.calls.append(query)
        if self.fail_all:
            raise LearningProjectGenerationError("RESOURCES", "temporary search failure")
        if self.fail_once:
            self.fail_once = False
            raise LearningProjectGenerationError("RESOURCES", "temporary search failure")
        slug = str(abs(hash(query)) % 10**8)
        return [{
            "id": f"lres_{slug}",
            "title": f"Verified local note for {query}",
            "author_or_institution": "Course materials",
            "resource_type": "course_material",
            "source_ref": f"cairn:course:ENGR1010J:notes/{slug}.md:segment:2",
            "url_or_stable_ref": f"cairn:course:ENGR1010J:notes/{slug}.md:segment:2",
            "publication": "",
            "location": "segment 2",
            "selected_reason": "Matched the round topic",
            "quality": "local verified fixture",
            "retrieved": True,
            "excerpt": f"Attention formula excerpt for {query}",
        }]


class FakeModel:
    def __init__(self):
        self.calls = []

    def __call__(self, prompt, *, role, timeout):
        self.calls.append({"role": role, "prompt": prompt, "timeout": timeout})
        if role == "mapper":
            answer = json.dumps(blueprint_payload(), ensure_ascii=False)
        elif role == "tutor":
            answer = "# Transformer 学习手册\n\n" + "\n\n".join(
                f"## Round section {n}\n" + ("Detailed explanation, derivation, example, exercise. " * 20)
                for n in range(1, 7)
            )
        else:
            raise AssertionError(f"unexpected role: {role}")
        return {
            "status": "ok",
            "answer": answer,
            "turn_id": f"turn_{role}_{len(self.calls)}",
            "evidence_ids": [f"ev_{role}_{len(self.calls)}"],
            "agent_runtime": "fake-runtime",
        }


class ProjectBuilderBase(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1b-builder-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.data_dir)
        self.workspace.initialize()
        self.svc = build_services(self.data_dir, with_adapters=False)
        self.model = FakeModel()
        self.search = FakeSearch()
        self.builder = LearningProjectBuilder(
            self.workspace,
            self.svc,
            resource_search=self.search,
            model_caller=self.model,
        )

    def build_all(self):
        proposal = self.builder.start(
            "我想学习 Transformer 和 Attention，为 ENGR1010J 课程项目实现基础 GPT 做准备。"
        )
        for _ in range(3):
            proposal = self.builder.run_next(proposal["id"])
        return proposal


class TestIntentRouting(ProjectBuilderBase):
    def test_systematic_demand_routes_to_project_builder(self):
        compiled = compile_learning_task(
            self.workspace,
            "我想系统学习 Transformer，为课程项目实现基础 GPT 做准备。",
            svc=self.svc,
        )
        self.assertEqual(compiled["spec"]["task_type"], "CREATE_LEARNING_PROJECT")
        self.assertEqual(compiled["spec"]["selected_agent_role"], "mapper_then_tutor")
        self.assertIn("Mapper", compiled["compiled_prompt"])
        self.assertIn("Tutor", compiled["compiled_prompt"])

    def test_simple_question_does_not_create_project(self):
        compiled = compile_learning_task(
            self.workspace,
            "为什么 Attention 要除以 sqrt(d_k)?",
            svc=self.svc,
        )
        self.assertEqual(compiled["spec"]["task_type"], "EXPLAIN_CONCEPT")
        self.assertEqual(compiled["spec"]["selected_agent_role"], "tutor")
        self.assertEqual(self.workspace.project_proposals(), [])

    def test_existing_project_auto_match_and_user_correction(self):
        first = self.workspace.create_project(
            title="Attention Mask 调试",
            objective="定位 attention mask 的形状问题。",
        )
        first_unit = self.workspace.add_unit(
            first["id"],
            title="Attention mask",
            objective="解释 mask 广播。",
        )
        second = self.workspace.create_project(
            title="概率论基础",
            objective="学习概率、条件概率和期望。",
        )
        second_unit = self.workspace.add_unit(
            second["id"],
            title="条件概率",
            objective="理解条件概率。",
        )
        service = LearningInteractionService(self.workspace, self.svc)
        interaction = service.compile("我的 attention mask 为什么不对？")
        self.assertEqual(
            interaction["task_spec"]["learning_unit_ref"],
            f"uos:learning-unit:{first_unit['id']}",
        )
        corrected = service.correct(interaction["id"], {
            "learning_project_ref": second["id"],
            "learning_unit_ref": second_unit["id"],
        })
        self.assertEqual(
            corrected["task_spec"]["learning_project_ref"],
            f"uos:learning-project:{second['id']}",
        )
        self.assertEqual(
            corrected["task_spec"]["learning_unit_ref"],
            f"uos:learning-unit:{second_unit['id']}",
        )


class TestGenerationAndApproval(ProjectBuilderBase):
    def test_staged_generation_resources_handbook_and_approval(self):
        proposal = self.builder.start(
            "我想学习 Transformer 和 Attention，为 ENGR1010J 课程项目实现基础 GPT 做准备。",
            constraints={"weekly_hours": 7, "deadline": "not recorded"},
        )
        self.assertEqual(proposal["stage"], "CONTEXT_READY")
        self.assertEqual(len(self.model.calls), 0)

        mapped = self.builder.run_next(proposal["id"])
        self.assertEqual(mapped["stage"], "MAPPER_READY")
        self.assertEqual(len(mapped["blueprint"]["rounds"]), 3)
        self.assertEqual(len(self.model.calls), 1)
        self.assertEqual(self.model.calls[0]["role"], "mapper")

        researched = self.builder.run_next(proposal["id"])
        self.assertEqual(researched["stage"], "RESOURCES_READY")
        self.assertTrue(researched["resources"])
        self.assertTrue(any(round_row["resources"] for round_row in researched["blueprint"]["rounds"]))

        completed = self.builder.run_next(proposal["id"])
        self.assertEqual(completed["stage"], "HANDBOOK_READY")
        self.assertEqual(len(self.model.calls), 2)
        self.assertEqual(self.model.calls[1]["role"], "tutor")
        handbook = self.workspace.get_handbook(completed["handbook_id"])
        self.assertGreater(len(handbook["markdown"]), 800)

        project = self.builder.approve(proposal["id"])
        self.assertEqual(project["title"], "Transformer 与基础 GPT 实现")
        self.assertEqual(len(project["units"]), 3)
        self.assertEqual(project["units"][1]["prerequisite_unit_refs"], [project["units"][0]["id"]])
        self.assertTrue(project["handbooks"])
        approved = self.workspace.get_project_proposal(proposal["id"])
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["approved_project_id"], project["id"])

    def test_failed_resource_stage_resumes_without_repeating_mapper(self):
        self.search.fail_all = True
        proposal = self.builder.start("我想系统学习 Attention 和 Transformer。")
        mapped = self.builder.run_next(proposal["id"])
        self.assertEqual(mapped["stage"], "MAPPER_READY")
        with self.assertRaises(Exception):
            self.builder.run_next(proposal["id"])
        self.search.fail_all = False
        failed = self.workspace.get_project_proposal(proposal["id"])
        self.assertEqual(failed["status"], "FAILED")
        self.assertTrue(failed["stage"].startswith("RESOURCES"))
        resource_calls_before = len(self.search.calls)
        resumed = self.builder.run_next(proposal["id"])
        self.assertEqual(resumed["stage"], "RESOURCES_READY")
        self.assertEqual(len(self.model.calls), 1, "Mapper must not be repeated")
        self.assertGreater(len(self.search.calls), resource_calls_before)
        handbook_ready = self.builder.run_next(proposal["id"])
        self.assertEqual(handbook_ready["stage"], "HANDBOOK_READY")

    def test_manual_section_edit_and_revision_are_preserved(self):
        proposal = self.builder.start("我想系统学习 Transformer。")
        mapped = self.builder.run_next(proposal["id"])
        edited = self.builder.patch(proposal["id"], {
            "title": "Transformer 深入版",
            "pace_note": "每周 5 小时",
        })
        self.assertEqual(edited["blueprint"]["title"], "Transformer 深入版")
        self.assertEqual(edited["blueprint"]["workload"]["pace_note"], "每周 5 小时")
        self.assertTrue(edited["revision_history"])

        revised = self.builder.revise(
            proposal["id"],
            "加强数学推导和 mask 调试",
            section="rounds",
        )
        self.assertEqual(revised["stage"], "MAPPER_READY")
        self.assertTrue(revised["revision_history"])
        self.assertGreaterEqual(len(self.model.calls), 2)

    def test_handbook_versions_are_additive(self):
        proposal = self.build_all()
        first = self.workspace.get_handbook(proposal["handbook_id"])
        self.assertEqual(first["version"], 1)
        second = self.workspace.record_handbook({
            "proposal_id": proposal["id"],
            "project_id": "",
            "title": first["title"],
            "markdown": first["markdown"] + "\n\n## Revision\nUpdated content.",
            "resources": first["resources"],
            "metadata": {"reason": "revision"},
        })
        self.assertEqual(second["version"], 2)
        self.assertEqual(len(self.workspace.handbooks(proposal_id=proposal["id"])), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
