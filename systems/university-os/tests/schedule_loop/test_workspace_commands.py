import tempfile
import unittest
from pathlib import Path

from university_os.schedule_loop import store as store_mod


class WorkspaceTaskCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = store_mod.ScheduleLoopStore(Path(self.tmp.name))
        self.task = self.store.create_task({
            "task_id": "task_command01",
            "title": "Start command test",
            "source_ref": {"source_id": "test"},
            "project_ref": {"kind": "research_project", "id": "rproj_command"},
            "task_status": "planned",
            "acceptance_status": "pending",
            "verification_status": "unverified",
        })

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_command_uses_cas_checkpoint_and_leaves_acceptance_untouched(self):
        first = self.store.apply_task_command(
            "task_command01",
            "mark_ready",
            expected_revision=0,
            command_id="cmd_mark_ready_1",
            note="inputs confirmed",
        )
        self.assertEqual(first["revision"], 1)
        self.assertEqual(first["task"]["task_status"], "ready")
        self.assertEqual(first["task"]["verification_status"], "unverified")
        self.assertEqual(first["task"]["acceptance_status"], "pending")
        self.assertTrue(first["snapshot_id"])
        second = self.store.apply_task_command(
            "task_command01",
            "start",
            expected_revision=1,
            command_id="cmd_start_1",
        )
        self.assertEqual(second["task"]["task_status"], "in_progress")
        self.assertEqual(self.store.revision(), 2)

        repeated = self.store.apply_task_command(
            "task_command01",
            "mark_ready",
            expected_revision=0,
            command_id="cmd_mark_ready_1",
        )
        self.assertTrue(repeated["idempotent"])
        self.assertEqual(self.store.revision(), 2)

        with self.assertRaises(store_mod.RevisionConflict):
            self.store.apply_task_command(
                "task_command01",
                "block",
                expected_revision=1,
                command_id="cmd_stale_1",
            )
        with self.assertRaises(store_mod.InvalidTransition):
            self.store.apply_task_command(
                "task_command01",
                "complete",
                expected_revision=2,
                command_id="cmd_skip_review",
            )
        self.assertEqual(self.store.revision(), 2)

        rolled_back = self.store.rollback(first["snapshot_id"], actor="human")
        self.assertEqual(rolled_back["revision"], 0)
        self.assertEqual(
            self.store.get_task("task_command01")["task_status"], "planned"
        )


if __name__ == "__main__":
    unittest.main()
