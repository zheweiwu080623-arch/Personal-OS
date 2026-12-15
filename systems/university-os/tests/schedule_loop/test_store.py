import tempfile
import unittest
from itertools import count
from pathlib import Path

from university_os.schedule_loop import store as store_mod
from university_os.schedule_loop import validator as validator_mod


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(self.counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _task(self, task_id="task_1"):
        return {
            "task_id": task_id,
            "title": "Study",
            "source_ref": {"source_id": "notice:1", "raw_excerpt": "due Friday"},
            "estimated_minutes": 60,
            "proposed_by": "ingest-agent",
        }

    def _block(self, block_id="blk_1", start="2026-12-13T09:00:00+08:00"):
        return {
            "block_id": block_id,
            "start_time": start,
            "end_time": "2026-12-13T10:00:00+08:00",
            "is_human_locked": False,
            "source": "agent",
        }

    def test_revision_cas_blocks_stale_proposal(self):
        self.store.create_task(self._task())
        changeset = {
            "changeset_id": "cs_1",
            "base_revision": 5,
            "diff": {"added": [], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        with self.assertRaises(store_mod.RevisionConflict):
            self.store.propose_changeset(changeset)

    def test_apply_changeset_moves_and_adds_blocks(self):
        self.store.create_task(self._task())
        self.store.put_block(self._block("blk_a", "2026-12-13T09:00:00+08:00"))
        changeset = {
            "changeset_id": "cs_1",
            "base_revision": 0,
            "diff": {
                "added": [self._block("blk_b", "2026-12-13T10:00:00+08:00")],
                "moved": [
                    {
                        "block_id": "blk_a",
                        "to": {
                            "start_time": "2026-12-13T20:00:00+08:00",
                            "end_time": "2026-12-13T21:00:00+08:00",
                        },
                    }
                ],
                "removed": [],
            },
            "risk_level": "MEDIUM",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(changeset)
        self.store.apply_changeset("cs_1", decided_by="human")
        blocks = self.store.list_blocks()
        self.assertEqual(len(blocks), 2)
        moved = next(b for b in blocks if b["block_id"] == "blk_a")
        self.assertEqual(moved["start_time"], "2026-12-13T20:00:00+08:00")
        self.assertEqual(self.store.revision(), 1)

    def test_rollback_restores_full_state(self):
        self.store.create_task(self._task("task_1"))
        self.store.checkpoint("before-second-task", actor="test")
        self.store.create_task(self._task("task_2"))
        self.assertEqual(len(self.store.list_tasks()), 2)
        snapshot_id = self.store.list_checkpoints()[0]["snapshot_id"]
        self.store.rollback(snapshot_id, actor="test")
        tasks = self.store.list_tasks()
        self.assertEqual([t["task_id"] for t in tasks], ["task_1"])
        self.assertEqual(self.store.revision(), 0)

    def test_events_are_chained(self):
        self.store.create_task(self._task())
        events = self.store.list_events()
        self.assertEqual(events[0]["kind"], "task_created")
        self.assertIsNone(events[0]["prev_event_id"])

    def test_apply_changeset_blocks_stale_revision(self):
        stale = {
            "changeset_id": "cs_stale",
            "base_revision": 0,
            "diff": {"added": [self._block("blk_a")], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        advance = {
            "changeset_id": "cs_adv",
            "base_revision": 0,
            "diff": {"added": [self._block("blk_b")], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(stale)
        self.store.propose_changeset(advance)
        self.store.apply_changeset("cs_adv", decided_by="system")
        self.assertEqual(self.store.revision(), 1)
        with self.assertRaises(store_mod.RevisionConflict):
            self.store.apply_changeset("cs_stale", decided_by="human")

    def test_apply_edited_changeset_applies_valid_edited_diff(self):
        self.store.create_task(self._task())
        changeset = {
            "changeset_id": "cs_1",
            "base_revision": 0,
            "diff": {"added": [self._block("blk_a")], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(changeset)
        result = self.store.apply_edited_changeset(
            "cs_1",
            {"added": [self._block("blk_b")], "moved": [], "removed": []},
            decided_by="human",
        )
        self.assertTrue(result["ok"])
        record = self.store.get_changeset("cs_1")
        self.assertEqual(record["status"], "Applied")
        self.assertEqual([b["block_id"] for b in self.store.list_blocks()], ["blk_b"])

    def test_apply_edited_changeset_rejects_invalid_edited_diff(self):
        self.store.put_block(
            {
                "block_id": "locked",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
            }
        )
        changeset = {
            "changeset_id": "cs_1",
            "base_revision": 0,
            "diff": {"added": [self._block("blk_a")], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(changeset)
        result = self.store.apply_edited_changeset(
            "cs_1",
            {"added": [], "moved": [], "removed": ["locked"]},
            decided_by="human",
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["kind"], "human_locked")
        self.assertEqual(self.store.get_changeset("cs_1")["status"], "Draft")

    def test_cross_entity_research_records_apply_and_rollback_with_checkpoint(self):
        decision = {
            "decision_id": "rdec_plan_1",
            "project_id": "rproj_test",
            "target_type": "RESEARCH_DECISION",
            "target_id": "rproj_test",
            "decision": "ACCEPTED",
            "reason": "Human reviewed the selected fixture comparison.",
            "evidence_refs": [{"kind": "research_run", "run_id": "rrun_test_1"}],
            "evidence_run_ids": ["rrun_test_1"],
            "evidence_scope": "TEST_ONLY_SYNTHETIC_FIXTURE",
        }
        diff = {
            "added": [], "moved": [], "removed": [],
            "research_decisions": {"added": [decision], "updated": [], "removed": []},
        }
        changeset = {
            "changeset_id": "cs_research_1",
            "base_revision": 0,
            "diff": diff,
            "risk_level": "MEDIUM",
            "proposed_by": "research-decision-handler",
        }
        validation = validator_mod.validate_changeset(changeset, [], [])
        self.assertTrue(validation["ok"])
        self.assertEqual(validation["risk_level"], "MEDIUM")
        invalid = {
            **changeset,
            "diff": {
                **diff,
                "research_decisions": {
                    "added": [{**decision, "evidence_run_ids": ["not-a-run"]}],
                    "updated": [], "removed": [],
                },
            },
        }
        self.assertFalse(validator_mod.validate_changeset(invalid, [], [])["ok"])

        snapshot = self.store.checkpoint("before research decision", actor="test")
        self.store.propose_changeset(changeset)
        self.store.apply_changeset("cs_research_1", decided_by="human")
        self.assertEqual(len(self.store.list_research_records("decision")), 1)
        self.assertEqual(self.store.revision(), 1)
        self.store.rollback(snapshot["snapshot_id"], actor="human")
        self.assertEqual(self.store.list_research_records("decision"), [])
        self.assertEqual(self.store.revision(), 0)

    def test_learning_task_and_review_blocks_share_checkpoint_cas_and_rollback(self):
        learning_task = {
            "task_id": "task_learning_1",
            "title": "复习假设检验",
            "source_ref": {"source_id": "learning:goal_1", "raw_excerpt": "复习假设检验"},
            "deadline": None,
            "estimated_minutes": 45,
            "priority": "MEDIUM",
            "execution_status": "Pending",
            "acceptance_status": "NotReviewed",
            "proposed_by": "learning-handler",
            "task_kind": "learning",
            "project_ref": "lp_course",
            "course_ref": "STAT1000J",
            "prerequisites": ["lu_base"],
            "acceptance_criteria": ["完成一次练习"],
            "artifact_refs": [],
            "evidence_refs": ["learning:goal_1"],
            "metadata": {
                "risk_flags": [],
                "feasibility": "NO_DEADLINE",
                "estimation_basis": "explicit_user_estimate",
            },
        }
        block = {
            **self._block("blk_learning_1", "2026-12-13T11:00:00+08:00"),
            "end_time": "2026-12-13T12:00:00+08:00",
            "task_id": "task_learning_1",
            "task_kind": "learning",
            "course_ref": "STAT1000J",
        }
        diff = {
            "added": [block], "moved": [], "removed": [],
            "learning_tasks": {"added": [learning_task], "updated": [], "removed": []},
        }
        changeset = {
            "changeset_id": "cs_learning_1",
            "base_revision": 0,
            "diff": diff,
            "risk_level": "MEDIUM",
            "proposed_by": "learning-handler",
        }
        validation = validator_mod.validate_changeset(changeset, [], [])
        self.assertTrue(validation["ok"])
        self.assertEqual(validation["risk_level"], "MEDIUM")
        snapshot = self.store.checkpoint("before learning proposal", actor="test")
        self.store.propose_changeset(changeset)
        self.store.apply_changeset("cs_learning_1", decided_by="human")
        self.assertEqual(self.store.get_task("task_learning_1")["course_ref"], "STAT1000J")
        self.assertEqual(self.store.list_blocks()[0]["task_kind"], "learning")
        self.store.rollback(snapshot["snapshot_id"], actor="human")
        self.assertIsNone(self.store.get_task("task_learning_1"))
        self.assertEqual(self.store.list_blocks(), [])
        self.assertEqual(self.store.revision(), 0)


if __name__ == "__main__":
    unittest.main()
