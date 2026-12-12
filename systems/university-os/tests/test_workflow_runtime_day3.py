"""Day 3 focused tests for workflow runtime ownership and failure governance."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, integration, workflow_runner, workflow_runs  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402
from university_os.workflow_runtime import WorkflowRuntimeStore  # noqa: E402


class RuntimeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-d3-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.store = workflow_runs.WorkflowRunStore(self.dir)
        self.runtime = WorkflowRuntimeStore(self.dir)
        self.probe_name = "_day3_probe"

    def tearDown(self):
        workflow_runner.WORKFLOWS.pop(self.probe_name, None)
        workflow_runner.WORKFLOWS.pop("_day3_fail", None)

    def add_probe(self, fn):
        workflow_runner.WORKFLOWS[self.probe_name] = fn

    def run_probe(self, scheduled_at, **kw):
        return workflow_runner.run(
            self.svc, self.probe_name, scheduled_at=scheduled_at,
            managed=True, **kw
        )


class TestSingleFlight(RuntimeBase):
    def test_two_concurrent_starts_share_one_session(self):
        entered = threading.Event()
        release = threading.Event()

        def probe(svc, *, date=""):
            entered.set()
            release.wait(3)
            return {"report_path": "", "markdown": "", "data": {}, "actions_proposed": []}

        self.add_probe(probe)
        first = {}

        def start_first():
            first["rec"] = self.run_probe("2026-11-18T10:00:00+08:00")

        thread = threading.Thread(target=start_first)
        thread.start()
        self.assertTrue(entered.wait(2), "first workflow did not enter")
        second = self.run_probe("2026-11-18T10:00:00+08:00")
        release.set()
        thread.join(3)
        self.assertTrue(second.get("duplicate"), second)
        self.assertEqual(second.get("job_id"), first["rec"].get("job_id"))
        self.assertEqual(len(self.store.merged()), 1)
        self.assertEqual(len(self.svc.sessions.all()), 1,
                         "duplicate trigger must not create a second session")

    def test_scheduled_retry_waits_for_retry_deadline(self):
        def fail(svc, *, date=""):
            raise ConnectionError("temporary network outage")

        self.add_probe(fail)
        first = self.run_probe("2026-11-18T10:00:00+08:00")
        self.assertEqual(first["status"], "failed")
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "RETRY_WAIT")
        self.assertTrue(projection["next_retry_at"])
        again = self.run_probe("2026-11-18T10:01:00+08:00", trigger="schedule")
        self.assertEqual(again["status"], "retry_wait")
        self.assertEqual(len(self.store.merged()), 1,
                         "a retry wait must not create a new run")


class TestCircuit(RuntimeBase):
    def test_third_failure_opens_and_fourth_is_rejected(self):
        state = {"n": 0}

        def fail(svc, *, date=""):
            state["n"] += 1
            raise ConnectionError(f"transient failure {state['n']}")

        self.add_probe(fail)
        first = self.run_probe("2026-11-18T10:00:00+08:00")
        second = self.run_probe("2026-11-18T10:01:00+08:00")
        third = self.run_probe("2026-11-18T10:02:00+08:00")
        self.assertEqual([first["status"], second["status"], third["status"]],
                         ["failed", "failed", "blocked"])
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "CIRCUIT_OPEN")
        self.assertTrue(projection["manual_recovery_available"])
        fourth = self.run_probe("2026-11-18T10:03:00+08:00")
        self.assertEqual(fourth["status"], "blocked")
        self.assertEqual(len(self.store.merged()), 3)
        self.assertEqual(len(self.runtime.receipts_tail(self.probe_name, 10)), 3)
        self.assertEqual(len(self.svc.sessions.all()), 1,
                         "automatic retries must keep one logical session")
        refs = {r["session_ref"] for r in self.runtime.receipts_tail(self.probe_name, 10)}
        self.assertEqual(len(refs), 1)

    def test_manual_recovery_preserves_history_and_resets_counter(self):
        state = {"fail": True}

        def probe(svc, *, date=""):
            if state["fail"]:
                raise ConnectionError("transient failure")
            return {"report_path": "", "markdown": "", "data": {}, "actions_proposed": []}

        self.add_probe(probe)
        for minute in (0, 1):
            rec = self.run_probe(f"2026-11-18T10:{minute:02d}:00+08:00")
            self.assertEqual(rec["status"], "failed")
        before = self.runtime.receipts_tail(self.probe_name, 10)
        third = self.run_probe("2026-11-18T10:02:00+08:00")
        self.assertEqual(third["status"], "blocked")
        before = self.runtime.receipts_tail(self.probe_name, 10)
        state["fail"] = False
        recovered = self.run_probe(
            "2026-11-18T10:03:00+08:00", manual_recovery=True,
            recovery_reason="user reviewed receipt", principal="unit-test",
        )
        self.assertEqual(recovered["status"], "done")
        after = self.runtime.receipts_tail(self.probe_name, 10)
        self.assertEqual(len(after), len(before) + 1)
        self.assertEqual(before[-1]["status"], "FAILED")
        self.assertEqual(after[-1]["status"], "SUCCEEDED")
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "SUCCEEDED")
        self.assertEqual(projection["circuit_state"], "CLOSED")
        self.assertEqual(projection["consecutive_failures"], 0)
        self.assertEqual(projection["last_recovery_request"]["principal"], "unit-test")
        self.assertEqual(
            len({r["session_ref"] for r in after}), 2,
            "manual recovery creates a new generation/session but keeps old receipts",
        )

    def test_health_projection_exposes_runtime_without_empty_defaults(self):
        def fail(svc, *, date=""):
            raise ConnectionError("temporary failure")

        original = workflow_runner.WORKFLOWS.get("world_observation_loop")
        workflow_runner.WORKFLOWS["world_observation_loop"] = fail
        try:
            for minute in (0, 1):
                workflow_runner.run(
                    self.svc, "world_observation_loop",
                    scheduled_at=f"2026-11-18T10:{minute:02d}:00+08:00",
                    managed=True,
                )
            self.assertEqual(workflow_runner.run(
                self.svc, "world_observation_loop",
                scheduled_at="2026-11-18T10:02:00+08:00", managed=True,
            )["status"], "blocked")
        finally:
            workflow_runner.WORKFLOWS["world_observation_loop"] = original
        payload = integration.health_snapshot(self.svc)
        runtime = payload["data"]["workflow_runtime"]
        self.assertEqual(runtime["status"], "CIRCUIT_OPEN")
        self.assertEqual(runtime["consecutive_failures"], 3)
        self.assertTrue(runtime["last_receipt"]["receipt_ref"].startswith("wfrcpt_"))

    def test_permanent_failure_requires_manual_recovery(self):
        def permanent(svc, *, date=""):
            raise ValueError("invalid fixture input")

        self.add_probe(permanent)
        first = self.run_probe("2026-11-18T11:00:00+08:00")
        self.assertEqual(first["status"], "failed")
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "FAILED")
        self.assertEqual(projection["next_retry_at"], "")
        self.assertTrue(projection["manual_recovery_available"])
        second = self.run_probe("2026-11-18T11:01:00+08:00", trigger="schedule")
        self.assertEqual(second["status"], "blocked")
        self.assertEqual(len(self.store.merged()), 1)


class TestRestartRecovery(RuntimeBase):
    def test_dead_active_owner_becomes_interrupted_without_rerun(self):
        claim = self.runtime.claim(
            self.probe_name, scheduled_at="2026-11-18T10:00:00+08:00",
            trigger="schedule", timeout_sec=60,
        )
        self.assertTrue(claim["ok"])
        state_path = self.dir / "store" / "workflow_runtime.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        active = state["workflows"][self.probe_name]["active"]
        active["heartbeat_at"] = "2020-01-01T00:00:00+00:00"
        active["pid"] = 2_147_483_647
        active["creation_time"] = 1
        state_path.write_text(json.dumps(state), encoding="utf-8")
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "INTERRUPTED")
        self.assertEqual(projection["process_termination"], "termination_unconfirmed")
        receipts = self.runtime.receipts_tail(self.probe_name, 10)
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["failure_code"], "BACKEND_INTERRUPTION")
        claim = self.runtime.claim(
            self.probe_name, scheduled_at="2026-11-18T10:01:00+08:00",
            trigger="manual_recovery", manual_recovery=True,
            recovery_reason="try recovery",
        )
        self.assertFalse(claim["ok"])
        self.assertEqual(claim["reason"], "TERMINATION_UNCONFIRMED")

    def test_projection_never_calls_unconfirmed_termination_stopped(self):
        claim = self.runtime.claim(
            self.probe_name, scheduled_at="2026-11-18T12:00:00+08:00",
            trigger="schedule", timeout_sec=60,
        )
        self.assertTrue(claim["ok"])
        state_path = self.dir / "store" / "workflow_runtime.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        wf = state["workflows"][self.probe_name]
        wf["active"] = None
        wf["last_termination_state"] = "termination_unconfirmed"
        wf["last_failure"] = {"code": "PROCESS_CRASH", "summary": "kill unverified",
                              "retryable": False}
        wf["consecutive_failures"] = 1
        wf["manual_recovery_required"] = True
        state_path.write_text(json.dumps(state), encoding="utf-8")
        projection = self.runtime.projection(self.probe_name)
        self.assertEqual(projection["status"], "TERMINATION_UNCONFIRMED")
        self.assertFalse(projection["manual_recovery_available"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
