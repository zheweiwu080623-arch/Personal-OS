from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os.research import ResearchValidationError, ResearchWorkspace  # noqa: E402
from university_os.research_retrieval.runner import run_fixture_experiment  # noqa: E402


FIXTURE = (
    pathlib.Path(__file__).resolve().parent
    / "fixtures"
    / "research_retrieval"
    / "test_only_synthetic_longmemeval_s.json"
)


class ResearchParallelExperimentTests(unittest.TestCase):
    def test_fixture_runner_accepts_whitelisted_budget_and_folds_and_keeps_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            custom = run_fixture_experiment(
                dataset_path=FIXTURE,
                output_root=root / "custom",
                budget=4096,
                fold_count=3,
            )
            self.assertEqual(custom["evidence_token_budget"], 4096)
            manifest_path = next((root / "custom").glob("*/RUN_MANIFEST.json"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["config"]["evidence_token_budget"], 4096)
            self.assertEqual(manifest["config"]["fold_count"], 3)

            default = run_fixture_experiment(
                dataset_path=FIXTURE,
                output_root=root / "default",
            )
            self.assertEqual(default["evidence_token_budget"], 8192)
            manifest_default = json.loads(
                next((root / "default").glob("*/RUN_MANIFEST.json")).read_text(encoding="utf-8")
            )
            self.assertEqual(manifest_default["config"]["fold_count"], 5)

            with self.assertRaises(ValueError):
                run_fixture_experiment(
                    dataset_path=FIXTURE,
                    output_root=root / "bad",
                    budget=1,
                )
            with self.assertRaises(ValueError):
                run_fixture_experiment(
                    dataset_path=FIXTURE,
                    output_root=root / "bad2",
                    fold_count=99,
                )

    def test_record_parallel_experiment_result_is_idempotent_and_relative_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = ResearchWorkspace(pathlib.Path(tmp))
            workspace.initialize()
            project = workspace.create_topic({
                "title": "Parallel topic",
                "research_area": "Retrieval",
            })["project"]
            payload = {
                "project_id": project["id"],
                "job_id": "exp_abc_1",
                "label": "Config A",
                "status": "COMPLETED",
                "configuration": {
                    "evidence_token_budget": 4096,
                    "fold_count": 3,
                    "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
                },
                "metrics": {"deterministic_query_feature_router": {"evidence_session_ndcg@10": 0.5}},
                "result_status": "INCONCLUSIVE",
                "artifact_refs": ["TEST_ONLY_synthetic_x/RUN_RESULT.json"],
                "log_ref": "runner.log",
                "started_at": "2026-12-15T00:00:00+00:00",
                "ended_at": "2026-12-15T00:00:01+00:00",
                "command": "research retrieval test-fixtures (TEST_ONLY synthetic fixture)",
            }
            first = workspace.record_parallel_experiment_result(payload)
            second = workspace.record_parallel_experiment_result(payload)
            self.assertEqual(first["id"], second["id"])
            self.assertEqual(first["status"], "COMPLETED")
            self.assertEqual(first["plan_class"], "PARALLEL_FIXTURE")
            self.assertEqual(first["fixture_mode"], "TEST_ONLY_SYNTHETIC_FIXTURE")
            self.assertEqual(first["configuration"]["job_id"], "exp_abc_1")
            detail = workspace.project_detail(project["id"])
            self.assertEqual(len(detail["runs"]), 1)
            self.assertEqual(detail["runs"][0]["metrics"]["deterministic_query_feature_router"]["evidence_session_ndcg@10"], 0.5)

            with self.assertRaises(ResearchValidationError):
                workspace.record_parallel_experiment_result({**payload, "job_id": "exp_abs", "artifact_refs": ["../escape.json"]})
            with self.assertRaises(ResearchValidationError):
                workspace.record_parallel_experiment_result({**payload, "job_id": "exp_nolog", "log_ref": ""})


if __name__ == "__main__":
    unittest.main()
