import json
import tempfile
import time
import unittest
from pathlib import Path

from schedule_agents.research_experiments import (
    ExperimentWorker,
    jobs_dir,
    runs_root,
    validate_experiment_config,
)


def write_job(root, job_id, *, label="A", budget=4096, folds=5, status="QUEUED", **extra):
    job = {
        "schema": "personal-os.research.experiment-job.v1",
        "job_id": job_id,
        "project_id": "rproj_test",
        "label": label,
        "config": {
            "label": label,
            "budget": budget,
            "fold_count": folds,
            "mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
        },
        "status": status,
        "created_at": "2026-12-15T00:00:00+00:00",
        "cancel_requested": False,
        **extra,
    }
    directory = jobs_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{job_id}.json").write_text(json.dumps(job), encoding="utf-8")
    return job


def read_job(root, job_id):
    return json.loads((jobs_dir(root) / f"{job_id}.json").read_text(encoding="utf-8"))


class FakeProc:
    def __init__(self, rc=None, pid=4242):
        self.rc = rc
        self.pid = pid

    def poll(self):
        return self.rc

    def kill(self):
        self.rc = -9


class ResearchExperimentWorkerTests(unittest.TestCase):
    def test_validate_experiment_config_enforces_whitelists(self):
        cfg = validate_experiment_config({"project_id": "rproj_abc", "label": "A", "budget": 4096, "fold_count": 5})
        self.assertEqual(cfg["budget"], 4096)
        self.assertEqual(cfg["fold_count"], 5)
        self.assertEqual(cfg["mode"], "TEST_ONLY_SYNTHETIC_FIXTURE")
        with self.assertRaises(ValueError):
            validate_experiment_config({"project_id": "rproj_abc", "budget": 9999})
        with self.assertRaises(ValueError):
            validate_experiment_config({"project_id": "rproj_abc", "fold_count": 7})
        with self.assertRaises(ValueError):
            validate_experiment_config({"project_id": "../bad", "budget": 4096, "fold_count": 5})
        with self.assertRaises(ValueError):
            validate_experiment_config({"project_id": "rproj_abc", "budget": 4096, "fold_count": 5, "mode": "REAL_BENCHMARK"})

    def test_tick_runs_parallel_jobs_in_isolated_dirs_and_records_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_job(root, "exp_a", label="A", budget=4096, folds=5)
            write_job(root, "exp_b", label="B", budget=8192, folds=3)
            spawned = []
            recorded = []

            def spawn(job, run_dir):
                spawned.append((job["job_id"], run_dir))
                subdir = run_dir / "TEST_ONLY_synthetic_x"
                subdir.mkdir(parents=True, exist_ok=True)
                (subdir / "RUN_RESULT.json").write_text(
                    json.dumps(
                        {
                            "result_status": "INCONCLUSIVE",
                            "evidence_token_budget": job["config"]["budget"],
                            "metrics_by_method": {
                                "deterministic_query_feature_router": {
                                    "evidence_session_ndcg@10": 0.5,
                                    "evidence_session_recall@5": 0.25,
                                }
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                (run_dir / "runner.log").write_text("ok\n", encoding="utf-8")
                return FakeProc(rc=0, pid=100 + len(spawned))

            def record(job):
                recorded.append(job["job_id"])
                return {"ok": True, "data": {"id": f"rrun_{job['job_id']}"}}

            worker = ExperimentWorker(
                writeback_dir=root,
                max_parallel=1,
                spawn=spawn,
                record=record,
            )
            first = worker.tick()
            self.assertEqual(first["started"], 1)
            self.assertEqual(first["running"], 1)
            self.assertEqual(len(spawned), 1)
            self.assertEqual(read_job(root, "exp_a")["status"], "RUNNING")
            self.assertEqual(read_job(root, "exp_b")["status"], "QUEUED")
            self.assertEqual(spawned[0][1], runs_root(root) / "rproj_test" / "exp_a")

            second = worker.tick()
            self.assertEqual(second["finished"], 1)
            self.assertEqual(second["started"], 1)
            job_a = read_job(root, "exp_a")
            self.assertEqual(job_a["status"], "COMPLETED")
            self.assertTrue(job_a["uos_recorded"])
            self.assertEqual(job_a["uos_run_id"], "rrun_exp_a")
            self.assertEqual(job_a["result_status"], "INCONCLUSIVE")
            self.assertIn("TEST_ONLY_synthetic_x/RUN_RESULT.json", job_a["artifact_refs"])
            self.assertEqual(job_a["metrics"]["deterministic_query_feature_router"]["evidence_session_ndcg@10"], 0.5)
            self.assertEqual(read_job(root, "exp_b")["status"], "RUNNING")
            self.assertNotEqual(spawned[0][1], spawned[1][1])
            self.assertEqual(recorded, ["exp_a"])

            third = worker.tick()
            self.assertEqual(third["finished"], 1)
            self.assertEqual(read_job(root, "exp_b")["status"], "COMPLETED")
            self.assertEqual(sorted(recorded), ["exp_a", "exp_b"])

    def test_cancel_and_timeout_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_job(root, "exp_cancel", cancel_requested=True)
            worker = ExperimentWorker(writeback_dir=root, spawn=lambda j, d: FakeProc(rc=None), record=lambda j: {"ok": True})
            worker.tick()
            cancelled = read_job(root, "exp_cancel")
            self.assertEqual(cancelled["status"], "CANCELLED")

            write_job(root, "exp_timeout", status="RUNNING")
            proc = FakeProc(rc=None)
            worker._procs["exp_timeout"] = (proc, time.time() - 1000)
            worker.timeout_s = 1
            recorded = []
            worker._record_fn = lambda job: recorded.append(job["job_id"]) or {"ok": True}
            worker.tick()
            timed_out = read_job(root, "exp_timeout")
            self.assertEqual(timed_out["status"], "FAILED")
            self.assertIn("timeout", timed_out["error"])
            self.assertEqual(recorded, ["exp_timeout"])

    def test_orphan_running_job_is_failed_not_treated_as_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_job(root, "exp_orphan", status="RUNNING")
            recorded = []
            worker = ExperimentWorker(
                writeback_dir=root,
                record=lambda job: recorded.append(job["job_id"]) or {"ok": True},
            )
            worker.tick()
            job = read_job(root, "exp_orphan")
            self.assertEqual(job["status"], "FAILED")
            self.assertIn("worker restarted", job["error"])
            self.assertEqual(recorded, ["exp_orphan"])


if __name__ == "__main__":
    unittest.main()
