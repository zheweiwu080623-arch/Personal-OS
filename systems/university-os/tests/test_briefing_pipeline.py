"""End-to-end briefing, observation-phase and bounded schedule checks."""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import briefings, config, observations, workflow_runner  # noqa: E402
from university_os.adapters.agent import manifest                         # noqa: E402
from university_os.evidence import adapters as adapter_mod               # noqa: E402
from university_os.evidence.adapters.base import SourceAdapter           # noqa: E402
from university_os.evidence.model import Evidence                        # noqa: E402
from university_os.orchestrator import build_services                    # noqa: E402
from university_os.protocol import tools                                 # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))


class FakeCairn:
    def __init__(self, tasks=None, focus=None):
        self._tasks = list(tasks or [])
        self._focus = list(focus or [])

    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"tasks": self._tasks, "count": len(self._tasks)}}

    def tasks(self, status="open", q="", limit=30):
        return self.tasks_full(limit)

    def focus_sessions(self, limit=100):
        return {"ok": True, "data": {"sessions": self._focus, "count": len(self._focus)}}

    def today(self):
        return {"ok": True, "events": [], "due_today": []}

    def health(self):
        return {"ok": True}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-briefing-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.day = dt.datetime.now(TZ).date()
        self.today = self.day.isoformat()
        self.yesterday = (self.day - dt.timedelta(days=1)).isoformat()
        self.svc.cairn = FakeCairn([
            {"title": "完成课程报告", "status": "done", "due_at": self.yesterday, "id": "done-1"},
            {"title": "复习数学分析", "status": "todo", "due_at": self.yesterday, "id": "miss-1"},
            {"title": "提交 Canvas 作业", "status": "todo", "due_at": self.today, "id": "today-1"},
        ])


class TestBriefingArtifacts(Base):
    def test_morning_has_contract_fields_and_at_most_three_top_items(self):
        self.svc.evidence.add(Evidence(
            source="fs:course", source_type="FILESYSTEM", subject="完成课程报告",
            event="file_exists", confidence="HIGH",
            data={"path": str(self.dir / "report.md")},
            created_at=f"{self.yesterday}T20:00:00+08:00",
            timestamp=f"{self.yesterday}T20:00:00+08:00"))
        self.svc.evidence.add(Evidence(
            source="pigeon:local", source_type="EXTERNAL_API", subject="send:test",
            event="execution_receipt",
            data={"executor": "pigeon", "action_ref": "send:test", "result": "sent",
                  "status": "completed", "raw_ref": "outbox/test.eml.sent"},
            created_at=f"{self.today}T08:00:00+08:00",
            timestamp=f"{self.today}T08:00:00+08:00",
            confidence="LOW"))

        run = briefings.generate_now(self.svc, briefings.MORNING, target_date=self.today)
        self.assertEqual(run["status"], "done")
        record = briefings.BriefingStore(self.dir).query(
            briefings.MORNING, self.today)

        for field in briefings.REQUIRED_FIELDS:
            self.assertIn(field, record)
        self.assertIn(record["status"], (briefings.READY, briefings.PARTIAL))
        if record["status"] == briefings.PARTIAL:
            self.assertTrue(record["unknowns"], "PARTIAL 必须说明证据缺口")
        self.assertLessEqual(len(record["top_items"]), 3)
        self.assertEqual(record["generation_run_id"], run["job_id"])
        self.assertEqual(len(record["actions_actually_executed"]), 1)
        self.assertTrue(record["evidence_refs"])
        self.assertEqual(record["kind"], briefings.MORNING)

        api = tools.call(self.svc, "uos.briefing.get",
                         {"kind": "MORNING", "target_date": self.today})
        self.assertTrue(api["ok"])
        self.assertEqual(api["data"]["briefing_id"], record["briefing_id"])
        self.assertTrue(manifest.read_only_allowed("uos.briefing.get"))

    def test_evening_uses_completion_authority_without_upgrading_status_only(self):
        run = briefings.generate_now(self.svc, briefings.EVENING, target_date=self.today)
        self.assertEqual(run["status"], "done")
        record = briefings.BriefingStore(self.dir).query(briefings.EVENING, self.today)
        states = {row["title"]: row["state"] for row in record["completion_states"]}
        self.assertEqual(states["提交 Canvas 作业"], "NOT_COMPLETED")
        self.assertNotIn("DONE", states.values())
        self.assertLessEqual(len(record["top_items"]), 3)

    def test_missing_briefing_is_explicitly_not_generated(self):
        record = briefings.BriefingStore(self.dir).query(
            briefings.MORNING, "2020-01-01")
        self.assertEqual(record["status"], briefings.NOT_GENERATED)
        self.assertEqual(record["briefing_id"], "")
        self.assertTrue(record["unknowns"])


