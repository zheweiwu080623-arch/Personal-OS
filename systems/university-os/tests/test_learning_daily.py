"""Focused tests for G1-F daily Learning interaction and state boundaries."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import LearningWorkspace  # noqa: E402
from university_os.learning_daily import LearningDailyService  # noqa: E402
from university_os.learning_portfolio import LearningPortfolio  # noqa: E402


class LearningDailyTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1e-daily-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.data)
        self.workspace.initialize()
        LearningPortfolio(self.workspace).bootstrap()
        self.daily = LearningDailyService(self.workspace)
        portfolio = LearningPortfolio(self.workspace).portfolio()
        self.engr = next(
            row for row in portfolio["courses"] if row["course_code"] == "ENGR1010J"
        )

    def test_preview_extracts_explicit_fields_without_writing(self):
        before = self.workspace.state()
        draft = self.daily.preview({
            "original_text": (
                "今天学习 Attention 40 分钟，理解了 QK 点积，"
                "但是 Softmax 数值稳定性还有问题。"
            ),
            "project_id": self.engr["project"]["id"],
            "unit_id": self.engr["project"]["current_unit"]["id"],
        })
        self.assertEqual(draft["duration_minutes"], 40)
        self.assertEqual(draft["project_id"], self.engr["project"]["id"])
        self.assertEqual(draft["activity_type"], "READ")
        self.assertEqual(draft["workflow_state"], "NEEDS_REVIEW")
        self.assertIn("QK 点积", draft["understood_topics"])
        self.assertIn("Softmax 数值稳定性", draft["unresolved_topics"])
        self.assertIn("复习", draft["proposed_next_action"])
        self.assertEqual(self.workspace.state(), before)

    def test_preview_recognizes_common_chinese_phrases_without_completing_unit(self):
        unit_id = self.engr["project"]["current_unit"]["id"]
        draft = self.daily.preview({
            "original_text": (
                "看了 Transformer 20 分钟，复习了 QK 点积，做了几道题，"
                "实现了缩放函数，调试了 dtype，试了一下小矩阵，"
                "已经能解释方差，但是还不懂数值稳定性，需要再复习。今天学完了。"
            ),
            "project_id": self.engr["project"]["id"],
            "unit_id": unit_id,
        })
        self.assertEqual(draft["duration_minutes"], 20)
        self.assertEqual(draft["activity_type"], "REVIEW")
        self.assertTrue(draft["completion_intent"])
        self.assertEqual(draft["workflow_state"], "NEEDS_REVIEW")
        self.assertTrue(draft["practice_output"])
        self.assertTrue(draft["understood_topics"])
        self.assertTrue(draft["unresolved_topics"])
        self.assertNotEqual(draft["workflow_state"], "COMPLETED")

    def test_one_confirmation_persists_activity_evidence_and_workflow(self):
        draft = self.daily.preview({
            "original_text": (
                "今天学习 Attention 40 分钟，理解了 QK 点积，"
                "但是 Softmax 数值稳定性还有问题。"
            ),
            "project_id": self.engr["project"]["id"],
            "unit_id": self.engr["project"]["current_unit"]["id"],
        })
        saved = self.daily.save({
            **draft,
            "project_id": self.engr["project"]["id"],
            "unit_id": self.engr["project"]["current_unit"]["id"],
        })
        state = self.workspace.state()
        self.assertEqual(state["activities"][0]["id"], saved["id"])
        self.assertEqual(len(state["evidence"]), 1)
        self.assertEqual(state["activities"][0]["original_text"], draft["original_text"])
        unit = next(row for row in state["units"] if row["id"] == saved["unit_id"])
        self.assertEqual(unit["workflow_state"], "NEEDS_REVIEW")
        self.assertEqual(unit["mastery"], "UNDERSTOOD")
        self.assertNotIn(unit["mastery"], {"VERIFIED", "RETAINED"})

        reopened = LearningDailyService(LearningWorkspace(self.data))
        record = reopened.update_activity(saved["id"], {
            "proposed_next_action": "先推导 softmax 数值范围，再做一次练习。",
        })
        self.assertEqual(record["original_text"], draft["original_text"])
        self.assertEqual(record["revision_history"][0]["action"], "EDIT")

    def test_undo_restores_workflow_without_deleting_evidence(self):
        target = self.engr["project"]
        unit_id = target["current_unit"]["id"]
        draft = self.daily.preview({
            "original_text": "完成了 causal mask 实现，但是长序列测试还没有通过。",
            "project_id": target["id"],
            "unit_id": unit_id,
        })
        saved = self.daily.save({**draft, "project_id": target["id"], "unit_id": unit_id})
        undone = self.daily.undo_status(saved["id"])
        state = self.workspace.state()
        unit = next(row for row in state["units"] if row["id"] == unit_id)
        self.assertEqual(undone["revision_history"][-1]["action"], "UNDO_STATUS")
        self.assertEqual(unit["status"], saved["unit_state_before"]["status"])
        self.assertEqual(unit["workflow_state"], saved["unit_state_before"]["workflow_state"])
        self.assertEqual(len(state["evidence"]), 1)

    def test_direct_workflow_markers_are_persistent_and_distinct_from_mastery(self):
        unit_id = self.engr["project"]["current_unit"]["id"]
        unit = self.daily.mark_unit_workflow(unit_id, "NEEDS_REVIEW")
        self.assertEqual(unit["workflow_state"], "NEEDS_REVIEW")
        self.assertEqual(unit["mastery"], "UNKNOWN")
        completed = self.daily.mark_unit_workflow(unit_id, "COMPLETED")
        self.assertEqual(completed["workflow_state"], "COMPLETED")
        self.assertEqual(completed["mastery"], "UNKNOWN")
        reopened = LearningWorkspace(self.data).get_project(self.engr["project"]["id"])
        persisted = next(row for row in reopened["units"] if row["id"] == unit_id)
        self.assertEqual(persisted["workflow_state"], "COMPLETED")

    def test_unmatched_capture_enters_inbox_and_can_be_classified_later(self):
        draft = self.daily.preview({
            "original_text": "今天看完了线性代数讲义，还不懂特征值。",
            "surface": "global",
        })
        self.assertEqual(draft["classification_state"], "INBOX")
        saved = self.daily.save({**draft, "surface": "global"})
        self.assertEqual(saved["classification_state"], "INBOX")
        self.assertFalse(saved["project_id"])
        self.assertFalse(saved["session_id"])
        self.assertFalse(saved["evidence_id"])
        self.assertEqual(self.workspace.home()["counts"]["inbox"], 1)

        project = self.engr["project"]
        unit_id = project["current_unit"]["id"]
        classified = self.daily.update_activity(saved["id"], {
            "project_id": project["id"],
            "unit_id": unit_id,
        })
        self.assertEqual(classified["classification_state"], "CLASSIFIED")
        self.assertTrue(classified["session_id"])
        self.assertTrue(classified["evidence_id"])
        self.assertEqual(classified["original_text"], saved["original_text"])
        self.assertEqual(self.workspace.home()["counts"]["inbox"], 0)

    def test_session_end_uses_real_timestamps_without_completing_unit(self):
        unit_id = self.engr["project"]["current_unit"]["id"]
        with mock.patch(
            "university_os.learning.now_iso",
            return_value="2026-11-20T10:00:00+00:00",
        ):
            session = self.workspace.start_session(unit_id)
        with mock.patch(
            "university_os.learning_daily.now_iso",
            return_value="2026-11-20T10:40:30+00:00",
        ):
            ended = self.daily.end_session(
                session["id"],
                note="整理了 QK 点积和缩放因子的关系。",
                self_assessment="FAMILIAR",
            )
        self.assertEqual(ended["status"], "COMPLETED")
        self.assertEqual(ended["duration_seconds"], 2430)
        self.assertEqual(ended["duration_minutes"], 40.5)
        unit = next(
            row for row in self.workspace.state()["units"] if row["id"] == unit_id
        )
        self.assertEqual(unit["workflow_state"], "IN_PROGRESS")
        self.assertNotEqual(unit["workflow_state"], "COMPLETED")
        self.assertEqual(unit["mastery"], "UNKNOWN")
        self.assertEqual(len(self.workspace.state()["evidence"]), 1)

    def test_stale_open_session_is_cancelled_without_fake_duration_or_evidence(self):
        unit_id = self.engr["project"]["current_unit"]["id"]
        with mock.patch(
            "university_os.learning.now_iso",
            return_value="2026-11-20T10:27:12+08:00",
        ):
            session = self.workspace.start_session(unit_id)
        with mock.patch(
            "university_os.learning_daily.now_iso",
            return_value="2026-11-23T21:00:00+08:00",
        ):
            ended = self.daily.end_session(session["id"])
        self.assertEqual(ended["status"], "CANCELLED")
        self.assertEqual(ended["duration_seconds"], 0)
        self.assertEqual(ended["duration_minutes"], 0)
        self.assertEqual(
            ended["interruption_reason"],
            "STALE_OPEN_SESSION_EXCEEDED_24H",
        )
        state = self.workspace.state()
        self.assertEqual(state["evidence"], [])
        self.assertEqual(state["activities"], [])
        self.assertEqual(self.workspace.home()["open_sessions"], [])
        replacement = self.workspace.start_session(unit_id)
        self.assertNotEqual(replacement["id"], session["id"])

    def test_assessment_answer_is_idempotent_and_feedback_versions_are_kept(self):
        unit_id = self.engr["project"]["current_unit"]["id"]
        session = self.workspace.start_session(unit_id)
        payload = {
            "session_id": session["id"],
            "answer": "缩放控制方差并避免 softmax 饱和。",
            "assessment_operation_id": "examiner-test-operation-1",
        }
        first = self.daily.start_assessment(payload)
        second = self.daily.start_assessment(payload)
        self.assertEqual(first["id"], second["id"])
        state = self.workspace.state()
        self.assertEqual(len(state["evidence"]), 1)
        self.assertEqual(len(state["sessions"]), 1)
        self.assertEqual(first["feedback_status"], "PENDING")

        self.daily.attach_assessment_interaction(
            first["id"],
            "lint_test_interaction",
            rubric_version="rubric.v1",
            evaluator_version="examiner.v1",
        )
        failed = self.daily.complete_assessment(
            first["id"],
            {"status": "error", "error": "Gateway unavailable"},
        )
        self.assertEqual(failed["feedback_status"], "FAILED")
        completed = self.daily.complete_assessment(
            first["id"],
            {
                "status": "ok",
                "answer": "## Examiner 反馈\n\n下一步：补方差推导。",
                "agent_runtime": "test-fixture",
            },
            rubric_version="rubric.v1",
            evaluator_version="examiner.v1",
        )
        self.assertEqual(completed["feedback_status"], "COMPLETED")
        self.assertEqual(len(completed["feedback_versions"]), 2)
        self.assertEqual(
            completed["feedback_versions"][0]["status"],
            "FAILED",
        )
        self.assertEqual(len(self.workspace.state()["evidence"]), 1)
        unit = next(
            row for row in self.workspace.state()["units"] if row["id"] == unit_id
        )
        self.assertNotEqual(unit["workflow_state"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
