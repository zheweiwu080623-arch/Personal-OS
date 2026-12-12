"""World ingestion, undated scheduling and bounded device/message observers."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes                                             # noqa: E402
from university_os import config, observations, scheduling, store    # noqa: E402
from university_os.device_adb import ADBStarNoteAdapter             # noqa: E402
from university_os.evidence.adapters.exported_messages import ExportedMessagesAdapter  # noqa: E402
from university_os.evidence.adapters.git import GitAdapter          # noqa: E402
from university_os.orchestrator import build_services              # noqa: E402
from university_os.protocol import tools                           # noqa: E402
from university_os.workflow_runner import WORKFLOWS                 # noqa: E402

NOW = dt.datetime(2026, 10, 20, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=8)))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-world-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)


class TestInference(Base):
    def test_deadline_and_assignment_create_candidates_only(self):
        text = "老师：作业延期到周五，请在 15:30 前提交"
        task = observations.infer_task(text)
        deadline = observations.infer_deadline(text, now=NOW)
        self.assertIsNotNone(task)
        self.assertEqual(task["authority"], observations.INFERRED)
        self.assertEqual(deadline["date"], "2026-10-23")
        self.assertEqual(deadline["time"], "15:30")
        self.assertEqual(deadline["authority"], observations.INFERRED)

    def test_ordinary_conversation_is_not_promoted_to_task(self):
        self.assertIsNone(observations.infer_task("今天中午吃什么？"))
        self.assertIsNone(observations.infer_task("请把那份文件发我"))
        self.assertIsNone(observations.infer_deadline("今晚吃什么？", now=NOW))
        self.assertIsNone(observations.infer_deadline("会议改到周五", now=NOW))

    def test_calendar_entry_is_schedule_not_deadline(self):
        store = observations.ObservationStore(self.dir)
        row = store.ingest_evidence({
            "id": "ev_cal", "dedup_key": "cal-1", "source": "cal:cairn",
            "source_type": "CALENDAR", "subject": "calendar:2026-10-21:MATH1860J 复习",
            "event": "calendar_event", "confidence": "HIGH",
            "timestamp": NOW.isoformat(), "created_at": NOW.isoformat(),
            "data": {"title": "MATH1860J 复习", "date": "2026-10-21"},
        }, relevance_context={"course_codes": ["MATH1860J"]})
        self.assertIsNone(row["possible_task"])
        self.assertIsNone(row["possible_deadline"])
        self.assertEqual(row["change_type"], "schedule_changed")

    def test_observation_lifecycle_is_queryable_and_bounded(self):
        store = observations.ObservationStore(self.dir)
        ev = {
            "id": "ev_1", "dedup_key": "one", "source": "message:test",
            "source_type": "EXTERNAL_API", "subject": "老师：作业周五前提交",
            "event": "message_received", "confidence": "MEDIUM",
            "timestamp": "2026-10-10T00:00:00+00:00",
            "created_at": "2026-10-10T00:00:00+00:00", "data": {},
        }
        row = store.ingest_evidence(ev, relevance_context={"course_codes": []})
        self.assertEqual(row["status"], observations.ACTIVE)
        self.assertEqual(row["possible_task"]["authority"], observations.INFERRED)
        expired = store.expire_stale(
            hours=24, now=(NOW + dt.timedelta(days=14)).astimezone(dt.timezone.utc))
        self.assertIn(row["id"], expired["expired"])
        self.assertEqual(store.get(row["id"])["status"], observations.EXPIRED)
        with self.assertRaises(PermissionError):
            store.transition(row["id"], observations.RESOLVED, by="agent")


class TestObservationPipeline(Base):
    def test_atomic_write_uses_bounded_retry_and_unique_temp_file(self):
        target = self.dir / "value.json"
        real_replace = store.os.replace
        calls = {"count": 0}

        def flaky_replace(src, dst):
            calls["count"] += 1
            if calls["count"] < 3:
                raise PermissionError("temporary lock")
            return real_replace(src, dst)

        with mock.patch("university_os.store.os.replace", side_effect=flaky_replace):
            store._write_json(target, {"ok": True})
        self.assertEqual(calls["count"], 3)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": True})
        self.assertEqual(list(self.dir.glob("value.json.*.tmp")), [])

    def test_registered_source_becomes_normalized_and_deduplicated(self):
        root = self.dir / "world"
        root.mkdir()
        (root / "notes.md").write_text("ordinary note", encoding="utf-8")
        self.svc.sources.register(
            "fs:world", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(root)], "include": ["*.md"], "emit_modified": True})
        first = observations.observe(self.svc)
        second = observations.observe(self.svc)
        self.assertTrue(first["observations_created"])
        self.assertEqual(second["observations_created"], [])
        self.assertEqual(second["new_count"], 0)
        self.assertIn("run_id", second)
        self.assertIn("source_results", second)
        self.assertEqual(observations.ObservationStore(self.dir).summary()["total"],
                         len(first["observations_created"]))
        for row in observations.ObservationStore(self.dir).all():
            self.assertTrue(row["content_ref"].startswith("evidence:"))
            self.assertTrue(row["evidence_refs"])

    def test_unregistered_source_is_not_read(self):
        out = observations.observe(self.svc, source_ids=["fs:not-registered"])
        self.assertEqual(out["observations_created"], [])
        self.assertTrue(out["unknowns"])
        row = out["sync"]["sources"][0]
        self.assertEqual(row["status"], "denied")

    def test_device_note_does_not_complete_task(self):
        task = self.svc.plan.add_task("写笔记")
        self.svc.sources.register(
            "device:test", source_type="DEVICE", adapter="device-inbox",
            scope={"devices": ["device:test"]})
        self.svc.sources.set_enabled("device:test", False)
        ev = {
            "id": "ev_note", "dedup_key": "note-1", "source": "device:test",
            "source_type": "DEVICE", "subject": "note:课堂笔记",
            "event": "document_modified", "confidence": "MEDIUM",
            "timestamp": NOW.isoformat(), "created_at": NOW.isoformat(),
            "data": {"path": "/notes/class.pdf"},
        }
        observations.ObservationStore(self.dir).ingest_evidence(ev)
        verdict = self.svc.evaluator.evaluate(task["id"])
        self.assertEqual(verdict["verdict"], "UNKNOWN")
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")


class TestScheduling(Base):
    def test_undated_task_gets_explicit_system_proposal(self):
        task = self.svc.plan.add_task("阅读论文", priority=1)
        out = scheduling.propose_undated(self.svc, now=NOW)
        self.assertEqual(len(out["created"]), 1)
        row = scheduling.ScheduleProposalStore(self.dir, now=NOW).get(out["created"][0])
        self.assertEqual(row["task_ref"], f"uos:task:{task['id']}")
        self.assertEqual(row["authority"], "SYSTEM_PROPOSED")
        self.assertTrue(row["approval_required"])
        self.assertEqual(task["due_at"], "")
        confirmed = scheduling.ScheduleProposalStore(self.dir, now=NOW).confirm(row["id"], by="user")
        self.assertEqual(confirmed["authority"], observations.USER_CONFIRMED)
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["due_at"], "",
                         "确认提议也不得写 Cairn 或任务截止日期")

    def test_dated_tasks_are_not_reproposed(self):
        self.svc.plan.add_task("已经排好", due_at="2026-10-22")
        out = scheduling.propose_undated(self.svc, now=NOW)
        self.assertEqual(out["created"], [])

    def test_notification_copies_are_not_treated_as_undated_tasks(self):
        self.assertFalse(scheduling.actionable_title(
            "10/19/26 Daily Digest for MATH 1860J on Piazza"))
        self.assertFalse(scheduling.actionable_title(
            "Submission Posted: Course Outcome Quiz 7 of 7"))
        self.assertFalse(scheduling.actionable_title(
            "报名成功：GC科学营 / Registration confirmed: GC科学营"))
        self.assertFalse(scheduling.actionable_title("关于无线网服务安全证书更新的通知"))
        self.assertFalse(scheduling.actionable_title(
            "Lab1 Document updated: Intro to Computers & Programming"))
        self.assertTrue(scheduling.actionable_title(
            "[科研] 确定技术栈 + 搭建最小 skeleton"))
        self.assertTrue(scheduling.actionable_title("阅读论文并整理笔记"))

    def test_proposal_ids_are_idempotent_for_the_same_task_window(self):
        self.svc.plan.add_task("整理资料", priority=1)
        one = scheduling.propose_undated(self.svc, now=NOW)
        two = scheduling.propose_undated(self.svc, now=NOW)
        self.assertEqual(one["created"], two["existing"])

    def test_rejected_proposal_is_not_recreated_automatically(self):
        task = self.svc.plan.add_task("阅读论文", priority=1)
        first = scheduling.propose_undated(self.svc, now=NOW)
        scheduling.ScheduleProposalStore(self.dir, now=NOW).reject(
            first["created"][0], by="user", reason="not now")
        second = scheduling.propose_undated(self.svc, now=NOW)
        self.assertEqual(second["created"], [])
        self.assertEqual(second["existing"], first["created"])
        self.assertEqual(scheduling.ScheduleProposalStore(self.dir, now=NOW).get(
            first["created"][0])["task_ref"], f"uos:task:{task['id']}")


class TestBoundedAdapters(Base):
    def test_git_worktree_marker_is_not_treated_as_a_revision(self):
        repo = self.dir / "repo"
        repo.mkdir()
        run = lambda *args: subprocess.run(list(args), check=True, capture_output=True)
        run("git", "init", "-q", str(repo))
        run("git", "-C", str(repo), "config", "user.email", "t@example.com")
        run("git", "-C", str(repo), "config", "user.name", "T")
        run("git", "-C", str(repo), "checkout", "-q", "-b", "main")
        (repo / "x.txt").write_text("x", encoding="utf-8")
        run("git", "-C", str(repo), "add", "-A")
        run("git", "-C", str(repo), "commit", "-q", "-m", "base")
        run("git", "-C", str(repo), "branch", "side")
        run("git", "-C", str(repo), "worktree", "add", "-q",
            str(self.dir / "side-wt"), "side")
        adapter = GitAdapter({"id": "git:x", "source_type": "GIT",
                              "scope": {"repo": str(repo), "commits": 2}})
        facts = adapter.pull()
        self.assertTrue(any(f.get("event") == "branch_merged" for f in facts))

    def test_adb_only_reads_explicit_paths_and_metadata(self):
        def runner(argv):
            joined = " ".join(argv)
            if "devices" in argv:
                return {"stdout": "List of devices attached\nSERIAL device product:test\n",
                        "stderr": "", "exit_code": 0}
            if "get-state" in argv:
                return {"stdout": "device\n", "stderr": "", "exit_code": 0}
            if "find " in joined:
                return {"stdout": "/sdcard/Documents/StarNote/a.pdf\n"
                                  "/sdcard/Documents/StarNote/ignore.png\n",
                        "stderr": "", "exit_code": 0}
            if "stat " in joined:
                return {"stdout": "1700000000|123|/sdcard/Documents/StarNote/a.pdf\n",
                        "stderr": "", "exit_code": 0}
            return {"stdout": "", "stderr": "unexpected", "exit_code": 1}

        adapter = ADBStarNoteAdapter({
            "id": "device:tablet:starnote", "source_type": "DEVICE",
            "scope": {"adb": "/fake/adb", "serial": "SERIAL",
                      "paths": ["/sdcard/Documents/StarNote"],
                      "extensions": [".pdf"], "max_files": 10},
        }, context={"adb_runner": runner})
        self.assertTrue(adapter.discover()["available"])
        evidence = adapter.emit_evidence()
        events = [e.event for e in evidence]
        self.assertIn("device_seen", events)
        self.assertEqual(sum(1 for e in evidence if e.event == "document_modified"), 1)
        for item in evidence:
            self.assertNotIn("body", item.data)
            self.assertNotIn("text", item.data)
            self.assertNotIn("content", item.data)

    def test_adb_refuses_root_or_whole_sdcard_scope(self):
        adapter = ADBStarNoteAdapter({
            "id": "device:x", "source_type": "DEVICE",
            "scope": {"adb": "/fake/adb", "serial": "SERIAL", "paths": ["/sdcard"]},
        })
        self.assertFalse(adapter.discover()["available"])

    def test_exported_message_path_is_authorized_and_minimal(self):
        export = self.dir / "feishu.jsonl"
        export.write_text(json.dumps({
            "id": "m1", "sender": "老师", "timestamp": NOW.isoformat(),
            "text": "作业延期到周五，请在 15:30 前提交" + ("x" * 1000),
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        adapter = ExportedMessagesAdapter({
            "id": "feishu:export", "source_type": "EXTERNAL_API",
            "scope": {"files": [str(export)], "app": "Feishu", "max_chars": 80},
        })
        evidence = adapter.emit_evidence()
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0].event, "message_received")
        self.assertLessEqual(len(evidence[0].data["text_excerpt"]), 80)
        self.assertFalse(evidence[0].provenance["raw_content_retained"])


class TestDailyWorkflowAndTools(Base):
    def test_daily_workflow_reports_real_state_and_preserves_authority(self):
        root = self.dir / "world"
        root.mkdir()
        (root / "notice.md").write_text("作业周五前提交", encoding="utf-8")
        self.svc.sources.register(
            "fs:world", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(root)], "include": ["*.md"]})
        task = self.svc.plan.add_task("无日期任务", priority=2)
        result = WORKFLOWS["world_observation_loop"](self.svc)
        self.assertIn("自主观察循环", result["markdown"])
        self.assertTrue(result["data"]["observation_run"]["observations_created"])
        self.assertTrue(result["data"]["schedule_proposals"]["created"])
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")

    def test_new_read_only_tools_are_exposed_in_protocol(self):
        self.assertIn("uos.observation.list", tools.HANDLERS)
        self.assertIn("uos.schedule.list", tools.HANDLERS)
        listed = tools.call(self.svc, "uos.observation.summary", {})
        self.assertTrue(listed["ok"])
        proposed = tools.call(self.svc, "uos.schedule.list", {})
        self.assertTrue(proposed["ok"])


class TestDeviceTrigger(Base):
    def test_no_configured_device_is_blocked_not_faked(self):
        out = observations.observe_device_triggers(self.svc)
        self.assertTrue(out["blocked"])
        self.assertIn("没有注册", out["reason"])


if __name__ == "__main__":
    unittest.main()
