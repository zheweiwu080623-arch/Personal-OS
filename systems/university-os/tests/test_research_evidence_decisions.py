from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os.research import ResearchWorkspace  # noqa: E402


class ResearchEvidenceDecisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-research-evidence-")
        self.addCleanup(self.tmp.cleanup)
        self.workspace = ResearchWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        self.project = self.workspace.create_project({
            "title": "Evidence decision test",
            "research_area": "research systems",
        })
        self.run = self.workspace.record_parallel_experiment_result({
            "project_id": self.project["id"],
            "job_id": "exp_evidence_1",
            "label": "Config A",
            "status": "COMPLETED",
            "log_ref": "runner.log",
            "result_status": "TEST_ONLY_COMPLETED",
            "configuration": {
                "evidence_token_budget": 4096,
                "fold_count": 5,
                "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
            },
        })

    def test_research_decision_keeps_run_evidence_scope_and_is_idempotent(self):
        payload = {
            "project_id": self.project["id"],
            "target_type": "RESEARCH_DECISION",
            "target_id": self.project["id"],
            "decision": "ACCEPTED",
            "reason": "Human reviewed the fixture comparison as a non-production observation.",
            "evidence_refs": [{
                "kind": "research_run",
                "run_id": self.run["id"],
                "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
            }],
            "evidence_run_ids": [self.run["id"]],
            "evidence_scope": "TEST_ONLY_SYNTHETIC_FIXTURE",
            "idempotency_key": "ledger:cs_test:decision_1",
        }
        first = self.workspace.decide(payload)
        second = self.workspace.decide(payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["target_type"], "RESEARCH_DECISION")
        self.assertEqual(first["evidence_run_ids"], [self.run["id"]])
        self.assertEqual(first["evidence_scope"], "TEST_ONLY_SYNTHETIC_FIXTURE")
        detail = self.workspace.project_detail(self.project["id"])
        decisions = [
            row for row in detail["decisions"]
            if row.get("target_type") == "RESEARCH_DECISION"
        ]
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["evidence_refs"][0]["run_id"], self.run["id"])

    def test_research_memo_keeps_selected_run_refs_and_is_idempotent(self):
        payload = {
            "title": "Fixture comparison memo",
            "memo_type": "RESEARCH_DECISION_BRIEF",
            "decision_brief": {"recommendation": "Treat fixture results as non-production evidence."},
            "evidence_refs": [{
                "kind": "research_run",
                "run_id": self.run["id"],
                "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
            }],
            "evidence_run_ids": [self.run["id"]],
            "evidence_scope": "TEST_ONLY_SYNTHETIC_FIXTURE",
            "idempotency_key": "ledger:cs_test:memo_1",
        }
        first = self.workspace.generate_memo(self.project["id"], payload)
        second = self.workspace.generate_memo(self.project["id"], payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["evidence_run_ids"], [self.run["id"]])
        self.assertEqual(first["evidence_scope"], "TEST_ONLY_SYNTHETIC_FIXTURE")
        self.assertIn(self.run["id"], first["evidence_refs"])
        self.assertTrue(any(
            isinstance(ref, dict) and ref.get("run_id") == self.run["id"]
            for ref in first["evidence_refs"]
        ))


if __name__ == "__main__":
    unittest.main()

