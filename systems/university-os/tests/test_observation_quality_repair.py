"""Regression suite for the 2026-11-01 observation quality audit."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes
from university_os import (
    briefings,
    config,
    observation_daemon,
    observations,
    source_cadence,
    workflow_runner,
)
from university_os.adapters.agent import manifest
from university_os.evidence import adapters as adapter_mod
from university_os.evidence.adapters.base import SourceAdapter
from university_os.evidence.model import Evidence
from university_os.orchestrator import build_services
from university_os.protocol import freshness
from university_os.protocol import tools

TZ = dt.timezone(dt.timedelta(hours=8))


class FakeCanvas:
    def __init__(self):
        self.submit_state = "unsubmitted"
        self.due_at = "2026-12-01T20:00:00+08:00"
        self.title = "MATH1860J Assignment 2"

    def health(self):
        return {"ok": True}

    def connector_data(self, connector_id):
        return {
            "ok": True,
            "data": [{
                "id": "canvas-row-1",
                "kind": "task",
                "external_id": "97780-2201",
                "title": self.title,
                "due_at": self.due_at,
                "url": "https://canvas.example/assignments/2201",
                "payload": json.dumps({
                    "course": "MATH1860J",
                    "submit_state": self.submit_state,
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
            prefix="uos-quality-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)

    def synthetic(self, source_id: str, source_type: str, facts: list[dict]) -> dict:
        fixture = fakes.write_fixture(self.dir / f"{source_id.replace(':', '-')}.json", facts)
        return fakes.register_synthetic(self.svc, source_id, source_type, fixture)


class TestAuditCases(Base):
    def test_01_aggregation_invariant_reconciles_pulled_items(self):
        self.synthetic("git:one", "GIT", [fakes.fake_git("a1", "one", at="2026-10-30T00:00:00+00:00")])
        observations.observe(self.svc, source_ids=["git:one"])
        fixture = pathlib.Path(self.svc.sources.get("git:one")["scope"]["fixture"])
        fakes.write_fixture(fixture, [
            fakes.fake_git("a1", "one", at="2026-10-30T00:00:00+00:00"),
            fakes.fake_git("a2", "two", at="2026-10-31T00:00:00+00:00"),
        ])
        summary = self.svc.sync.sync(["git:one"])
        totals = summary["totals"]
        self.assertEqual(totals["classified"], totals["pulled"])
        self.assertEqual(
            totals["new_unique"] + totals["duplicates"]
            + totals["superseded"] + totals["conflicted"],
            totals["pulled"],
        )

    def test_01b_duplicate_attribution_records_global_evidence_id_replay(self):
        class SharedAdapter(SourceAdapter):
            def discover(self):
                return {"available": True}

            def pull(self):
                return [{"id": "ev_shared", "timestamp": "2026-10-30T00:00:00+00:00"}]

            def normalize(self, raw):
                return Evidence(
                    id=raw["id"], source="shared:test", source_type="EXTERNAL_API",
                    subject="shared fact", event="message_received", confidence="MEDIUM",
                    timestamp=raw["timestamp"], provenance={"token": "shared-token"},
                )

        original = adapter_mod.ADAPTERS.get("shared-test")
        adapter_mod.ADAPTERS["shared-test"] = lambda source, context=None: SharedAdapter(
            source, context=context)
        try:
            for sid in ("shared:one", "shared:two"):
                self.svc.sources.register(
                    sid, source_type="EXTERNAL_API", adapter="shared-test",
                    scope={"source": sid})
            result = observations.observe(
                self.svc, source_ids=["shared:one", "shared:two"])
        finally:
            if original is None:
                adapter_mod.ADAPTERS.pop("shared-test", None)
            else:
                adapter_mod.ADAPTERS["shared-test"] = original
        attribution = result["duplicate_attribution"]
        self.assertEqual(attribution["global_evidence_id_replays"], 1)
        self.assertEqual(attribution["global_replay_by_source"], {"shared:two": 1})
        self.assertEqual(result["sync"]["totals"]["duplicates"], 1)
        self.assertTrue(attribution["fully_attributed"])

    def test_02_isolated_workflow_transport_preserves_actions_proposed(self):
        self.svc.plan.add_task("undated action transport probe")
        rec = workflow_runner.run(
            self.svc, "world_observation_loop",
            scheduled_at="2026-11-02T09:15:00+08:00",
            isolate=True, timeout_sec=60,
        )
        self.assertEqual(rec["status"], "done")
        self.assertTrue(rec["actions_proposed"])
        self.assertEqual(rec["actions_proposed"][0]["kind"], "confirm_schedule_proposals")

    def test_03_briefing_window_uses_day_start_not_latest_observation_run(self):
        day = dt.datetime.now(TZ).date().isoformat()
        self.svc.evidence.add(Evidence(
            source="fs:anchor", source_type="FILESYSTEM",
            subject="MATH1860J assignment",
            event="file_exists",
            data={"path": str(self.dir / "assignment.md"), "due_at": f"{day}T23:00:00+08:00"},
            timestamp=f"{day}T08:00:00+08:00",
            created_at=f"{day}T08:00:00+08:00",
            confidence="HIGH",
        ))
        ev = self.svc.evidence.all()[0]
        observations.ObservationStore(self.dir).ingest_evidence(ev)
        observations.ObservationRunStore(self.dir).append({
            "kind": "finish", "run_id": "later-run", "status": "SUCCESS",
            "started_at": f"{day}T18:45:00+08:00",
            "finished_at": f"{day}T18:46:00+08:00",
            "source_results": [],
        })
        changes, _, meta, _ = briefings._observation_context(
            self.svc, day, briefings.EVENING)
        self.assertTrue(changes)
        self.assertEqual(meta["window_source"], "local_day_start")
        self.assertLess(meta["window_start"], f"{day}T18:45:00+08:00")

    def test_04_canvas_due_at_becomes_possible_deadline(self):
        self.svc.cairn = FakeCanvas()
        self.svc.sync.cairn = self.svc.cairn
        self.svc.sources.register(
            "cairn:canvas", source_type="EXTERNAL_API", adapter="cairn-canvas",
            scope={"connectors": ["canvas"], "max_assignments": 20})
        observations.observe(self.svc)
        row = next(item for item in observations.ObservationStore(self.dir).all()
                   if item.get("canonical_item_id") == "canvas:97780-2201")
        self.assertEqual(row["possible_deadline"]["date"], "2026-12-01")
        self.assertEqual(row["possible_deadline"]["time"], "20:00")
        self.assertEqual(row["possible_deadline"]["authority"], observations.SOURCE_DERIVED)

    def test_05_canvas_changes_update_the_same_canonical_observation(self):
        canvas = FakeCanvas()
        self.svc.cairn = canvas
        self.svc.sync.cairn = canvas
        self.svc.sources.register(
            "cairn:canvas", source_type="EXTERNAL_API", adapter="cairn-canvas",
            scope={"connectors": ["canvas"], "max_assignments": 20})
        observations.observe(self.svc)
        first = next(item for item in observations.ObservationStore(self.dir).all()
                     if item.get("canonical_item_id") == "canvas:97780-2201")
        canvas.submit_state = "submitted"
        canvas.due_at = "2026-12-03T20:00:00+08:00"
        updated_run = observations.observe(self.svc)
        second = next(item for item in observations.ObservationStore(self.dir).all()
                      if item.get("canonical_item_id") == "canvas:97780-2201")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["status"], observations.RESOLVED)
        self.assertEqual(second["possible_deadline"]["date"], "2026-12-03")
        self.assertGreaterEqual(len(second["evidence_refs"]), 2)
        self.assertIn(second["id"], updated_run["observations_updated"])
        self.assertGreaterEqual(updated_run["items_changed"], 1)
        self.assertGreaterEqual(updated_run["candidates_created"], 1)

    def test_06_calendar_fields_are_preserved_and_past_events_expire(self):
        store = observations.ObservationStore(self.dir)
        snapshot = store.ingest_evidence({
            "id": "ev_day", "source": "cal:cairn", "source_type": "CALENDAR",
            "subject": "calendar:2026-10-12", "event": "calendar_event",
            "confidence": "HIGH", "timestamp": "2026-10-12T01:00:00+00:00",
            "created_at": "2026-10-12T01:00:00+00:00",
            "data": {"date": "2026-10-12", "kind": "day_snapshot",
                     "events_total": 0, "events_registered": 0},
        })
        self.assertEqual(snapshot["status"], observations.ARCHIVED)
        self.assertEqual(snapshot["events_total"], 0)
        event = store.ingest_evidence({
            "id": "ev_exam", "source": "cal:cairn", "source_type": "CALENDAR",
            "subject": "calendar:2026-10-29:MATH1860J exam",
            "event": "calendar_event", "confidence": "HIGH",
            "timestamp": "2026-10-29T01:00:00+00:00",
            "created_at": "2026-10-29T01:00:00+00:00",
            "data": {"date": "2026-10-29", "kind": "event",
                     "title": "MATH1860J exam",
                     "start": "2026-10-29T10:00:00+08:00"},
        }, relevance_context={"course_codes": ["MATH1860J"]})
        self.assertEqual(event["title"], "MATH1860J exam")
        self.assertEqual(event["start"], "2026-10-29T10:00:00+08:00")
        store.transition(event["id"], observations.ACTIVE, by="user",
                         reason="test keeps the calendar event open for expiry")
        expired = store.expire_stale(
            hours=168, now=dt.datetime(2026, 11, 2, 12, 0, tzinfo=TZ))
        self.assertIn(event["id"], expired["expired"])
        self.assertEqual(store.get(event["id"])["status"], observations.EXPIRED)

    def test_05b_canvas_due_date_removal_clears_the_candidate(self):
        canvas = FakeCanvas()
        self.svc.cairn = canvas
        self.svc.sync.cairn = canvas
        self.svc.sources.register(
            "cairn:canvas", source_type="EXTERNAL_API", adapter="cairn-canvas",
            scope={"connectors": ["canvas"], "max_assignments": 20})
        observations.observe(self.svc)
        canvas.due_at = ""
        observations.observe(self.svc)
        row = next(item for item in observations.ObservationStore(self.dir).all()
                   if item.get("canonical_item_id") == "canvas:97780-2201")
        self.assertEqual(row["due_at"], "")
        self.assertIsNone(row["possible_deadline"])

    def test_06b_future_calendar_event_is_not_expired_by_age(self):
        store = observations.ObservationStore(self.dir)
        event = store.ingest_evidence({
            "id": "ev_future", "source": "cal:cairn", "source_type": "CALENDAR",
            "subject": "calendar:2026-11-20:MATH1860J seminar",
            "event": "calendar_event", "confidence": "HIGH",
            "timestamp": "2026-10-01T01:00:00+00:00",
            "created_at": "2026-10-01T01:00:00+00:00",
            "data": {"date": "2026-11-20", "kind": "event",
                     "title": "MATH1860J seminar",
                     "start": "2026-11-20T10:00:00+08:00"},
        }, relevance_context={"course_codes": ["MATH1860J"]})
        store.transition(event["id"], observations.ACTIVE, by="user",
                         reason="keep the future event open")
        expired = store.expire_stale(
            hours=168, now=dt.datetime(2026, 11, 2, 12, 0, tzinfo=TZ))
        self.assertNotIn(event["id"], expired["expired"])
        self.assertEqual(store.get(event["id"])["status"], observations.ACTIVE)

    def test_07_disabled_source_is_unavailable_without_attempt_spam(self):
        self.synthetic("email:disabled", "EMAIL", [
            fakes.fake_email("m1", "disabled source")
        ])
        self.svc.sources.set_enabled("email:disabled", False)
        before = self.svc.sources.get("email:disabled")
        denial_types = {"source_denied", "source_unavailable", "permission_denied"}
        event_count = sum(1 for event in self.svc.events.all()
                          if event.get("event_type") in denial_types)
        result = observations.observe(self.svc, source_ids=["email:disabled"])
        after = self.svc.sources.get("email:disabled")
        row = result["source_results"][0]
        self.assertEqual(row["status"], "BLOCKED")
        self.assertFalse(row["ok"])
        self.assertFalse(row["attempted"])
        self.assertEqual(after["last_attempt_at"], before["last_attempt_at"])
        self.assertEqual(sum(1 for event in self.svc.events.all()
                             if event.get("event_type") in denial_types), event_count)

    def test_08_offline_device_queue_is_offline_unknown_not_empty(self):
        self.svc.sources.register(
            "device-inbox:device:phone", source_type="DEVICE",
            adapter="device-inbox", scope={"devices": ["device:phone"]})
        before = self.svc.sources.get("device-inbox:device:phone")
        result = observations.observe(
            self.svc, source_ids=["device-inbox:device:phone"])
        row = result["source_results"][0]
        after = self.svc.sources.get("device-inbox:device:phone")
        fresh = freshness.source_freshness(
            self.svc, source_ids=["device-inbox:device:phone"])["sources"][0]
        self.assertEqual(row["status"], "BLOCKED")
        self.assertEqual(after["last_status"], "offline")
        self.assertEqual(after["last_attempt_at"], before["last_attempt_at"])
        self.assertEqual(fresh["freshness"], "offline")
        self.assertEqual(fresh["content_freshness"], "UNKNOWN")
        self.assertNotEqual(fresh["last_result"], "这个来源现在没有新事实")

    def test_09_duplicate_only_sync_does_not_rewrite_evidence_or_observation_json(self):
        target = self.dir / "stable.md"
        target.write_text("same content", encoding="utf-8")
        self.svc.sources.register(
            "fs:stable", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(target)], "debounce_seconds": 0})
        observations.observe(self.svc)
        writes = []
        original = __import__("university_os.store", fromlist=["_write_json"])._write_json

        def spy(path, data):
            writes.append(pathlib.Path(path).name)
            return original(path, data)

        with mock.patch("university_os.store._write_json", side_effect=spy):
            result = observations.observe(self.svc)
        self.assertEqual(result["new_count"], 0)
        self.assertNotIn("evidence.json", writes)
        self.assertNotIn("observations.json", writes)

    def test_09b_tokenless_identical_replay_does_not_rewrite_evidence(self):
        first = Evidence(
            source="external:test", source_type="EXTERNAL_API",
            subject="same tokenless fact", event="message_received",
            data={"message_id": "same"},
        )
        second = Evidence(
            source="external:test", source_type="EXTERNAL_API",
            subject="same tokenless fact", event="message_received",
            data={"message_id": "same"},
        )
        self.svc.evidence.add(first)
        writes = []
        original = __import__("university_os.store", fromlist=["_write_json"])._write_json

        def spy(path, data):
            writes.append(pathlib.Path(path).name)
            return original(path, data)

        with mock.patch("university_os.store._write_json", side_effect=spy):
            duplicate = self.svc.evidence.add(second)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(self.svc.evidence.all()[0]["seen_count"], 1)
        self.assertNotIn("evidence.json", writes)

    def test_10_source_specific_cadence_is_isolated_per_source(self):
        for sid, stype in (
            ("cairn:canvas", "EXTERNAL_API"),
            ("git:cairn", "GIT"),
            ("cal:cairn", "CALENDAR"),
        ):
            self.svc.sources.register(
                sid, source_type=stype, adapter="synthetic",
                scope={"fixture": str(self.dir / "empty.json")})
            rec = self.svc.sources.get(sid)
            rec["last_attempt_at"] = "2026-11-02T10:00:00+08:00"
            self.svc.sources.col.put(rec)
        due = source_cadence.due_sources(
            self.svc,
            now=dt.datetime(2026, 11, 2, 10, 45, tzinfo=TZ),
            overrides={"canvas": 30, "git": 60, "calendar": 120})
        self.assertEqual(due["due_source_ids"], ["cairn:canvas"])

    def test_11_freshness_separates_transport_content_and_completeness(self):
        target = self.dir / "fresh.md"
        target.write_text("metadata", encoding="utf-8")
        self.svc.sources.register(
            "fs:fresh", source_type="FILESYSTEM", adapter="filesystem",
            scope={"paths": [str(target)], "debounce_seconds": 0})
        observations.observe(self.svc)
        row = freshness.source_freshness(
            self.svc, source_ids=["fs:fresh"])["sources"][0]
        for key in ("last_successful_pull", "last_new_content", "last_attempt_at",
                    "transport_status", "content_freshness", "completeness"):
            self.assertIn(key, row)
        self.assertEqual(row["completeness"], "BOUNDED_TO_REGISTERED_SCOPE")
        coverage = freshness.source_coverage(self.svc)
        by_category = {row["category"]: row for row in coverage["categories"]}
        self.assertEqual(set(by_category), {
            "canvas", "email", "calendar", "feishu", "devices", "local_files",
        })
        self.assertFalse(by_category["email"]["registered"])
        self.assertEqual(by_category["email"]["coverage"], "UNREGISTERED")
        self.assertTrue(by_category["local_files"]["registered"])
        api = tools.call(self.svc, "uos.sources.coverage", {})
        self.assertTrue(api["ok"])
        self.assertTrue(manifest.read_only_allowed("uos.sources.coverage"))
        self.svc.sources.register(
            "email:never", source_type="EMAIL", adapter="synthetic",
            scope={"fixture": str(self.dir / "never.json")})
        never = next(item for item in freshness.source_freshness(self.svc)["sources"]
                     if item["source"] == "email:never")
        self.assertEqual(never["freshness"], "never")
        self.assertEqual(never["content_freshness"], "UNKNOWN")

    def test_12_scheduler_uses_aligned_boundaries_without_drift(self):
        first = observation_daemon._next_boundary(
            dt.datetime(2026, 11, 2, 10, 16, 5, tzinfo=TZ), 900)
        after_long_run = observation_daemon._next_boundary(
            dt.datetime(2026, 11, 2, 10, 31, 30, tzinfo=TZ), 900)
        self.assertEqual(first.isoformat(), "2026-11-02T10:30:00+08:00")
        self.assertEqual(after_long_run.isoformat(), "2026-11-02T10:45:00+08:00")
        self.assertEqual(
            observation_daemon._floor_boundary(
                dt.datetime(2026, 11, 2, 10, 16, 5, tzinfo=TZ), 900
            ).isoformat(),
            "2026-11-02T10:15:00+08:00",
        )

    def test_12b_tick_observes_before_generating_briefing(self):
        order = []

        def observe_first(*args, **kwargs):
            order.append("observe")
            return {"status": "done", "job_id": "obs", "report_path": ""}

        def briefing_second(*args, **kwargs):
            order.append("briefing")
            return []

        cadence = {"due_source_ids": ["cairn:canvas"], "due": [], "skipped": []}
        with mock.patch("university_os.observation_daemon.run_once",
                        side_effect=observe_first), \
                mock.patch("university_os.briefings.run_due",
                           side_effect=briefing_second), \
                mock.patch("university_os.source_cadence.due_sources",
                           return_value=cadence):
            tick = observation_daemon._execute_tick(
                self.svc, attempt=dt.datetime(2026, 11, 2, 10, 30, tzinfo=TZ),
                interval_sec=900, timeout_sec=60)
        self.assertEqual(order, ["observe", "briefing"])
        self.assertEqual(tick["due_source_ids"], ["cairn:canvas"])
        self.assertFalse(hasattr(self.svc, "_observation_next_run_at"))

    def test_13_briefing_merges_canvas_task_copy_and_keeps_deadline(self):
        day = dt.datetime.now(TZ).date().isoformat()
        title = "MATH1860J Assignment 2"
        self.svc.evidence.add(Evidence(
            source="cairn:canvas", source_type="EXTERNAL_API",
            subject="canvas:canvas:97780-2201",
            event="canvas_assignment_seen", confidence="MEDIUM",
            data={"canonical_item_id": "canvas:97780-2201",
                  "title": title, "due_at": f"{day}T23:00:00+08:00",
                  "submit_state": "unsubmitted"},
            related_task="ext:cairn:task:1",
            timestamp=f"{day}T08:00:00+08:00",
            created_at=f"{day}T08:00:00+08:00",
        ))
        observations.ObservationStore(self.dir).ingest_evidence(
            self.svc.evidence.all()[0],
            relevance_context={"course_codes": ["MATH1860J"]},
        )
        record = briefings.build_evening_record(
            self.svc,
            target_date=day,
            base={"data": {}},
            brief={"actions_proposed": []},
            completion_review={"ok": True, "data": {"yesterday": {
                "missed": [{"title": "Cairn-side label with different formatting", "ref": "1",
                            "due": day, "evidence": []}],
                "completed": [], "unknowns": [],
            }}},
            report_path="",
            generation_run_id="job-brief",
        )
        self.assertEqual(len([item for item in record["top_items"]
                              if item["title"] == title]), 1)
        self.assertEqual(len(record["top_items"]), 1)
        merged = next(item for item in record["top_items"] if item["title"] == title)
        self.assertEqual(merged["possible_deadline"]["date"], day)
        state = next(item for item in record["completion_states"]
                     if item["task_ref"] == "1")
        self.assertEqual(state["state"], "IN_PROGRESS")
        self.assertNotEqual(
            briefings._task_ref_key("uos:task:1"),
            briefings._task_ref_key("ext:cairn:task:1"),
        )

    def test_14_completion_interface_is_read_only_and_missing_is_unknown(self):
        task = self.svc.plan.add_task("completion interface probe")
        unknown = tools.call(self.svc, "uos.task.completion", {"task_id": task["id"]})
        self.assertTrue(unknown["ok"])
        self.assertEqual(unknown["data"]["status"], "UNKNOWN")
        self.assertEqual(unknown["data"]["evidence_refs"], [])
        self.assertEqual(unknown["data"]["proposed_transition"]["applied"], False)
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")


class TestCompletionContract(Base):
    def test_done_requires_evidence_and_exposes_freshness(self):
        task = self.svc.plan.add_task("prove completion")
        self.svc.sources.register(
            "user-input", source_type="USER", adapter="user-input",
            scope={"inbox_file": str(self.dir / "user-inbox.jsonl")})
        self.svc.criteria.set(task["id"], [{
            "kind": "user_confirmation",
            "description": "user confirmed",
        }])
        self.svc.evidence.add(Evidence(
            source="user-input", source_type="USER", subject="task",
            event="user_confirmed_done", related_task=task["id"],
            timestamp="2026-11-02T09:00:00+08:00",
            created_at="2026-11-02T09:00:00+08:00",
        ))
        out = tools.call(self.svc, "uos.task.completion", {"task_id": task["id"]})
        self.assertTrue(out["ok"])
        result = out["data"]
        self.assertEqual(result["status"], "DONE")
        self.assertTrue(result["evidence_refs"])
        self.assertIn("source_freshness", result)
        self.assertIn("uncertainty", result)
        self.assertIn("transition_history", result)
        self.assertEqual(result["completion_authority"], "evidence+criteria")
        self.assertTrue(manifest.read_only_allowed("uos.task.completion"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
