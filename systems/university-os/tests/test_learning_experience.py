from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_experience import LearningExperienceService  # noqa: E402


class LearningExperienceTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1g-experience-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.workspace = LearningWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        self.project = self.workspace.create_project(
            title="Attention",
            objective="理解 scaled dot-product attention。",
        )
        self.unit = self.workspace.add_unit(
            self.project["id"],
            title="缩放点积",
            objective="解释 sqrt(d_k) 的作用。",
        )
        self.service = LearningExperienceService(self.workspace)

    def interaction(self, answer: str) -> dict:
        return self.workspace.record_interaction({
            "original_user_message": "为什么除以 sqrt(d_k)？",
            "task_spec": {
                "task_type": "EXPLAIN_CONCEPT",
                "selected_agent_role": "tutor",
                "target_topic": "sqrt(d_k)",
            },
            "compiled_prompt": "prompt",
            "context_summary": {},
            "interpretation": {},
            "status": "COMPLETED",
            "result": {"status": "ok", "answer": answer},
        })

    def handbook(self) -> dict:
        return self.workspace.record_handbook({
            "family_id": "attention-handbook",
            "project_id": self.project["id"],
            "title": "Attention Handbook",
            "markdown": "# Attention\n\n## 缩放\n\n正文。\n",
            "resources": [],
            "metadata": {},
        })

    def test_tutor_answer_creates_new_version_and_preserves_old(self):
        handbook = self.handbook()
        interaction = self.interaction("## 直接回答\n\n缩放控制方差。")
        updated = self.service.append_tutor_response(
            handbook["id"], interaction["id"], section_title="sqrt(d_k)"
        )
        self.assertEqual(updated["version"], 2)
        versions = self.service.handbook_versions(updated["id"])
        self.assertEqual(len(versions), 2)
        old = next(row for row in versions if row["version"] == 1)
        self.assertNotIn("Tutor 补充", old["markdown"])
        self.assertIn("Tutor 补充：sqrt(d_k)", updated["markdown"])

    def test_section_revision_and_comparison(self):
        handbook = self.handbook()
        revised = self.service.revise_section(
            handbook["id"],
            heading="缩放",
            replacement_markdown="## 缩放\n\n中文解释已经更新。",
            revision_reason="Chinese-first rewrite",
        )
        comparison = self.service.compare_handbooks(handbook["id"], revised["id"])
        self.assertTrue(comparison["same_family"])
        self.assertGreater(comparison["char_delta"], 0)
        self.assertIn("中文解释已经更新", revised["markdown"])

    def test_adaptation_requires_user_decision(self):
        proposal = self.service.recommend(self.unit["id"])
        self.assertEqual(proposal["decision"], "PROPOSED")
        self.assertTrue(proposal["requires_user_approval"])
        accepted = self.service.decide(proposal, "ACCEPTED")
        self.assertEqual(accepted["decision"], "ACCEPTED")
        again = self.service.recommend(self.unit["id"])
        self.assertEqual(again["id"], proposal["id"])
        self.assertEqual(again["decision"], "ACCEPTED")


if __name__ == "__main__":
    unittest.main()
