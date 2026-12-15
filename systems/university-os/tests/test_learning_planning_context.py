from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_portfolio import LearningPortfolio  # noqa: E402


class LearningPlanningContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-learning-context-")
        self.addCleanup(self.tmp.cleanup)
        self.workspace = LearningWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        self.portfolio = LearningPortfolio(self.workspace)
        self.portfolio.bootstrap()
        course = next(
            row for row in self.portfolio.portfolio()["courses"]
            if row["course_code"] == "STAT1000J"
        )
        self.course = course
        self.project_id = course["project_id"]
        self.workspace.update_project(
            self.project_id,
            {"resource_refs": ["cairn:course:STAT1000J:notes"]},
        )
        project = self.workspace.get_project(self.project_id)
        self.base_unit = project["units"][0]
        self.advanced_unit = self.workspace.add_unit(
            self.project_id,
            title="假设检验与 p 值复盘",
            objective="解释假设检验选择与一类错误，并完成一次练习。",
            materials=["cairn:course:STAT1000J:lecture-5"],
            practice="独立完成两道假设检验题并核对理由。",
            success_criteria=["写出原假设与备择假设", "解释 p 值不是效应大小"],
            prerequisite_unit_refs=[self.base_unit["id"]],
        )

    def test_planning_context_matches_course_prerequisites_resources_without_writes(self):
        before = self.portfolio.portfolio()["counts"]
        context = self.portfolio.planning_context({
            "query": "复习 STAT1000J 的假设检验与 p 值",
            "deadline": "2026-12-20T18:00:00+08:00",
        })
        after = self.portfolio.portfolio()["counts"]
        self.assertEqual(context["schema"], "uos.learning.planning-context.v1")
        self.assertEqual(context["selected_course_ref"], "STAT1000J")
        self.assertEqual(context["selected_project_id"], self.project_id)
        self.assertIn(self.advanced_unit["id"], [
            row["unit_id"] for row in context["units"]
        ])
        self.assertIn(self.base_unit["id"], context["prerequisite_unit_refs"])
        self.assertIn("cairn:course:STAT1000J:notes", context["resource_refs"])
        self.assertIn("cairn:course:STAT1000J:lecture-5", context["resource_refs"])
        self.assertEqual(before, after)

    def test_planning_context_does_not_guess_when_no_course_matches(self):
        context = self.portfolio.planning_context({"query": "整理一个完全无关的手工目标"})
        self.assertEqual(context["matched_courses"], [])
        self.assertEqual(context["selected_project_id"], "")
        self.assertEqual(context["units"], [])


if __name__ == "__main__":
    unittest.main()

