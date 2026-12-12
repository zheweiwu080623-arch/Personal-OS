from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_materials import LearningMaterialsService  # noqa: E402
from university_os.learning_portfolio import LearningPortfolio  # noqa: E402


class LearningMaterialsTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1g-materials-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.workspace = LearningWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        LearningPortfolio(self.workspace).bootstrap()
        self.service = LearningMaterialsService(self.workspace)

    def test_pending_material_is_idempotent_and_classification_is_authoritative(self):
        payload = {
            "cairn_ref": "cairn:learning-material:lm_test",
            "source_ref": "cairn:learning-material:lm_test",
            "source": "qq_official",
            "original_filename": "TOEFL Speaking.pdf",
            "media_type": "application/pdf",
            "size_bytes": 1024,
            "content_sha256": "A" * 64,
            "inspection_state": "RETRIEVED",
            "accompanying_text": "放进 TOEFL Speaking",
        }
        first = self.service.record(payload)
        second = self.service.record(payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["classification_state"], "PENDING")
        portfolio = LearningPortfolio(self.workspace).portfolio()
        domain = next(row for row in portfolio["domains"] if row["title"] == "英语与 TOEFL")
        accepted = self.service.classify(first["id"], {
            "project_id": domain["project"]["id"],
            "domain_id": domain["id"],
            "toefl_skill": "speaking",
            "reason": "user_confirmed",
        })
        self.assertEqual(accepted["classification_state"], "ACCEPTED")
        project = self.workspace.get_project(domain["project"]["id"])
        self.assertIn(payload["cairn_ref"], project["resource_refs"])
        state = self.workspace.state()
        self.assertEqual(
            sum(row["classification_state"] == "PENDING"
                for row in state["external_materials"]),
            0,
        )

    def test_reject_preserves_audit_record(self):
        row = self.service.record({
            "cairn_ref": "cairn:learning-material:lm_reject",
            "original_filename": "unknown.txt",
            "source": "qq_official",
        })
        rejected = self.service.reject(row["id"], "belongs elsewhere")
        self.assertEqual(rejected["classification_state"], "REJECTED")
        self.assertEqual(rejected["decision_history"][-1]["decision"], "REJECTED")
        self.assertEqual(len(self.workspace.state()["external_materials"]), 1)


if __name__ == "__main__":
    unittest.main()