class TestBoundedScheduling(Base):
    def test_due_slot_runs_once_through_the_real_runner(self):
        now = dt.datetime.fromisoformat(f"{self.yesterday}T08:30:00+08:00")
        first = briefings.run_due(self.svc, now=now, isolate=False)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["kind"], briefings.MORNING)
        self.assertEqual(first[0]["run"]["trigger"], "schedule")
        self.assertEqual(first[0]["run"]["status"], "done")
        second = briefings.run_due(self.svc, now=now, isolate=False)
        self.assertEqual(second, [])

    def test_evening_uses_the_same_scheduler(self):
        morning = briefings.generate_now(
            self.svc, briefings.MORNING, target_date=self.yesterday)
        self.assertEqual(morning["status"], "done")
        now = dt.datetime.fromisoformat(f"{self.yesterday}T21:30:00+08:00")
        result = briefings.run_due(self.svc, now=now, isolate=False)
        self.assertEqual([row["kind"] for row in result], [briefings.EVENING])
        self.assertEqual(result[0]["run"]["trigger"], "schedule")
        self.assertEqual(result[0]["run"]["scheduled_at"][:16],
                         f"{self.yesterday}T21:00")

    def test_early_debug_run_does_not_suppress_the_real_slot(self):
        target = (self.day + dt.timedelta(days=1)).isoformat()
        briefings.generate_now(self.svc, briefings.MORNING, target_date=target)
        early = briefings.generate_now(
            self.svc, briefings.EVENING, target_date=target)
        now = dt.datetime.fromisoformat(f"{target}T21:30:00+08:00")
        result = briefings.run_due(self.svc, now=now, isolate=False)
        evening = next(row for row in result if row["kind"] == briefings.EVENING)
        actual = evening["run"]
        self.assertNotEqual(actual["job_id"], early["job_id"])
        self.assertTrue(actual["idempotency_key"].endswith("#v2"))

    def test_failure_is_recorded_and_not_masked_by_old_briefing(self):
        def boom(svc, *, date=""):
            raise RuntimeError("synthetic briefing failure")

        original = workflow_runner.WORKFLOWS["morning_review"]
        workflow_runner.WORKFLOWS["morning_review"] = boom
        try:
            now = dt.datetime.fromisoformat(f"{self.yesterday}T08:30:00+08:00")
            result = briefings.run_due(self.svc, now=now, isolate=False)
        finally:
            workflow_runner.WORKFLOWS["morning_review"] = original
        self.assertEqual(result[0]["run"]["status"], "failed")
        record = briefings.BriefingStore(self.dir).query(
            briefings.MORNING, self.yesterday)
        self.assertEqual(record["status"], briefings.FAILED)
        self.assertIn("synthetic briefing failure", record["summary"])


class TestObservationPhases(Base):
    def test_successful_run_has_source_phase_schedule_fields(self):
        target = self.dir / "note.md"
        target.write_text("v1", encoding="utf-8")
        self.svc.sources.register(
            "fs:briefing-test", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(target)], "debounce_seconds": 0})
        self.svc._workflow_context = {"trigger": "schedule"}
        self.svc._observation_next_run_at = f"{self.today}T08:45:00+08:00"
        try:
            result = observations.observe(self.svc)
        finally:
            del self.svc._workflow_context
            del self.svc._observation_next_run_at
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["trigger_type"], "schedule")
        self.assertEqual(result["next_run_at"], f"{self.today}T08:45:00+08:00")
        self.assertIn("OBSERVED", result["stages"])
        row = result["source_results"][0]
        for field in ("run_id", "source_id", "status", "items_seen",
                      "items_changed", "items_deduplicated",
                      "candidates_created", "last_success_at", "next_run_at"):
            self.assertIn(field, row)
        ledger = observations.ObservationRunStore(self.dir).tail(1)[0]
        self.assertEqual(ledger["status"], "SUCCESS")

    def test_source_failure_is_failed_not_no_change(self):
        target = self.dir / "broken.md"
        target.write_text("x", encoding="utf-8")
        self.svc.sources.register(
            "fs:broken", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(target)], "debounce_seconds": 0})

        class Broken(SourceAdapter):
            def discover(self):
                return {"available": True}

            def pull(self):
                raise TimeoutError("synthetic timeout")

            def normalize(self, raw):
                raise AssertionError("unreachable")

        original = adapter_mod.ADAPTERS["filesystem"]
        adapter_mod.ADAPTERS["filesystem"] = lambda src, context=None: Broken(
            src, context=context)
        try:
            result = observations.observe(self.svc)
        finally:
            adapter_mod.ADAPTERS["filesystem"] = original
        self.assertEqual(result["status"], "FAILED")
        self.assertFalse(result["ok"])
        self.assertIn("synthetic timeout", " ".join(result["errors"]))
        self.assertEqual(result["source_results"][0]["status"], "FAILED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
