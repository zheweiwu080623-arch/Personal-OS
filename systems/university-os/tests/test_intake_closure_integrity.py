"""Intake closure integrity tests: capture replay and material move atomicity."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import (  # noqa: E402
    LearningConflict,
    LearningPersistenceError,
    LearningWorkspace,
)
from university_os.learning_daily import LearningDailyService  # noqa: E402
from university_os.learning_materials import LearningMaterialsService  # noqa: E402


class IntakeClosureIntegrityTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-intake-closure-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.data)
        self.workspace.initialize()
        self.daily = LearningDailyService(self.workspace)
        self.project_a = self.workspace.create_project(
            title="AUDIT Alpha Project", objective="AUDIT alpha objective"
        )
        self.project_b = self.workspace.create_project(
            title="AUDIT Beta Project", objective="AUDIT beta objective"
        )
        self.unit_a = self.workspace.add_unit(
            self.project_a["id"], title="AUDIT Alpha Unit",
            objective="Study alpha vectors", materials=["AUDIT alpha"],
        )

    def _capture(self, **extra):
        return {
            "original_text": "学习了 AUDIT Alpha 30 分钟，理解了 alpha vectors，但是还需要复习 beta edge cases",
            "project_id": self.project_a["id"], "unit_id": self.unit_a["id"],
            "surface": "audit-browser", **extra,
        }

    def _counts(self):
        state = self.workspace.state()
        return {
            "activities": len(state["activities"]),
            "sessions": len(state["sessions"]),
            "evidence": len(state["evidence"]),
        }

    def test_capture_retry_and_restart_return_existing_three_ids(self):
        payload = self._capture()
        first = self.daily.save(payload)
        second = self.daily.save(payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["session_id"], second["session_id"])
        self.assertEqual(first["evidence_id"], second["evidence_id"])
        self.assertTrue(second.get("idempotent_replay"))
        self.assertEqual(self._counts(), {"activities": 1, "sessions": 1, "evidence": 1})
        events = self.workspace.storage.events.tail(10)
        self.assertEqual(events[-2]["event_type"], "learning.activity.captured")
        self.assertEqual(events[-1]["event_type"], "learning.activity.idempotent_replay")
        restarted = LearningDailyService(LearningWorkspace(self.data))
        third = restarted.save(payload)
        self.assertEqual(first["id"], third["id"])
        self.assertEqual(self._counts(), {"activities": 1, "sessions": 1, "evidence": 1})

    def test_explicit_capture_id_reuse_with_different_payload_conflicts(self):
        first = self.daily.save(self._capture(capture_id="cap_audit_fixed_001"))
        with self.assertRaises(LearningConflict):
            self.daily.save(self._capture(
                capture_id="cap_audit_fixed_001", original_text="different synthetic capture",
            ))
        self.assertEqual(first["id"], self.workspace.state()["activities"][0]["id"])
        self.assertEqual(self._counts(), {"activities": 1, "sessions": 1, "evidence": 1})

    def test_concurrent_confirmations_create_one_activity_session_evidence_triplet(self):
        payload = self._capture(capture_id="cap_audit_concurrent_001")
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda _index: self.daily.save(payload), range(2)))
        self.assertEqual({row["id"] for row in rows}, {rows[0]["id"]})
        self.assertEqual({row["session_id"] for row in rows}, {rows[0]["session_id"]})
        self.assertEqual({row["evidence_id"] for row in rows}, {rows[0]["evidence_id"]})
        self.assertEqual(self._counts(), {"activities": 1, "sessions": 1, "evidence": 1})

    def test_event_append_failure_rolls_back_then_retry_converges(self):
        payload = self._capture(capture_id="cap_audit_failure_001")
        with mock.patch.object(
            self.workspace.storage.events, "append",
            side_effect=OSError("AUDIT_SYNTHETIC_EVENT_APPEND_FAILURE"),
        ):
            with self.assertRaises(LearningPersistenceError):
                self.daily.save(payload)
        self.assertEqual(self._counts(), {"activities": 0, "sessions": 0, "evidence": 0})
        recovered = self.daily.save(payload)
        self.assertTrue(recovered["id"])
        self.assertEqual(self._counts(), {"activities": 1, "sessions": 1, "evidence": 1})

    def test_inbox_capture_retry_is_also_idempotent(self):
        payload = {
            "original_text": "紫藤盆景周二浇水备忘", "surface": "audit-browser",
            "capture_id": "cap_audit_inbox_001",
        }
        first = self.daily.save(payload)
        second = self.daily.save(payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["classification_state"], "INBOX")
        self.assertTrue(second.get("idempotent_replay"))
        self.assertEqual(len(self.workspace.state()["activities"]), 1)

    def test_material_reclassification_moves_reference_atomically(self):
        service = LearningMaterialsService(self.workspace)
        material = service.record({
            "cairn_ref": "cairn:learning-material:lm_audit_move",
            "original_filename": "audit-move.md", "source": "qq_official",
            "content_sha256": "A" * 64, "size_bytes": 12,
        })
        service.classify(material["id"], {
            "project_id": self.project_a["id"], "unit_id": self.unit_a["id"],
            "reason": "audit first project",
        })
        moved = service.classify(material["id"], {
            "project_id": self.project_b["id"], "reason": "audit move to beta",
        })
        self.assertEqual(moved["project_id"], self.project_b["id"])
        self.assertEqual(moved["classification_state"], "ACCEPTED")
        state = self.workspace.state()
        by_id = {row["id"]: row for row in state["projects"]}
        self.assertNotIn(material["cairn_ref"], by_id[self.project_a["id"]]["resource_refs"])
        self.assertIn(material["cairn_ref"], by_id[self.project_b["id"]]["resource_refs"])
        self.assertEqual(
            self.workspace.get_project(self.project_a["id"])["external_materials"], []
        )
        self.assertEqual([
            row["id"] for row in
            self.workspace.get_project(self.project_b["id"])["external_materials"]
        ], [material["id"]])
        self.assertEqual(len(moved["decision_history"]), 2)
        self.assertEqual(moved["decision_history"][-1]["before"]["project_id"], self.project_a["id"])

    def test_material_move_rolls_back_on_event_failure_then_retry_is_unique(self):
        service = LearningMaterialsService(self.workspace)
        material = service.record({
            "cairn_ref": "cairn:learning-material:lm_audit_rollback",
            "original_filename": "audit-rollback.md", "source": "qq_official",
            "content_sha256": "B" * 64, "size_bytes": 12,
        })
        service.classify(material["id"], {"project_id": self.project_a["id"]})
        with mock.patch.object(
            self.workspace.storage.events, "append",
            side_effect=OSError("AUDIT_SYNTHETIC_MOVE_EVENT_FAILURE"),
        ):
            with self.assertRaises(LearningPersistenceError):
                service.classify(material["id"], {"project_id": self.project_b["id"]})
        state = self.workspace.state()
        row = next(item for item in state["external_materials"] if item["id"] == material["id"])
        by_id = {item["id"]: item for item in state["projects"]}
        self.assertEqual(row["project_id"], self.project_a["id"])
        self.assertIn(material["cairn_ref"], by_id[self.project_a["id"]]["resource_refs"])
        self.assertNotIn(material["cairn_ref"], by_id[self.project_b["id"]]["resource_refs"])
        moved = service.classify(material["id"], {"project_id": self.project_b["id"]})
        repeated = service.classify(material["id"], {"project_id": self.project_b["id"]})
        self.assertEqual(moved["id"], repeated["id"])
        state = self.workspace.state()
        by_id = {item["id"]: item for item in state["projects"]}
        self.assertNotIn(material["cairn_ref"], by_id[self.project_a["id"]]["resource_refs"])
        self.assertEqual(
            by_id[self.project_b["id"]]["resource_refs"].count(material["cairn_ref"]), 1
        )


if __name__ == "__main__":
    unittest.main()
