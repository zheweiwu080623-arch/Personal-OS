from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_portfolio import LearningPortfolio  # noqa: E402
from university_os.learning_toefl import TOEFLPackService  # noqa: E402


def sources():
    return [
        {
            "id": "toeflsrc_format",
            "title": "TOEFL iBT Test Content",
            "url": "https://www.ets.org/toefl/test-takers/ibt/about/content.html",
            "snapshot_ref": "cairn:learning-source:format",
            "authority": "ETS_OFFICIAL",
            "resource_type": "format",
            "inspection_state": "INSPECTED",
        },
        {
            "id": "toeflsrc_score",
            "title": "Understanding Scores",
            "url": "https://www.ets.org/toefl/test-takers/ibt/scores/understand-scores.html",
            "snapshot_ref": "cairn:learning-source:score",
            "authority": "ETS_OFFICIAL",
            "resource_type": "score_guidance",
            "inspection_state": "INSPECTED",
        },
        {
            "id": "toeflsrc_read",
            "title": "TOEFL iBT Reading",
            "url": "https://www.ets.org/toefl/test-takers/ibt/about/content/reading.html",
            "snapshot_ref": "cairn:learning-source:read",
            "authority": "ETS_OFFICIAL",
            "resource_type": "section_guidance",
            "inspection_state": "INSPECTED",
        },
        {
            "id": "toeflsrc_owl",
            "title": "Purdue OWL Academic Writing",
            "url": "https://owl.purdue.edu/academic-writing",
            "snapshot_ref": "cairn:learning-source:owl",
            "authority": "PUBLIC_EDUCATIONAL",
            "resource_type": "writing_reference",
            "inspection_state": "INSPECTED",
        },
    ]


class TOEFLPackTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1g-toefl-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.workspace = LearningWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        LearningPortfolio(self.workspace).bootstrap()
        self.service = TOEFLPackService(self.workspace)

    def test_pack_uses_existing_domain_without_creating_ninth_project(self):
        before = self.workspace.state()
        domain_before = next(
            row for row in before["learning_domains"] if row["key"] == "english_toefl"
        )
        unit_count = sum(
            row.get("project_id") == domain_before["project_id"]
            for row in before["units"]
        )
        pack = self.service.bootstrap({
            "sources": sources(),
            "priority_exam_date": None,
            "prior_official_score_summary": "103 (2025-03 legacy)",
        })
        after = self.workspace.state()
        self.assertEqual(len(after["projects"]), 8)
        self.assertEqual(len(before["projects"]), len(after["projects"]))
        domain = next(row for row in after["learning_domains"] if row["key"] == "english_toefl")
        self.assertEqual(pack["project_id"], domain["project_id"])
        self.assertEqual(pack["profile"]["target_overall"], "UNKNOWN")
        self.assertEqual(pack["profile"]["test_date_status"], "UNKNOWN")
        self.assertEqual(pack["source_coverage"]["inspected"], 4)
        handbook = self.workspace.get_handbook(pack["handbook_id"])
        self.assertIn("OFFICIAL FACT", handbook["markdown"])
        self.assertIn("来源映射", handbook["markdown"])
        self.assertIn("旧版 0–120", handbook["markdown"])
        self.assertEqual(len(self.workspace.get_project(pack["project_id"])["units"]), unit_count)

    def test_profile_and_skill_status_keep_unknowns(self):
        pack = self.service.bootstrap({"sources": sources()})
        updated = self.service.update_profile({
            "target_overall": "UNKNOWN",
            "intended_test_date": "2027-01-16/17",
            "test_date_status": "PLANNED_NOT_REGISTERED",
        })
        self.assertEqual(updated["profile"]["target_overall"], "UNKNOWN")
        self.assertEqual(updated["profile"]["test_date_status"], "PLANNED_NOT_REGISTERED")
        skill = self.service.set_skill_baseline("reading", {
            "baseline_state": "BASELINE_PENDING",
            "next_action": "完成一次短阅读诊断。",
        })
        self.assertEqual(skill["skills"]["reading"]["baseline_state"], "BASELINE_PENDING")
        dashboard = self.service.dashboard()
        self.assertTrue(dashboard["exists"])
        self.assertEqual(dashboard["grape_post_2026_count"], 0)

    def test_refresh_sources_updates_provenance_without_changing_profile(self):
        pack = self.service.bootstrap({
            "sources": sources(),
            "target_overall": "UNKNOWN",
            "intended_test_date": "2027-01-16/17",
            "test_date_status": "PLANNED_NOT_REGISTERED",
        })
        refreshed_sources = sources()
        refreshed_sources[-1] = {
            **refreshed_sources[-1],
            "checked_at": "2026-11-21T16:40:00+08:00",
            "inspection_state": "METADATA_ONLY",
        }
        refreshed = self.service.refresh_sources({"sources": refreshed_sources})
        self.assertEqual(refreshed["id"], pack["id"])
        self.assertEqual(refreshed["profile"]["target_overall"], "UNKNOWN")
        self.assertEqual(
            refreshed["profile"]["test_date_status"],
            "PLANNED_NOT_REGISTERED",
        )
        self.assertEqual(refreshed["source_coverage"]["metadata_only"], 1)
        self.assertEqual(
            refreshed["sources"][-1]["checked_at"],
            "2026-11-21T16:40:00+08:00",
        )


if __name__ == "__main__":
    unittest.main()
