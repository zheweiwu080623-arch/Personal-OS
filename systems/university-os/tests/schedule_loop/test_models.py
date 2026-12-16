import unittest

from university_os.schedule_loop import models


class ModelTests(unittest.TestCase):
    def test_task_defaults_and_roundtrip(self):
        task = models.Task(
            task_id="task_1",
            title="Study calculus",
            source_ref={"source_id": "notice:math", "raw_excerpt": "HW3 due Friday"},
            deadline="2026-12-18T23:59:00+08:00",
            created_at="2026-12-12T10:00:00+00:00",
        )
        restored = models.Task.from_dict(task.to_dict())
        self.assertEqual(restored.task_id, "task_1")
        self.assertEqual(restored.execution_status, "Pending")

    def test_invalid_enum_rejected(self):
        with self.assertRaises(ValueError):
            models.Task(
                task_id="task_2",
                title="x",
                source_ref={"source_id": "s", "raw_excerpt": "e"},
                execution_status="Flying",
            )

    def test_typed_project_ref_and_independent_status_axes(self):
        task = models.Task(
            task_id="task_12345678",
            title="Read paper",
            source_ref={"source_id": "source:1"},
            project_ref={"kind": "research_project", "id": "rproj_1"},
            task_status="waiting_review",
            verification_status="verified",
            acceptance_status="pending",
            execution_status="Completed",
        )
        self.assertEqual(
            task.status_axes(),
            {
                "task_status": "waiting_review",
                "verification_status": "verified",
                "acceptance_status": "pending",
            },
        )
        legacy = models.Task(
            task_id="task_legacy",
            title="Legacy",
            source_ref={"source_id": "source:2"},
            project_ref="lp_course",
        )
        self.assertEqual(legacy.project_ref, "lp_course")
        with self.assertRaises(ValueError):
            models.Task(
                task_id="task_invalid",
                title="Invalid",
                source_ref={"source_id": "source:3"},
                project_ref={"kind": "project", "id": "ambiguous"},
            )

    def test_checkpoint_sha_is_stable(self):
        first = models.Checkpoint.build(
            full_state={"revision": 0, "tasks": [], "blocks": []},
            reason="pre-change",
            revision=0,
            snapshot_id="snap_1",
            taken_at="2026-12-12T10:00:00+00:00",
        )
        second = models.Checkpoint.build(
            full_state={"revision": 0, "tasks": [], "blocks": []},
            reason="pre-change",
            revision=0,
            snapshot_id="snap_2",
            taken_at="2026-12-12T10:00:00+00:00",
        )
        self.assertEqual(first.full_state_sha256, second.full_state_sha256)
        self.assertRegex(first.full_state_sha256, r"^[0-9A-F]{64}$")

    def test_canonical_hash_is_order_independent(self):
        self.assertEqual(
            models.sha256_hex({"a": 1, "b": 2}),
            models.sha256_hex({"b": 2, "a": 1}),
        )


if __name__ == "__main__":
    unittest.main()
