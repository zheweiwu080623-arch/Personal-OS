import tempfile
import unittest
from itertools import count
from pathlib import Path

from university_os.schedule_loop import policy, store as store_mod, validator


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _changeset(self, added, *, revision=None):
        return {
            "changeset_id": "cs_1",
            "base_revision": revision if revision is not None else self.store.revision(),
            "diff": {"added": added, "moved": [], "removed": []},
            "risk_level": "HIGH",
            "proposed_by": "planner-agent",
        }

    def test_low_risk_is_auto_applied(self):
        changeset = self._changeset(
            [
                {
                    "block_id": "blk_new",
                    "start_time": "2026-12-13T14:00:00+08:00",
                    "end_time": "2026-12-13T15:00:00+08:00",
                    "is_human_locked": False,
                }
            ]
        )
        self.store.propose_changeset(changeset)
        validation = validator.validate_changeset(changeset, [], [])
        result = policy.apply_or_hold(self.store, changeset, validation)
        self.assertFalse(result["held"])
        self.assertEqual(len(self.store.list_blocks()), 1)
        self.assertEqual(self.store.revision(), 1)

    def test_high_risk_is_held_for_approval(self):
        current = [
            {
                "block_id": "locked",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
            }
        ]
        self.store.put_block(current[0])
        changeset = self._changeset(
            [],
        )
        changeset["diff"]["moved"] = [
            {
                "block_id": "locked",
                "to": {
                    "start_time": "2026-12-13T11:00:00+08:00",
                    "end_time": "2026-12-13T12:00:00+08:00",
                },
            }
        ]
        self.store.propose_changeset(changeset)
        validation = validator.validate_changeset(changeset, [], current)
        result = policy.apply_or_hold(self.store, changeset, validation)
        self.assertTrue(result["held"])
        self.assertEqual(
            self.store.get_changeset("cs_1")["status"], "AwaitingApproval"
        )
        events = self.store.list_events(limit=5)
        self.assertEqual(events[0]["kind"], "approval_requested")

    def test_low_verdict_is_revalidated_before_auto_apply(self):
        changeset = self._changeset(
            [
                {
                    "block_id": "blk_new",
                    "start_time": "2026-12-13T14:00:00+08:00",
                    "end_time": "2026-12-13T15:00:00+08:00",
                    "is_human_locked": False,
                }
            ]
        )
        self.store.propose_changeset(changeset)
        stale_validation = validator.validate_changeset(changeset, [], [])
        self.assertEqual(stale_validation["risk_level"], "LOW")
        # State changes after the proposal: a human locks the overlapping slot.
        self.store.put_block(
            {
                "block_id": "locked",
                "start_time": "2026-12-13T14:00:00+08:00",
                "end_time": "2026-12-13T15:00:00+08:00",
                "is_human_locked": True,
            }
        )
        result = policy.apply_or_hold(self.store, changeset, stale_validation)
        self.assertTrue(result["held"])
        self.assertEqual(self.store.get_changeset("cs_1")["status"], "AwaitingApproval")


if __name__ == "__main__":
    unittest.main()
