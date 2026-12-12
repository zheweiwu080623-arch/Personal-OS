import json
import tempfile
import unittest
from itertools import count
from pathlib import Path

from university_os.schedule_loop import projection, review_cli, store as store_mod


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )
        self.store.create_task(
            {
                "task_id": "task_1",
                "title": "Read paper",
                "source_ref": {
                    "source_id": "notice:1",
                    "raw_excerpt": "x" * 200,
                },
            }
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_view_masks_excerpt_and_lists_pending(self):
        view = projection.build_view(self.store)
        self.assertEqual(len(view["tasks"][0]["source_ref"]["raw_excerpt"]), 80)
        self.assertEqual(view["state"], "DRAFTING")

    def test_write_view_roundtrip(self):
        path = Path(self.tmp.name) / "proposal_view.json"
        projection.write_view(self.store, path)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "personal-os.schedule-loop.view.v1")


class ReviewCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )
        self.store.put_block(
            {
                "block_id": "blk_1",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": False,
            }
        )
        self.store.propose_changeset(
            {
                "changeset_id": "cs_1",
                "base_revision": 0,
                "diff": {"added": [], "moved": [], "removed": ["blk_1"]},
                "risk_level": "MEDIUM",
                "proposed_by": "planner-agent",
            }
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_cli_approve_applies(self):
        code = review_cli.main(
            ["--data-dir", self.tmp.name, "approve", "cs_1", "--note", "ok by me"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.store.list_blocks(), [])
        self.assertEqual(self.store.revision(), 1)

    def test_cli_reject_keeps_blocks(self):
        code = review_cli.main(["--data-dir", self.tmp.name, "reject", "cs_1"])
        self.assertEqual(code, 0)
        self.assertEqual(len(self.store.list_blocks()), 1)
        self.assertEqual(
            self.store.get_changeset("cs_1")["status"], "Rejected"
        )

    def test_cli_view_and_list_exit_zero(self):
        self.assertEqual(review_cli.main(["--data-dir", self.tmp.name, "view"]), 0)
        self.assertEqual(review_cli.main(["--data-dir", self.tmp.name, "list"]), 0)


if __name__ == "__main__":
    unittest.main()
