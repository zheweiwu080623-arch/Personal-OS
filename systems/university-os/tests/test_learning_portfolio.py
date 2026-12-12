"""Focused tests for G1-D course lifecycle and portfolio bootstrap."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningValidationError, LearningWorkspace  # noqa: E402
from university_os.learning_portfolio import LearningPortfolio  # noqa: E402


class LearningPortfolioTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1d-portfolio-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.data)
        self.workspace.initialize()
        self.portfolio = LearningPortfolio(self.workspace)

    def test_bootstrap_creates_exact_initial_portfolio_and_is_idempotent(self):
        first = self.portfolio.bootstrap()
        self.assertEqual(first["profiles"], 4)
        self.assertEqual(first["offerings"], 4)
        self.assertEqual(first["domains"], 4)
        self.assertEqual(first["projects"], 8)
        self.assertEqual(first["units"], 8)

        snapshot = self.portfolio.portfolio()
        self.assertEqual(snapshot["counts"]["course_profiles"], 4)
        self.assertEqual(snapshot["counts"]["course_offerings"], 4)
        self.assertEqual(snapshot["counts"]["learning_domains"], 4)
        self.assertEqual(
            {row["course_code"] for row in snapshot["courses"]},
            {"ENGL1000J", "STAT1000J", "ENGR1010J", "MATH1860"},
        )
        self.assertEqual(
            {row["title"] for row in snapshot["domains"]},
            {"英语与 TOEFL", "程序设计", "基本计算机知识", "AI 与 Agent"},
        )

        second = self.portfolio.bootstrap()
        self.assertEqual(second, {
            "profiles": 0,
            "offerings": 0,
            "domains": 0,
            "projects": 0,
            "units": 0,
        })
        after = self.portfolio.portfolio()
        self.assertEqual(after["counts"], snapshot["counts"])

    def test_fast_course_onboarding_reuses_profile_across_semesters(self):
        self.portfolio.bootstrap()
        first = self.portfolio.add_course({
            "course_code": "CS2000J",
            "name": "数据结构与算法",
            "semester": "SP27",
            "resource_state": "READY",
            "material_count": 2,
            "resource_refs": [
                "cairn:course:CS2000J/notes.md",
                "cairn:course:CS2000J/assignment.pdf",
            ],
            "topics": ["复杂度", "树", "图"],
        })
        self.assertTrue(first["created"])
        self.assertEqual(first["offering"]["status"], "ACTIVE")
        self.assertEqual(first["offering"]["project"]["unit_count"], 3)
        self.assertEqual(
            [row["title"] for row in first["offering"]["domains"]],
            ["程序设计"],
        )

        again = self.portfolio.add_course({
            "course_code": "CS2000J",
            "name": "数据结构与算法",
            "semester": "SP27",
        })
        self.assertFalse(again["created"])
        next_term = self.portfolio.add_course({
            "course_code": "CS2000J",
            "name": "数据结构与算法",
            "semester": "FA27",
            "topics": ["图算法"],
        })
        self.assertTrue(next_term["created"])
        snapshot = self.portfolio.portfolio()
        self.assertEqual(snapshot["counts"]["course_profiles"], 5)
        cs_offerings = [
            row for row in snapshot["courses"] if row["course_code"] == "CS2000J"
        ]
        self.assertEqual({row["semester"] for row in cs_offerings}, {"SP27", "FA27"})

    def test_batch_onboarding_continues_after_one_failure(self):
        self.portfolio.bootstrap()
        result = self.portfolio.batch_add_courses([
            {
                "course_code": "PHYS2000J",
                "name": "普通物理",
                "semester": "SP27",
                "topics": ["力学"],
            },
            {"course_code": "", "name": ""},
            {
                "course_code": "BIO2000J",
                "name": "生物学导论",
                "semester": "SP27",
                "topics": ["细胞"],
            },
        ])
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(len(result["failures"]), 1)
        self.assertEqual(result["failures"][0]["index"], 1)

    def test_resource_sync_accepts_stable_refs_and_rejects_local_paths(self):
        self.portfolio.bootstrap()
        self.portfolio.sync_course_resources([{
            "course_code": "ENGL1000J",
            "semester": "FA26",
            "material_count": 1,
            "resource_refs": ["cairn:course:ENGL1000J/essay-guide.pdf"],
        }])
        course = next(
            row for row in self.portfolio.portfolio()["courses"]
            if row["course_code"] == "ENGL1000J"
        )
        self.assertEqual(course["resource_state"], "DISCOVERED")
        self.assertEqual(course["material_count"], 1)
        with self.assertRaises(LearningValidationError):
            self.portfolio.sync_course_resources([{
                "course_code": "ENGL1000J",
                "semester": "FA26",
                "resource_refs": ["C:\\private\\course.pdf"],
            }])

    def test_completion_review_and_archive_preserve_evidence(self):
        self.portfolio.bootstrap()
        course = next(
            row for row in self.portfolio.portfolio()["courses"]
            if row["course_code"] == "MATH1860"
        )
        project = self.workspace.get_project(course["project"]["id"])
        session = self.workspace.start_session(project["units"][0]["id"])
        evidence = self.workspace.save_evidence(
            session["id"],
            answer="这是保留下来的课程学习回答。",
            notes="归档后仍应可读。",
            self_assessment="UNDERSTOOD",
        )
        review = self.portfolio.completion_review(course["id"])
        self.assertEqual(review["evidence_count"], 1)
        self.assertEqual(review["studied_units"], 1)

        archived = self.portfolio.update_offering(course["id"], {
            "status": "ARCHIVED",
            "archive_summary": "用户确认课程归档；保留全部学习记录。",
        })
        self.assertEqual(archived["status"], "ARCHIVED")
        reopened = LearningWorkspace(self.data).get_project(course["project"]["id"])
        self.assertEqual(reopened["evidence"][0]["id"], evidence["id"])
        self.assertEqual(reopened["evidence"][0]["notes"], "归档后仍应可读。")

    def test_generated_gpt_project_links_to_course_and_ai_domain_without_clone(self):
        self.portfolio.bootstrap()
        generated = self.workspace.create_project(
            title="Transformer and Attention Foundations for a Basic GPT",
            objective="为 ENGR1010J 的 GPT 项目建立基础。",
            motivation="课程项目与长期 AI 方向。",
        )
        before = self.portfolio.portfolio()
        linked = self.portfolio.associate_project(
            generated["id"],
            demand="Prepare for implementing a basic GPT in ENGR1010J.",
            title=generated["title"],
        )
        self.assertEqual(len(linked["offering_ids"]), 1)
        self.assertEqual(len(linked["domain_ids"]), 1)
        after = self.portfolio.portfolio()
        self.assertEqual(after["counts"]["course_offerings"], before["counts"]["course_offerings"])
        engr = next(row for row in after["courses"] if row["course_code"] == "ENGR1010J")
        self.assertIn(generated["id"], engr["related_project_ids"])
        ai = next(row for row in after["domains"] if row["title"] == "AI 与 Agent")
        self.assertIn(generated["id"], ai["related_project_ids"])
        self.assertFalse(self.workspace.get_project(generated["id"])["portfolio_visible"])

    def test_content_enrichment_replaces_placeholders_and_is_idempotent(self):
        self.portfolio.bootstrap()
        result = self.portfolio.enrich_content({
            "courses": {
                "ENGR1010J": {
                    "source_state": "INSPECTED",
                    "unit_plans": [
                        {
                            "title": "Pointer and Array Tracing",
                            "source_state": "INSPECTED",
                            "resource_refs": ["cairn:course:ENGR1010J/pointer.pdf"],
                        },
                        {
                            "title": "Midterm Debugging Practice",
                            "source_state": "INSPECTED",
                            "resource_refs": ["cairn:course:ENGR1010J/midterm.pdf"],
                        },
                    ],
                },
            },
            "domains": {
                "ai_agent": {
                    "topics": ["Attention", "Transformer", "Agent Evaluation"],
                    "source_state": "DISCOVERED",
                },
            },
        })
        self.assertGreaterEqual(len(result["updated_unit_ids"]), 4)
        portfolio = self.portfolio.portfolio()
        engr = next(row for row in portfolio["courses"] if row["course_code"] == "ENGR1010J")
        self.assertEqual(engr["resource_state"], "MAPPED")
        detail = self.workspace.get_project(engr["project"]["id"])
        self.assertEqual(detail["units"][0]["title"], "Pointer and Array Tracing")
        self.assertEqual(detail["units"][0]["source_state"], "INSPECTED")
        self.assertNotEqual(detail["next_action"]["label"], "开始学习：课程启动：资料盘点与目标确认")
        before = len(detail["units"])
        self.portfolio.enrich_content({
            "courses": {
                "ENGR1010J": {
                    "unit_plans": [
                        {
                            "title": "Pointer and Array Tracing",
                            "source_state": "INSPECTED",
                            "resource_refs": ["cairn:course:ENGR1010J/pointer.pdf"],
                        },
                    ],
                },
            },
            "domains": {},
        })
        self.assertEqual(len(self.workspace.get_project(engr["project"]["id"])["units"]), before)

    def test_existing_handbook_import_is_idempotent_and_links_ai_domain(self):
        self.portfolio.bootstrap()
        payload = {
            "title": "Transformer Handbook",
            "markdown": "# Transformer\n\n$$QK^T/\\sqrt{d_k}$$",
            "source_sha256": "a" * 64,
            "source_ref": "artifact:test/transformer.md",
            "proposal_id": "lprop_test",
            "resource_refs": ["cairn:course:ENGR1010J/notes.md"],
        }
        first = self.portfolio.import_handbook(payload)
        second = self.portfolio.import_handbook(payload)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["handbook"]["id"], second["handbook"]["id"])
        portfolio = self.portfolio.portfolio()
        self.assertEqual(portfolio["counts"]["handbooks"], 1)
        ai = next(row for row in portfolio["domains"] if row["title"] == "AI 与 Agent")
        engr = next(row for row in portfolio["courses"] if row["course_code"] == "ENGR1010J")
        self.assertIn(engr["project"]["id"], ai["related_project_ids"])


if __name__ == "__main__":
    unittest.main()
