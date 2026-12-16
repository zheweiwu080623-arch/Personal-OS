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
from schedule_agents.handlers import TaskDispatcher, TaskHandlerRegistry
from schedule_agents.handlers.learning import LearningTaskHandler


def planning_context():
    return {
        "ok": True,
        "data": {
            "schema": "uos.learning.planning-context.v1",
            "selected_project_id": "lp_course",
            "selected_course_ref": "STAT1000J",
            "selected_course": {
                "course_ref": "STAT1000J",
                "course_name": "统计学基础",
                "project_id": "lp_course",
                "project_title": "STAT1000J · 统计学基础",
            },
            "units": [
                {
                    "unit_id": "lu_base",
                    "title": "概率与抽样",
                    "status": "PLANNED",
                    "success_criteria": ["写出一份抽样解释"],
                    "is_selected": False,
                },
                {
                    "unit_id": "lu_adv",
                    "title": "假设检验与 p 值",
                    "status": "PLANNED",
                    "success_criteria": ["解释 p 值不是效应大小", "完成两道练习"],
                    "is_selected": True,
                },
            ],
            "prerequisite_unit_refs": ["lu_base"],
            "resource_refs": ["cairn:course:STAT1000J:notes", "cairn:course:STAT1000J:lecture-5"],
            "handbooks": [],
        },
    }


class LearningHandlerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.writeback = self.root / "uos"
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            self.root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-16T04:00:00+00:00",
        )
        self.handler = LearningTaskHandler()
        self.ctx = {
            "store": self.store,
            "writeback_dir": str(self.writeback),
            "ts": "2026-12-16T04:00:00+00:00",
            "tz": "+08:00",
            "learning_reader": lambda **_kwargs: planning_context(),
        }

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def envelope(self, **payload):
        return TaskEnvelope(
            task_type="learning",
            source="cairn:workspace",
            objective=str(payload.get("goal") or "复习统计假设检验并完成练习"),
            idempotency_key=str(payload.get("key") or "learn_goal_1"),
            payload=payload,
        )

    def test_learning_goal_builds_impact_task_and_segmented_blocks_but_waits_for_approval(self):
        self.store.put_block({
            "block_id": "blk_human",
            "start_time": "2026-12-16T12:00:00+08:00",
            "end_time": "2026-12-16T13:00:00+08:00",
            "is_human_locked": True,
            "source": "human",
        })
        result = self.handler.handle(
            self.envelope(
                goal="复习 STAT1000J 的假设检验与 p 值",
                course_ref="STAT1000J",
                estimated_minutes=90,
            ),
            self.ctx,
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "MEDIUM")
        learning = record["diff"]["learning_tasks"]["added"][0]
        self.assertEqual(learning["task_kind"], "learning")
        self.assertEqual(
            learning["project_ref"],
            {"kind": "learning_project", "id": "lp_course"},
        )
        self.assertEqual(learning["task_status"], "planned")
        self.assertEqual(learning["acceptance_status"], "pending")
        self.assertFalse(result.detail["task_persisted"])
        self.assertEqual(learning["course_ref"], "STAT1000J")
        self.assertEqual(learning["prerequisites"], ["lu_base"])
        self.assertEqual(learning["estimated_minutes"], 90)
        self.assertEqual(learning["metadata"]["estimation_basis"], "explicit_user_estimate")
        self.assertEqual(result.detail["impact"]["schema"], "personal-os.learning-impact.v1")
        blocks = record["diff"]["added"]
        self.assertEqual(len(blocks), 2)
        self.assertTrue(all(block["task_id"] == learning["task_id"] for block in blocks))
        self.assertTrue(all(block["is_human_locked"] is False for block in blocks))
        self.assertTrue(all(
            block["start_time"] != "2026-12-16T12:00:00+08:00" for block in blocks
        ))
        self.assertEqual(self.store.list_tasks(), [])
        impact_file = (
            self.writeback / "learning_loop" / "impacts"
            / f"{result.changeset_ids[0]}.json"
        )
        self.assertTrue(impact_file.exists())
        self.assertEqual(json.loads(impact_file.read_text(encoding="utf-8"))["feasibility"], "NO_DEADLINE")

        self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        applied_task = self.store.get_task(learning["task_id"])
        self.assertEqual(applied_task["task_kind"], "learning")
        self.assertEqual(applied_task["verification_status"], "unverified")
        self.assertEqual(applied_task["acceptance_status"], "pending")
        self.assertEqual(len(self.store.list_blocks()), 3)

    def test_user_explicit_learning_task_is_validated_and_enters_before_block_review(self):
        envelope = self.envelope(
            goal="复习假设检验",
            key="learn_explicit_1",
            creation_mode="user_explicit",
            course_ref="STAT1000J",
            estimated_minutes=45,
            acceptance_criteria=["Explain p-value and complete one exercise"],
        )
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.ok)
        self.assertTrue(result.detail["task_persisted"])
        task = self.store.get_task(result.task_id)
        self.assertEqual(task["task_status"], "planned")
        self.assertEqual(
            task["project_ref"],
            {"kind": "learning_project", "id": "lp_course"},
        )
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertNotIn("learning_tasks", record["diff"])
        self.assertEqual(record["status"], "Applied")
        self.assertEqual(len(self.store.list_tasks()), 1)
        with patch.dict(os.environ, {"UNIVERSITY_OS_DATA": str(self.writeback)}):
            from schedule_agents.learning_loop import LearningLoopEffectuator

            effectuator = LearningLoopEffectuator(
                self.store, writeback_dir=self.writeback
            )
            self.assertEqual(effectuator.tick()["processed"], 1)
        index = json.loads(
            (self.writeback / "learning_loop" / "index.json").read_text(encoding="utf-8")
        )
        self.assertEqual(index["receipts"][0]["task_ref"], {"kind": "task", "id": task["task_id"]})
        self.assertEqual(index["receipts"][0]["accepted_status"], "Pending")
        self.assertEqual(
            index["artifacts"][0]["tasks"][0]["task_id"], task["task_id"]
        )

    def test_tight_deadline_is_high_risk_and_replay_never_duplicates(self):
        result = self.handler.handle(
            self.envelope(
                goal="STAT1000J 假设检验紧急复习",
                key="learn_tight",
                deadline="2026-12-16T12:30:00+08:00",
                estimated_minutes=120,
            ),
            self.ctx,
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertEqual(record["risk_level"], "HIGH")
        self.assertIn("deadline_infeasible", result.detail["impact"]["risk_flags"])
        checkpoints = len(self.store.list_checkpoints())
        replay = self.handler.handle(
            self.envelope(
                goal="STAT1000J 假设检验紧急复习",
                key="learn_tight",
                deadline="2026-12-16T12:30:00+08:00",
                estimated_minutes=120,
            ),
            self.ctx,
        )
        self.assertEqual(replay.changeset_ids, result.changeset_ids)
        self.assertEqual(len(self.store.list_checkpoints()), checkpoints)
        self.assertEqual(self.store.list_tasks(), [])

    def test_missing_learning_context_is_explicit_and_dispatcher_routes_learning(self):
        ctx = {
            **self.ctx,
            "learning_reader": lambda **_kwargs: {"ok": False, "error": "UOS unavailable"},
        }
        registry = TaskHandlerRegistry()
        registry.register(self.handler, ["learning"])
        result = TaskDispatcher(registry).dispatch(
            self.envelope(goal="独立学习目标", key="learn_no_context"),
            ctx,
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        self.assertIn("context_unavailable", result.detail["impact"]["risk_flags"])
        self.assertTrue(result.detail["diff"]["learning_tasks"]["added"])


if __name__ == "__main__":
    unittest.main()

