"""Backend slice: filesystem reconciliation + Canvas reuse + run ledger."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, integration, observation_daemon, observations  # noqa: E402
from university_os.evidence import adapters as adapter_mod  # noqa: E402
from university_os.evidence.adapters.base import SourceAdapter  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402


class FakeCanvasCairn:
    def __init__(self):
        self.state = "unsubmitted"
        self.title = "MATH1860J · Assignment 2"

    def health(self):
        return {"ok": True}

    def connector_data(self, connector_id):
        return {
            "ok": True,
            "source": connector_id,
            "data": [{
                "id": "canvas-row-1",
                "kind": "task",
                "external_id": "97780-2201",
                "title": self.title,
                "due_at": "2026-10-24T20:00:00+08:00",
                "url": "https://canvas.example/assignments/2201",
                "payload": json.dumps({
                    "course": "MATH1860J",
                    "submit_state": self.state,
                }),
                "is_deleted": 0,
            }],
        }

    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"tasks": [{
            "id": "cairn-task-1",
            "title": self.title,
            "source": "connector:canvas",
        }]}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-obs-backend-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)


class TestBoundedFilesystemReconciliation(Base):
    def test_created_modified_moved_deleted_are_explicit_and_do_not_complete(self):
        root = self.dir / "project"
        root.mkdir()
        task = self.svc.plan.add_task("完成课程报告")
        old = root / "draft.md"
        old.write_text("v1", encoding="utf-8")
        self.svc.criteria.set(task["id"], [{
            "kind": "file_exists", "params": {"path__endswith": "draft.md"},
        }])
        self.svc.sources.register(
            "fs:project", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(root)], "include": ["*.md"], "debounce_seconds": 0,
                   "tasks": {str(old): task["id"]}},
        )
        first = observations.observe(self.svc)
        self.assertTrue(first["observations_created"])
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")

        time.sleep(0.02)
        old.write_text("v2 changed", encoding="utf-8")
        observations.observe(self.svc)
        self.assertIn("file_modified",
                      {row["event"] for row in self.svc.evidence.all()})

        moved = root / "final.md"
        os.replace(old, moved)
        observations.observe(self.svc)
        moved_event = next(row for row in self.svc.evidence.all()
                           if row["event"] == "file_moved")
        self.assertEqual(moved_event["data"]["from_path"], str(old))
        self.assertEqual(moved_event["data"]["path"], str(moved))

        moved.unlink()
        observations.observe(self.svc)
        deleted = next(row for row in self.svc.evidence.all()
                       if row["event"] == "file_missing"
                       and str(row["data"].get("path")) == str(moved))
        self.assertEqual(deleted["data"]["change_kind"], "deleted")
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")

    def test_watcher_and_poller_share_a_canonical_file_item(self):
        root = self.dir / "shared"
        root.mkdir()
        target = root / "note.md"
        target.write_text("same fact", encoding="utf-8")
        for source_id in ("fs:watcher", "fs:poller"):
            self.svc.sources.register(
                source_id, source_type="FILESYSTEM", adapter="filesystem",
                scope={"paths": [str(target)], "debounce_seconds": 0},
            )
        result = observations.observe(self.svc)
        self.assertEqual(result["new_count"], 1)
        self.assertEqual(result["dedup_count"], 1)
        rows = observations.ObservationStore(self.dir).all()
        self.assertEqual(sum(1 for row in rows
                             if row["canonical_item_id"] == f"filesystem:{str(target).lower()}"), 1)

    def test_temp_and_editor_files_never_become_observations(self):
        root = self.dir / "clean"
        root.mkdir()
        (root / "kept.md").write_text("ok", encoding="utf-8")
        for name in ("x.tmp", "x.swp", "~x.md", ".#x.md"):
            (root / name).write_text("noise", encoding="utf-8")
        self.svc.sources.register(
            "fs:clean", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(root)], "include": ["*"], "debounce_seconds": 0},
        )
        observations.observe(self.svc)
        subjects = " ".join(row["subject"] for row in self.svc.evidence.all())
        self.assertIn("kept.md", subjects)
        for name in ("x.tmp", "x.swp", "~x.md", ".#x.md"):
            self.assertNotIn(name, subjects)

    def test_failed_source_keeps_previous_cursor(self):
        target = self.dir / "cursor.txt"
        target.write_text("v1", encoding="utf-8")
        self.svc.sources.register(
            "fs:cursor", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(target)], "debounce_seconds": 0},
        )
        observations.observe(self.svc)
        before = self.svc.sources.get("fs:cursor")
        self.assertTrue(before["last_pull"])

        class Broken(SourceAdapter):
            def discover(self):
                return {"available": True}

            def pull(self):
                raise TimeoutError("simulated timeout")

            def normalize(self, raw):
                raise AssertionError("unreachable")

        original = adapter_mod.ADAPTERS["filesystem"]
        adapter_mod.ADAPTERS["filesystem"] = lambda src, context=None: Broken(
            src, context=context)
        try:
            result = observations.observe(self.svc, source_ids=["fs:cursor"])
        finally:
            adapter_mod.ADAPTERS["filesystem"] = original
        after = self.svc.sources.get("fs:cursor")
        self.assertEqual(after["last_pull"], before["last_pull"])
        self.assertEqual(after["last_status"], "error")
        self.assertTrue(result["errors"])
        self.assertTrue(result["source_results"][0]["cursor"])


class TestCanvasAndEndToEndSlice(Base):
    def test_canvas_state_updates_one_observation_and_never_completes_task(self):
        root = self.dir / "course"
        root.mkdir()
        report = root / "report.md"
        report.write_text("# progress", encoding="utf-8")
        local_task = self.svc.plan.add_task("完成 MATH1860J 作业")
        cairn = FakeCanvasCairn()
        self.svc.sync.cairn = cairn
        self.svc.sources.register(
            "cairn:canvas", source_type="EXTERNAL_API", adapter="cairn-canvas",
            scope={"connectors": ["canvas"], "max_assignments": 20},
        )
        self.svc.sources.register(
            "fs:course", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(report)], "debounce_seconds": 0,
                   "tasks": {str(report): local_task["id"]}},
        )

        first = observations.observe(self.svc)
        self.assertTrue(first["run_id"])
        self.assertEqual(first["new_count"], 2)
        canvas_row = next(row for row in observations.ObservationStore(self.dir).all()
                          if row.get("canonical_item_id") == "canvas:97780-2201")
        canvas_id = canvas_row["id"]
        self.assertEqual(canvas_row["status"], observations.ACTIONABLE)
        self.assertEqual(canvas_row["related_task_ref"], "ext:cairn:task:cairn-task-1")
        file_row = next(row for row in observations.ObservationStore(self.dir).all()
                        if str(row.get("canonical_item_id") or "").startswith("filesystem:"))
        self.assertEqual(file_row["possible_task"]["authority"], observations.MAPPED)

        cairn.state = "submitted"
        time.sleep(0.02)
        report.write_text("# submitted, still may need review", encoding="utf-8")
        second = observations.observe(self.svc)
        canvas_after = observations.ObservationStore(self.dir).get(canvas_id)
        self.assertEqual(canvas_after["status"], observations.RESOLVED)
        self.assertGreaterEqual(len(canvas_after["evidence_refs"]), 2)
        self.assertEqual(self.svc.plan.col("tasks").get(local_task["id"])["status"], "open")

        third = observations.observe(self.svc)
        self.assertEqual(third["new_count"], 0)
        self.assertEqual(observations.ObservationStore(self.dir).get(canvas_id)["id"], canvas_id)

        feed = integration.build(self.svc, "attention_inputs", limit=50)
        self.assertEqual(feed["schema"], "uos.integration.attention_inputs.v1")
        canonical = [row for row in feed["data"]["items"]
                     if row["canonical_item_id"] == "canvas:97780-2201"]
        self.assertEqual(len(canonical), 1)
        self.assertEqual(canonical[0]["evidence_refs"], canvas_after["evidence_refs"][:8])

    def test_observation_run_ledger_has_stable_required_fields(self):
        result = observations.observe(self.svc)
        ledger = observations.ObservationRunStore(self.dir).tail(1)
        self.assertEqual(len(ledger), 1)
        for key in ("run_id", "started_at", "finished_at", "source_results",
                    "new_count", "dedup_count", "candidate_count",
                    "archived_count", "errors"):
            self.assertIn(key, ledger[0])
        self.assertEqual(ledger[0]["run_id"], result["run_id"])


class TestObservationDaemon(Base):
    def test_current_process_is_recognized_on_windows(self):
        self.assertTrue(observation_daemon._pid_alive(os.getpid()))
        self.assertFalse(observation_daemon._pid_alive(2_147_483_647))

    def test_start_is_single_instance_and_stop_releases_pid(self):
        first = observation_daemon.start(
            data_dir=self.dir, interval_sec=60, timeout_sec=60)
        try:
            self.assertTrue(first.get("started"), first)
            second = observation_daemon.start(
                data_dir=self.dir, interval_sec=60, timeout_sec=60)
            self.assertFalse(second.get("started"))
            self.assertIn("已在运行", second.get("error") or "")
            self.assertTrue(observation_daemon.status(self.dir)["running"])
        finally:
            stopped = observation_daemon.stop(data_dir=self.dir, wait_sec=20)
        self.assertTrue(stopped.get("stopped"), stopped)
        self.assertFalse(observation_daemon.status(self.dir)["running"])
        log = observation_daemon.tail_log(self.dir, lines=20)
        self.assertNotIn("token=", log.lower())
        self.assertNotIn("password=", log.lower())

    def test_ensure_reuses_the_running_daemon(self):
        first = observation_daemon.ensure(
            data_dir=self.dir, interval_sec=60, timeout_sec=60)
        try:
            self.assertTrue(first.get("ensured"), first)
            second = observation_daemon.ensure(
                data_dir=self.dir, interval_sec=60, timeout_sec=60)
            self.assertTrue(second.get("already_running"), second)
            self.assertEqual(first.get("pid"), second.get("pid"))
        finally:
            observation_daemon.stop(data_dir=self.dir, wait_sec=20)

    def test_quarter_hour_slots_are_not_collapsed_to_the_hour(self):
        from university_os import workflow_runner

        workflow_runner.WORKFLOWS["_obs_slot_probe"] = lambda svc, date="": {
            "report_path": "", "markdown": "", "data": {"date": date},
            "actions_proposed": [],
        }
        try:
            first = workflow_runner.run(
                self.svc, "_obs_slot_probe",
                scheduled_at="2026-10-24T10:15:00+08:00", slot_minute=15,
            )
            second = workflow_runner.run(
                self.svc, "_obs_slot_probe",
                scheduled_at="2026-10-24T10:45:00+08:00", slot_minute=45,
            )
        finally:
            workflow_runner.WORKFLOWS.pop("_obs_slot_probe", None)
        self.assertNotEqual(first["job_id"], second["job_id"])
        self.assertNotEqual(first["idempotency_key"], second["idempotency_key"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
