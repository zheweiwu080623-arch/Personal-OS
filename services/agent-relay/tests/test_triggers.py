import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from itertools import count
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod

from schedule_agents.envelope import TaskEnvelope
from schedule_agents.handlers import TaskDispatcher, TaskHandlerRegistry
from schedule_agents.handlers.schedule import ScheduleTaskHandler
from schedule_agents.providers import ProviderRouter
from schedule_agents.triggers import (
    TriggerStateStore,
    due_patrol_window,
    interval_due,
    state_path,
    tick,
    trigger_enabled,
)
from schedule_agents.workflow import ScheduleLoopWorkflow


NOW = "2026-12-15T08:05:00+08:00"


def make_store(root):
    counter = count()
    return store_mod.ScheduleLoopStore(
        Path(root) / "ledger",
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
        now=lambda: "2026-12-15T00:05:00+00:00",
    )


def add_task(store, task_id, *, deadline=None, status="Pending", title="task"):
    store.create_task(
        {
            "task_id": task_id,
            "title": title,
            "source_ref": {"source_id": "test"},
            "deadline": deadline,
            "estimated_minutes": 45,
            "priority": "MEDIUM",
            "execution_status": status,
        }
    )


class TriggerGateTests(unittest.TestCase):
    def test_trigger_gate_defaults_and_canvas_bridge_auto(self):
        config = {
            "triggers": {
                "enabled": True,
                "event": {
                    "canvas_ddl": None,
                    "research_topic_created": False,
                    "literature_imported": False,
                    "learning_canvas_change": False,
                    "learning_material_changed": False,
                },
                "schedule": {"schedule_patrol": {"enabled": False}},
            }
        }
        canvas = {"kind": "event", "name": "canvas_ddl"}
        self.assertTrue(trigger_enabled(config, canvas, env={"SCHEDULE_LOOP_BRIDGE": "on"}))
        self.assertFalse(trigger_enabled(config, canvas, env={"SCHEDULE_LOOP_BRIDGE": "off"}))
        off = {"triggers": {**config["triggers"], "event": {"canvas_ddl": False}}}
        self.assertFalse(trigger_enabled(off, canvas, env={"SCHEDULE_LOOP_BRIDGE": "on"}))
        self.assertFalse(trigger_enabled(config, {"kind": "event", "name": "research_topic_created"}))
        self.assertFalse(trigger_enabled(config, {"kind": "event", "name": "learning_canvas_change"}))
        enabled_learning = {
            "triggers": {
                **config["triggers"],
                "event": {**config["triggers"]["event"], "learning_canvas_change": True},
            }
        }
        self.assertTrue(trigger_enabled(enabled_learning, {"kind": "event", "name": "learning_canvas_change"}))
        self.assertFalse(trigger_enabled(config, {"kind": "event", "name": "learning_material_changed"}))
        self.assertFalse(trigger_enabled(config, {"kind": "schedule", "name": "schedule_patrol"}))
        self.assertFalse(trigger_enabled({"triggers": {"enabled": False}}, canvas, env={"SCHEDULE_LOOP_BRIDGE": "on"}))

    def test_due_window_and_interval_helpers(self):
        self.assertEqual(due_patrol_window(["08:00", "20:00"], "2026-12-15T08:05:00+08:00", "+08:00"), "2026-12-15T08:00")
        self.assertEqual(due_patrol_window(["08:00", "20:00"], "2026-12-15T20:05:00+08:00", "+08:00"), "2026-12-15T20:00")
        self.assertIsNone(due_patrol_window(["08:00", "20:00"], "2026-12-15T07:59:00+08:00", "+08:00"))
        now = dt.datetime(2026, 12, 15, 1, 0, tzinfo=dt.timezone.utc)
        self.assertTrue(interval_due(None, 24, now))
        self.assertFalse(interval_due("2026-12-15T00:00:00+00:00", 24, now))
        self.assertTrue(interval_due("2026-12-13T23:00:00+00:00", 24, now))


class ScheduleTriggerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.writeback = self.root / "writeback"
        self.intake = self.root / "intake.jsonl"
        self.store = make_store(self.root)
        add_task(self.store, "task_due", deadline="2026-12-16T08:00:00+08:00", title="Due soon")
        add_task(self.store, "task_far", deadline="2026-12-25T08:00:00+08:00", title="Far away")
        add_task(self.store, "task_none", deadline=None, title="No deadline")
        self.store.put_block(
            {
                "block_id": "blk_1",
                "task_id": "task_due",
                "start_time": "2026-12-15T10:00:00+08:00",
                "end_time": "2026-12-15T10:45:00+08:00",
            }
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def base_config(self, **overrides):
        config = {
            "triggers": {
                "enabled": True,
                "event": {"canvas_ddl": None, "research_topic_created": False, "literature_imported": False},
                "schedule": {
                    "schedule_patrol": {"enabled": True, "times": ["08:00", "20:00"], "horizon_hours": 48},
                    "literature_triage": {"enabled": False, "interval_hours": 24, "batch_limit": 10},
                },
                "limits": {"max_proposals_per_day": 10, "max_runs_per_tick": 5},
                "timezone": "+08:00",
            }
        }
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(config["triggers"].get(key), dict):
                config["triggers"][key].update(value)
            else:
                config["triggers"][key] = value
        return config

    def test_patrol_fires_once_per_window_and_creates_intake_line(self):
        self.store.put_block(
            {
                "block_id": "blk_remove",
                "task_id": "task_due",
                "start_time": "2026-12-15T10:00:00+08:00",
                "end_time": "2026-12-15T10:45:00+08:00",
            }
        )
        # Remove the scheduled block so task_due is genuinely unscheduled.
        conn = self.store._conn
        with conn:
            conn.execute("DELETE FROM blocks")
        result = tick(
            store=self.store,
            config=self.base_config(),
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now=NOW,
        )
        self.assertEqual(result["schedule_fired"], 1)
        rows = [json.loads(line) for line in self.intake.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["trigger"]["kind"], "schedule")
        self.assertEqual(rows[0]["trigger"]["name"], "schedule_patrol")
        self.assertEqual(rows[0]["task_type"], "schedule")
        self.assertEqual(rows[0]["payload"]["task_ids"], ["task_due"])
        self.assertTrue(rows[0]["id"].startswith("trg_schedule_patrol_"))

        again = tick(
            store=self.store,
            config=self.base_config(),
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now=NOW,
        )
        self.assertEqual(again["schedule_fired"], 0)
        self.assertEqual(len(self.intake.read_text(encoding="utf-8").splitlines()), 1)

        evening = tick(
            store=self.store,
            config=self.base_config(),
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now="2026-12-15T20:05:00+08:00",
        )
        self.assertEqual(evening["schedule_fired"], 1)
        rows = [json.loads(line) for line in self.intake.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["id"], rows[1]["id"])
        state = json.loads(state_path(self.writeback).read_text(encoding="utf-8"))
        self.assertEqual(state["rules"]["schedule_patrol"]["last_window"], "2026-12-15T20:00")

    def test_noop_when_no_unscheduled_tasks_and_daily_cap(self):
        conn = self.store._conn
        with conn:
            conn.execute("DELETE FROM blocks")
            conn.execute("DELETE FROM tasks WHERE task_id='task_due'")
        result = tick(
            store=self.store,
            config=self.base_config(),
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now=NOW,
        )
        self.assertEqual(result["schedule_fired"], 0)
        self.assertIn("schedule_patrol", result["noop"])
        self.assertFalse(self.intake.exists())

        add_task(self.store, "task_due2", deadline="2026-12-16T09:00:00+08:00")
        capped = self.base_config(limits={"max_proposals_per_day": 0})
        result2 = tick(
            store=self.store,
            config=capped,
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now="2026-12-15T20:05:00+08:00",
        )
        self.assertEqual(result2["schedule_fired"], 0)
        self.assertIn("schedule_patrol:daily-cap", result2["skipped"])

    def test_corrupt_state_fails_closed(self):
        path = state_path(self.writeback)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        store_state = TriggerStateStore(path)
        self.assertTrue(store_state.corrupt)
        result = tick(
            store=self.store,
            config=self.base_config(),
            writeback_dir=self.writeback,
            intake_path=self.intake,
            now=NOW,
        )
        self.assertTrue(result.get("corrupt"))
        self.assertEqual(result["schedule_fired"], 0)

    def test_literature_triage_uses_reader_and_respects_interval(self):
        calls = []

        def reader(limit=10):
            calls.append(limit)
            return {"ok": True, "items": [{"id": "rlit_1", "project_id": "rproj_1", "title": "Paper One"}]}

        config = self.base_config(
            schedule={
                "schedule_patrol": {"enabled": False, "times": ["08:00"], "horizon_hours": 48},
                "literature_triage": {"enabled": True, "interval_hours": 24, "batch_limit": 3},
            }
        )
        result = tick(
            store=self.store,
            config=config,
            writeback_dir=self.writeback,
            intake_path=self.intake,
            uos_reader=reader,
            now="2026-12-15T09:00:00+08:00",
        )
        self.assertEqual(result["schedule_fired"], 1)
        rows = [json.loads(line) for line in self.intake.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[0]["task_type"], "research")
        self.assertEqual(rows[0]["trigger"]["name"], "literature_triage")
        self.assertEqual(rows[0]["payload"]["literature_ids"], ["rlit_1"])
        self.assertEqual(calls, [3])
        second = tick(
            store=self.store,
            config=config,
            writeback_dir=self.writeback,
            intake_path=self.intake,
            uos_reader=reader,
            now="2026-12-15T10:00:00+08:00",
        )
        self.assertEqual(second["schedule_fired"], 0)
        self.assertEqual(len(calls), 1)


class PatrolWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = make_store(self.root)
        self.workflow = ScheduleLoopWorkflow(self.store, ProviderRouter.from_config({}))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_patrol_proposes_blocks_for_unscheduled_tasks_through_gate(self):
        add_task(self.store, "task_patrol", deadline="2026-12-16T08:00:00+08:00", title="Patrol task")
        result = self.workflow.patrol_unscheduled(now=NOW, offline=True, horizon_hours=48)
        self.assertTrue(result["task_id"])
        self.assertTrue(result["changeset_id"])
        self.assertFalse(result["held"])
        record = self.store.get_changeset(result["changeset_id"])
        self.assertEqual(record["status"], "Applied")
        self.assertTrue(record["snapshot_id"])
        self.assertEqual(len(self.store.list_blocks()), 1)
        replay = self.workflow.patrol_unscheduled(now=NOW, offline=True, horizon_hours=48)
        self.assertEqual(replay["reason"], "nothing-to-schedule")

    def test_patrol_conflict_is_held_for_approval(self):
        # Deadline inside the DDL buffer triggers a HIGH-risk hold.
        add_task(self.store, "task_tight", deadline="2026-12-15T08:30:00+08:00", title="Tight DDL")
        result = self.workflow.patrol_unscheduled(now=NOW, offline=True, horizon_hours=48)
        self.assertTrue(result["held"])
        record = self.store.get_changeset(result["changeset_id"])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "HIGH")
        self.assertEqual(self.store.list_blocks(), [])

    def test_schedule_handler_dispatches_patrol_trigger(self):
        add_task(self.store, "task_dispatch", deadline="2026-12-16T08:00:00+08:00", title="Dispatch task")
        registry = TaskHandlerRegistry()
        registry.register(ScheduleTaskHandler(), ["schedule"])
        envelope = TaskEnvelope(
            task_type="schedule",
            source="trigger:schedule-patrol",
            objective="patrol",
            idempotency_key="trg_test",
            payload={"trigger": {"kind": "schedule", "name": "schedule_patrol"}, "horizon_hours": 48},
        )
        result = TaskDispatcher(registry).dispatch(
            envelope,
            {
                "store": self.store,
                "router": ProviderRouter.from_config({}),
                "offline": True,
                "now": lambda: NOW,
                "tz": "+08:00",
            },
        )
        self.assertTrue(result.ok)
        self.assertEqual(len(result.changeset_ids), 1)
        self.assertFalse(result.held)
        self.assertEqual(result.detail["proposed_by"], "trigger:schedule-patrol")


if __name__ == "__main__":
    unittest.main()
