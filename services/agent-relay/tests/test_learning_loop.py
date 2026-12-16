import json
import os
import pathlib
import sys
import tempfile
import unittest
from itertools import count
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod

from schedule_agents.envelope import TaskEnvelope
from schedule_agents.handlers.learning import LearningTaskHandler
from schedule_agents.learning_loop import LearningLoopEffectuator


class LearningLoopEffectuatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.uos = self.root / "uos"
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            self.root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-16T04:00:00+00:00",
        )
        self.handler = LearningTaskHandler()
        self.ctx = {
            "store": self.store,
            "writeback_dir": str(self.uos),
            "ts": "2026-12-16T04:00:00+00:00",
            "tz": "+08:00",
            "learning_reader": lambda **_kwargs: {
                "ok": True,
                "data": {
                    "selected_project_id": "lp_course",
                    "selected_course_ref": "STAT1000J",
                    "selected_course": {"course_name": "统计学基础", "project_title": "STAT1000J"},
                    "units": [{"unit_id": "lu_1", "title": "假设检验", "is_selected": True}],
                    "prerequisite_unit_refs": [],
                    "resource_refs": ["cairn:course:STAT1000J:notes"],
                },
            },
        }

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_applied_learning_proposal_creates_artifact_receipt_and_stales_after_rollback(self):
        envelope = TaskEnvelope(
            task_type="learning",
            source="cairn:manual-learning-goal",
            objective="复习假设检验",
            idempotency_key="learn_effect_1",
            payload={"goal": "复习假设检验", "course_ref": "STAT1000J", "estimated_minutes": 45},
        )
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.held)
        record = self.store.get_changeset(result.changeset_ids[0])
        self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        with patch.dict(os.environ, {"UNIVERSITY_OS_DATA": str(self.uos)}):
            effectuator = LearningLoopEffectuator(self.store, writeback_dir=self.uos)
            first = effectuator.tick()
        self.assertEqual(first["processed"], 1)
        loop = self.uos / "learning_loop"
        index = json.loads((loop / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["schema"], "personal-os.learning-loop-state.v1")
        self.assertEqual(index["counts"]["tasks"], 1)
        self.assertEqual(index["counts"]["receipts"], 1)
        self.assertEqual(index["counts"]["artifacts"], 1)
        receipt = index["receipts"][0]
        self.assertEqual(receipt["execution_status"], "Succeeded")
        self.assertEqual(receipt["verification_status"], "Verified")
        self.assertEqual(receipt["accepted_status"], "Pending")
        self.assertEqual(receipt["task_id"], index["tasks"][0]["task_id"])
        self.assertEqual(
            receipt["task_ref"],
            {"kind": "task", "id": index["tasks"][0]["task_id"]},
        )
        artifact = index["artifacts"][0]
        self.assertEqual(artifact["schema"], "personal-os.learning-prep.v1")
        self.assertTrue(artifact["checksum"])
        self.assertEqual(len(artifact["scheduled_blocks"]), 1)
        self.assertEqual(artifact["resource_refs"], ["cairn:course:STAT1000J:notes"])
        self.assertEqual(
            artifact["project_ref"],
            {"kind": "learning_project", "id": "lp_course"},
        )
        self.assertEqual(
            receipt["project_ref"],
            {"kind": "learning_project", "id": "lp_course"},
        )

        receipt_path = loop / "receipts" / f"{receipt['receipt_id']}.json"
        receipt["accepted_status"] = "Accepted"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with patch.dict(os.environ, {"UNIVERSITY_OS_DATA": str(self.uos)}):
            effectuator.tick()
        preserved = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(preserved["accepted_status"], "Accepted")

        self.store.rollback(record["snapshot_id"], actor="human")
        with patch.dict(os.environ, {"UNIVERSITY_OS_DATA": str(self.uos)}):
            effectuator.tick()
        stale_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertTrue(stale_receipt["stale"])
        self.assertEqual(stale_receipt["stale_reason"], "ledger_rollback_or_task_removed")
        stale_artifact = json.loads(
            (loop / "artifacts" / f"{artifact['artifact_id']}.json").read_text(encoding="utf-8")
        )
        self.assertTrue(stale_artifact["stale"])
        rolled_back = json.loads((loop / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(rolled_back["counts"]["tasks"], 0)
        self.assertEqual(rolled_back["counts"]["blocks"], 0)


if __name__ == "__main__":
    unittest.main()

