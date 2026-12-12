import unittest

from university_os.schedule_loop import validator


class ValidatorTests(unittest.TestCase):
    def test_overlap_detected(self):
        blocks = [
            {"block_id": "a", "start_time": "2026-12-13T09:00:00+08:00", "end_time": "2026-12-13T10:00:00+08:00"},
            {"block_id": "b", "start_time": "2026-12-13T09:30:00+08:00", "end_time": "2026-12-13T10:30:00+08:00"},
        ]
        problems = validator.find_overlaps(blocks)
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]["kind"], "overlap")

    def test_ddl_buffer_violation(self):
        task = {"task_id": "t", "deadline": "2026-12-13T20:00:00+08:00"}
        block = {
            "block_id": "b",
            "task_id": "t",
            "start_time": "2026-12-13T19:00:00+08:00",
            "end_time": "2026-12-13T20:00:00+08:00",
        }
        problems = validator.ddl_violations([block], [task], buffer_minutes=180)
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]["kind"], "ddl_buffer")

    def test_human_locked_block_cannot_move(self):
        current = [
            {
                "block_id": "locked",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
            }
        ]
        changeset = {
            "diff": {
                "added": [],
                "moved": [
                    {
                        "block_id": "locked",
                        "to": {
                            "start_time": "2026-12-13T11:00:00+08:00",
                            "end_time": "2026-12-13T12:00:00+08:00",
                        },
                    }
                ],
                "removed": [],
            }
        }
        violations = validator.human_lock_violations(changeset, current)
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0]["kind"], "human_locked")

    def test_clean_addition_is_low_risk(self):
        changeset = {
            "diff": {
                "added": [
                    {
                        "block_id": "new",
                        "start_time": "2026-12-13T14:00:00+08:00",
                        "end_time": "2026-12-13T15:00:00+08:00",
                        "is_human_locked": False,
                    }
                ],
                "moved": [],
                "removed": [],
            }
        }
        result = validator.validate_changeset(changeset, [], [])
        self.assertTrue(result["ok"])
        self.assertEqual(result["risk_level"], "LOW")

    def test_overlap_with_existing_is_high_risk(self):
        current = [
            {
                "block_id": "existing",
                "start_time": "2026-12-13T14:00:00+08:00",
                "end_time": "2026-12-13T15:00:00+08:00",
                "is_human_locked": False,
            }
        ]
        changeset = {
            "diff": {
                "added": [
                    {
                        "block_id": "new",
                        "start_time": "2026-12-13T14:30:00+08:00",
                        "end_time": "2026-12-13T15:30:00+08:00",
                        "is_human_locked": False,
                    }
                ],
                "moved": [],
                "removed": [],
            }
        }
        result = validator.validate_changeset(changeset, [], current)
        self.assertFalse(result["ok"])
        self.assertEqual(result["risk_level"], "HIGH")


if __name__ == "__main__":
    unittest.main()
