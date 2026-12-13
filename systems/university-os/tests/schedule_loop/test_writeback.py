import json
import os
import pathlib
import tempfile
import unittest
from itertools import count

from university_os import integration
from university_os.schedule_loop import store as store_mod
from university_os.schedule_loop import writeback


FIXED_NOW = "2026-12-12T10:00:00+00:00"


def build_store(root):
    counter = count()
    return store_mod.ScheduleLoopStore(
        root,
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
        now=lambda: FIXED_NOW,
    )


class WritebackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.loop_dir = pathlib.Path(self.tmp.name) / "loop"
        self.target = pathlib.Path(self.tmp.name) / "uos"
        self.store = build_store(self.loop_dir)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _add_loop_task(self, task_id="task_alpha", title="线性代数作业"):
        return self.store.create_task(
            {
                "task_id": task_id,
                "title": title,
                "source_ref": {"source_id": "ingest:it_1", "raw_excerpt": "作业通知原文片段" * 5},
                "deadline": "2026-12-18T23:59:00+08:00",
                "estimated_minutes": 60,
                "priority": "HIGH",
                "proposed_by": "ingest-agent",
            }
        )

    def test_sync_writes_planning_tasks_and_blocks_file(self):
        self._add_loop_task()
        self.store.put_block(
            {
                "block_id": "blk_a",
                "task_id": "task_alpha",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
            }
        )
        result = writeback.sync(self.store, self.target)
        self.assertTrue(result["ok"])
        self.assertEqual(result["planning_tasks"], 1)
        self.assertEqual(result["blocks"], 1)

        planning = json.loads((self.target / "store" / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(planning), 1)
        self.assertEqual(planning[0]["source"], "schedule_loop")
        self.assertEqual(planning[0]["loop_task_id"], "task_alpha")
        self.assertEqual(planning[0]["status"], "open")
        self.assertEqual(planning[0]["priority"], 1)

        blocks = json.loads(
            (self.target / "schedule_loop" / "schedule_loop_blocks.json").read_text(encoding="utf-8")
        )
        self.assertEqual(blocks["schema"], "personal-os.schedule-loop.blocks.v1")
        self.assertEqual(blocks["revision"], 0)
        self.assertEqual(blocks["blocks"][0]["task_title"], "线性代数作业")

    def test_sync_preserves_human_planning_tasks(self):
        planning_path = self.target / "store" / "tasks.json"
        planning_path.parent.mkdir(parents=True, exist_ok=True)
        planning_path.write_text(
            json.dumps(
                [
                    {
                        "id": "task_human1",
                        "kind": "task",
                        "title": "人类自己的任务",
                        "status": "open",
                        "source": "user",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self._add_loop_task()
        writeback.sync(self.store, self.target)
        planning = json.loads(planning_path.read_text(encoding="utf-8"))
        sources = {record["id"]: record["source"] for record in planning}
        self.assertIn("task_human1", sources)
        self.assertEqual(sources["task_human1"], "user")
        self.assertEqual(len(planning), 2)

    def test_sync_is_idempotent(self):
        self._add_loop_task()
        first = writeback.sync(self.store, self.target)
        planning_path = self.target / "store" / "tasks.json"
        snapshot = planning_path.read_bytes()
        second = writeback.sync(self.store, self.target)
        self.assertEqual(second["planning_tasks"], first["planning_tasks"])
        self.assertEqual(planning_path.read_bytes(), snapshot)
        planning = json.loads(planning_path.read_text(encoding="utf-8"))
        self.assertEqual(len(planning), 1)

    def test_rollback_then_sync_rewinds_projections(self):
        self._add_loop_task()
        writeback.sync(self.store, self.target)
        snapshot = self.store.checkpoint("before removal", actor="test")
        self.store.create_task(
            {
                "task_id": "task_beta",
                "title": "误加的任务",
                "source_ref": {"source_id": "ingest:it_2", "raw_excerpt": "x"},
                "proposed_by": "ingest-agent",
            }
        )
        writeback.sync(self.store, self.target)
        planning = json.loads((self.target / "store" / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(planning), 2)
        self.store.rollback(snapshot["snapshot_id"], actor="human")
        writeback.sync(self.store, self.target)
        planning = json.loads((self.target / "store" / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(planning), 1)
        self.assertEqual(planning[0]["loop_task_id"], "task_alpha")
        blocks = json.loads(
            (self.target / "schedule_loop" / "schedule_loop_blocks.json").read_text(encoding="utf-8")
        )
        self.assertEqual(blocks["revision"], 0)
        self.assertEqual(blocks["blocks"], [])

    def test_planning_task_id_is_deterministic_and_scoped(self):
        self.assertEqual(writeback.planning_task_id("x"), writeback.planning_task_id("x"))
        self.assertNotEqual(writeback.planning_task_id("x"), writeback.planning_task_id("y"))
        self.assertRegex(writeback.planning_task_id("x"), r"^task_[0-9a-f]{20}$")


class IntegrationViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("UNIVERSITY_OS_DATA")
        os.environ["UNIVERSITY_OS_DATA"] = self.tmp.name

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("UNIVERSITY_OS_DATA", None)
        else:
            os.environ["UNIVERSITY_OS_DATA"] = self.old_env
        self.tmp.cleanup()

    def test_view_is_honest_when_projection_missing(self):
        payload = integration.schedule_loop_view(None)
        self.assertEqual(payload["schema"], "uos.integration.schedule_loop.v1")
        self.assertFalse(payload["data"]["available"])
        self.assertTrue(any("尚未生成" in u for u in payload["unknowns"]))

    def test_view_returns_blocks_and_honors_limit(self):
        proj_dir = pathlib.Path(self.tmp.name) / "schedule_loop"
        proj_dir.mkdir(parents=True)
        blocks = [
            {
                "block_id": f"blk_{i}",
                "task_id": f"task_{i}",
                "task_title": f"任务 {i}",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
            }
            for i in range(10)
        ]
        (proj_dir / "schedule_loop_blocks.json").write_text(
            json.dumps(
                {
                    "schema": "personal-os.schedule-loop.blocks.v1",
                    "revision": 7,
                    "generated_at": FIXED_NOW,
                    "tasks": [],
                    "blocks": blocks,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        payload = integration.schedule_loop_view(None, limit=3)
        self.assertTrue(payload["data"]["available"])
        self.assertEqual(payload["data"]["revision"], 7)
        self.assertEqual(len(payload["data"]["blocks"]), 3)


if __name__ == "__main__":
    unittest.main()
