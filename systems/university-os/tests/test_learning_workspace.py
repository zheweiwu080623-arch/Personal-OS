"""Focused tests for the persistent G1-A Learning Workspace domain."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import (  # noqa: E402
    LearningConflict,
    LearningPersistenceError,
    LearningValidationError,
    LearningWorkspace,
)


class LearningBase(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1a-domain-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.dir)
        self.workspace.initialize()

    def project(self):
        return self.workspace.create_project(
            title="理解注意力机制",
            objective="能够用自己的话解释 Q、K、V 与缩放点积。",
            motivation="为后续阅读 Transformer 论文建立基础。",
            resource_refs=["Attention Is All You Need"],
        )

    def unit(self, project_id, title, prerequisites=None):
        return self.workspace.add_unit(
            project_id,
            title=title,
            objective=f"完成 {title} 的练习。",
            materials=[f"{title} 材料"],
            practice=f"解释 {title}。",
            success_criteria=["写出完整解释"],
            prerequisite_unit_refs=prerequisites or [],
        )

    def record_evidence(self, unit_id, assessment="UNDERSTOOD"):
        session = self.workspace.start_session(unit_id)
        return self.workspace.save_evidence(
            session["id"],
            answer="这是用户原样保存的练习回答。",
            notes="下一次需要复习缩放因子的原因。",
            self_assessment=assessment,
        )


class TestPersistenceAndHome(LearningBase):
    def test_empty_home_is_derived_and_really_empty(self):
        home = self.workspace.home()
        self.assertEqual(home["counts"], {
            "projects": 0,
            "active_projects": 0,
            "units": 0,
            "sessions": 0,
            "evidence": 0,
            "activities": 0,
            "inbox": 0,
        })
        self.assertEqual(home["projects"], [])
        self.assertEqual(home["recently_updated"], [])

    def test_project_survives_reinstantiation(self):
        project = self.project()
        reopened = LearningWorkspace(self.dir).get_project(project["id"])
        self.assertEqual(reopened["title"], "理解注意力机制")
        self.assertEqual(reopened["resource_refs"], ["Attention Is All You Need"])
        self.assertEqual(reopened["progress"]["percent"], 0)

    def test_full_slice_survives_restart(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        second = self.unit(project["id"], "第二单元", [first["id"]])
        evidence = self.record_evidence(first["id"])

        reopened = LearningWorkspace(self.dir)
        home = reopened.home()
        detail = reopened.get_project(project["id"])
        session = reopened.get_session(evidence["session_id"])
        self.assertEqual(home["counts"]["projects"], 1)
        self.assertEqual(home["counts"]["units"], 2)
        self.assertEqual(home["counts"]["sessions"], 1)
        self.assertEqual(home["counts"]["evidence"], 1)
        self.assertEqual([unit["id"] for unit in detail["units"]], [first["id"], second["id"]])
        self.assertEqual(detail["evidence"][0]["raw_answer"], evidence["raw_answer"])
        self.assertEqual(session["status"], "COMPLETED")
        self.assertEqual(session["unit"]["id"], first["id"])

    def test_progress_is_derived_from_recorded_evidence(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        self.unit(project["id"], "第二单元", [first["id"]])
        self.assertEqual(self.workspace.get_project(project["id"])["progress"]["percent"], 0)
        self.record_evidence(first["id"])
        detail = self.workspace.get_project(project["id"])
        self.assertEqual(detail["progress"]["evidence_units"], 1)
        self.assertEqual(detail["progress"]["evidence_count"], 1)
        self.assertEqual(detail["progress"]["percent"], 50)

    def test_session_activity_is_system_observed_without_awarding_mastery(self):
        project = self.project()
        unit = self.unit(project["id"], "第一单元")
        session = self.workspace.start_session(unit["id"])
        detail = self.workspace.get_project(project["id"])
        summary = detail["state_summary"]
        self.assertEqual(summary["activity_state"], "IN_PROGRESS")
        self.assertEqual(summary["mastery_state"], "UNKNOWN")
        self.assertEqual(summary["evidence_count"], 0)
        self.assertEqual(summary["last_meaningful_activity"]["kind"], "SESSION_STARTED")
        self.assertEqual(summary["last_meaningful_activity"]["basis"], "SYSTEM_OBSERVED")
        self.assertEqual(detail["progress"]["coverage_numerator"], 0)
        self.assertTrue(detail["progress"]["not_mastery"])
        home = self.workspace.home()
        self.assertEqual([row["id"] for row in home["open_sessions"]], [session["id"]])
        self.assertEqual(home["open_sessions"][0]["unit_title"], "第一单元")
        self.workspace.end_session(session["id"], notes="只完成了一次计时。")
        ended = self.workspace.get_project(project["id"])
        self.assertEqual(ended["state_summary"]["mastery_state"], "UNKNOWN")
        self.assertEqual(ended["state_summary"]["evidence_count"], 0)
        self.assertTrue(any(
            row["kind"] == "SESSION_ENDED"
            for row in ended["timeline"]
        ))
        self.assertEqual(self.workspace.home()["open_sessions"], [])

    def test_evidence_basis_completion_conditions_and_next_action_reason_are_inspectable(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        evidence = self.record_evidence(first["id"], assessment="UNDERSTOOD")
        detail = self.workspace.get_project(project["id"])
        unit = detail["units"][0]
        self.assertEqual(unit["mastery_state"], "UNDERSTOOD")
        self.assertEqual(unit["mastery_basis"], "USER_REPORTED")
        self.assertEqual(unit["completion_proposal"], "READY_FOR_USER_CONFIRMATION")
        self.assertNotEqual(unit["workflow_state"], "COMPLETED")
        self.assertEqual(unit["evidence"][0]["basis"], "USER_REPORTED")
        self.assertTrue(any(
            row["label"].startswith("由用户确认")
            and row["satisfied"] is False
            for row in unit["completion_conditions"]
        ))
        self.assertTrue(detail["next_action"]["reason"])
        self.assertFalse(detail["next_action"]["changes_calendar"])
        self.assertIn(evidence["id"], detail["next_action"]["evidence_refs"])
        self.assertTrue(detail["state_summary"]["actual_time_minutes"] >= 0)

    def test_legacy_multiple_open_sessions_are_visible_and_same_unit_can_resume(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        second = self.unit(project["id"], "第二单元")
        third = self.unit(project["id"], "第三单元")
        first_session = self.workspace.start_session(first["id"])

        def append_legacy_open(state):
            row = next(item for item in state["units"] if item["id"] == second["id"])
            row["status"] = "STUDYING"
            row["workflow_state"] = "IN_PROGRESS"
            state["sessions"].append({
                "id": "ls_legacy_open_2",
                "schema": "uos.learning.study-session.g1a.v1",
                "project_id": project["id"],
                "unit_id": second["id"],
                "status": "OPEN",
                "started_at": "2026-11-20T10:29:11+08:00",
                "completed_at": None,
                "ended_at": None,
                "duration_minutes": None,
                "duration_seconds": None,
                "notes": "",
            })
            return state["sessions"][-1]

        self.workspace.storage.mutate(
            append_legacy_open,
            lambda row, _state: {
                "event_type": "learning.session.legacy_recovery_fixture",
                "project_id": project["id"],
                "session_id": row["id"],
            },
        )
        home = self.workspace.home()
        self.assertEqual(len(home["open_sessions"]), 2)
        resumed = self.workspace.start_session(first["id"])
        self.assertEqual(resumed["id"], first_session["id"])
        with self.assertRaises(LearningConflict):
            self.workspace.start_session(third["id"])
        self.assertEqual(len(self.workspace.home()["open_sessions"]), 2)


class TestPathAndTransitions(LearningBase):
    def test_prerequisite_blocks_second_unit_until_first_has_evidence(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        second = self.unit(project["id"], "第二单元", [first["id"]])
        with self.assertRaises(LearningConflict):
            self.workspace.start_session(second["id"])
        self.assertEqual(self.workspace.state()["sessions"], [])
        self.record_evidence(first["id"])
        started = self.workspace.start_session(second["id"])
        self.assertEqual(started["unit_id"], second["id"])
        self.assertEqual(started["status"], "OPEN")

    def test_missing_self_and_cycle_prerequisites_are_rejected_without_partial_write(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        second = self.unit(project["id"], "第二单元")

        with self.assertRaises(LearningConflict):
            self.unit(project["id"], "缺失依赖", ["lu_missing"])
        self.assertEqual(len(self.workspace.state()["units"]), 2)

        before = self.workspace.state()
        with self.assertRaises(LearningValidationError):
            self.workspace.update_unit(first["id"], {"prerequisite_unit_refs": [first["id"]]})
        self.assertEqual(self.workspace.state(), before)

        self.workspace.update_unit(first["id"], {"prerequisite_unit_refs": [second["id"]]})
        before_cycle = self.workspace.state()
        with self.assertRaises(LearningValidationError):
            self.workspace.update_unit(second["id"], {"prerequisite_unit_refs": [first["id"]]})
        self.assertEqual(self.workspace.state(), before_cycle)

    def test_reorder_requires_complete_unique_set_and_persists_positions(self):
        project = self.project()
        first = self.unit(project["id"], "第一单元")
        second = self.unit(project["id"], "第二单元")
        third = self.unit(project["id"], "第三单元")
        with self.assertRaises(LearningConflict):
            self.workspace.reorder_units(project["id"], [first["id"], second["id"]])
        with self.assertRaises(LearningValidationError):
            self.workspace.reorder_units(project["id"], [first["id"], first["id"], third["id"]])
        self.workspace.reorder_units(project["id"], [third["id"], first["id"], second["id"]])
        reopened = LearningWorkspace(self.dir).get_project(project["id"])
        self.assertEqual(
            [unit["id"] for unit in reopened["units"]],
            [third["id"], first["id"], second["id"]],
        )

    def test_invalid_state_transitions_leave_state_unchanged(self):
        project = self.project()
        unit = self.unit(project["id"], "第一单元")
        evidence = self.record_evidence(unit["id"])
        before = self.workspace.state()
        with self.assertRaises(LearningConflict):
            self.workspace.save_evidence(
                evidence["session_id"], answer="重复保存", self_assessment="READ"
            )
        self.assertEqual(self.workspace.state(), before)

        self.unit(project["id"], "尚未完成证据的第二单元")
        with self.assertRaises(LearningConflict):
            self.workspace.update_project(project["id"], {"status": "COMPLETED"})
        self.assertEqual(self.workspace.get_project(project["id"])["status"], "ACTIVE")

    def test_paused_and_completed_projects_expose_truthful_next_actions(self):
        project = self.project()
        unit = self.unit(project["id"], "唯一单元")
        self.workspace.update_project(project["id"], {"status": "PAUSED"})
        paused = self.workspace.get_project(project["id"])
        self.assertEqual(paused["next_action"]["kind"], "RESUME_PROJECT")
        with self.assertRaises(LearningConflict):
            self.workspace.start_session(unit["id"])

        self.workspace.update_project(project["id"], {"status": "ACTIVE"})
        self.record_evidence(unit["id"])
        self.workspace.update_project(project["id"], {"status": "COMPLETED"})
        completed = self.workspace.get_project(project["id"])
        self.assertEqual(completed["next_action"]["kind"], "REVIEW_PROJECT")
        before = self.workspace.state()
        with self.assertRaises(LearningConflict):
            self.unit(project["id"], "不能在已完成项目中静默追加")
        self.assertEqual(self.workspace.state(), before)

    def test_self_assessment_cannot_claim_verified_or_retained(self):
        project = self.project()
        unit = self.unit(project["id"], "第一单元")
        session = self.workspace.start_session(unit["id"])
        for invalid in ("VERIFIED", "RETAINED", "MASTERED"):
            with self.assertRaises(LearningValidationError):
                self.workspace.save_evidence(
                    session["id"], answer="回答", self_assessment=invalid
                )
        evidence = self.workspace.save_evidence(
            session["id"], answer="回答", self_assessment="UNDERSTOOD"
        )
        detail = self.workspace.get_project(project["id"])
        stored_unit = detail["units"][0]
        self.assertEqual(evidence["mastery_effect"], "UNDERSTOOD")
        self.assertEqual(stored_unit["mastery"], "UNDERSTOOD")
        self.assertNotIn(stored_unit["mastery"], {"VERIFIED", "RETAINED"})

    def test_event_append_failure_rolls_back_business_state(self):
        project = self.project()
        before = self.workspace.state()
        original_append = self.workspace.storage.events.append

        def fail_append(_record):
            raise OSError("simulated append failure")

        self.workspace.storage.events.append = fail_append
        try:
            with self.assertRaises(LearningPersistenceError):
                self.unit(project["id"], "不会留下部分状态")
        finally:
            self.workspace.storage.events.append = original_append
        self.assertEqual(self.workspace.state(), before)

    def test_events_create_an_append_only_trace(self):
        project = self.project()
        unit = self.unit(project["id"], "第一单元")
        self.record_evidence(unit["id"])
        rows = self.workspace.events(project_id=project["id"], limit=50)
        event_types = {row["event_type"] for row in rows}
        self.assertIn("learning.project.created", event_types)
        self.assertIn("learning.unit.created", event_types)
        self.assertIn("learning.session.started", event_types)
        self.assertIn("learning.evidence.recorded", event_types)
        self.assertTrue(all(row.get("event_id") for row in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)
