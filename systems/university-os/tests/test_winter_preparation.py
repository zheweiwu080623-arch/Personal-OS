"""Focused tests for the evidence-backed Winter Preparation learning layer."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.learning import (  # noqa: E402
    LearningConflict,
    LearningValidationError,
    LearningWorkspace,
)
from university_os.winter_preparation import WinterPreparationService  # noqa: E402


class WinterBase(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-winter-preparation-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.workspace = LearningWorkspace(self.dir)
        self.workspace.initialize()
        self.service = WinterPreparationService(self.workspace)
        self.snapshot = self.service.bootstrap()
        self.tasks = {task["task_key"]: task for task in self.snapshot["tasks"]}

    def record(
        self,
        task_key: str,
        *,
        evidence_type: str = "EXPLANATION",
        outcome: str = "SUCCESSFUL",
        scope: str = "STANDARD",
        target: int = 1,
        concepts: list[str] | None = None,
    ) -> dict:
        task = self.tasks[task_key]
        return self.service.record_evidence({
            "task_id": task["id"],
            "evidence_type": evidence_type,
            "outcome": outcome,
            "scope": scope,
            "target_level": target,
            "verification": "SELF_CHECK",
            "title": f"{task_key} evidence",
            "content": "A substantive original output saved by the learner for this task.",
            "reflection": "This reflection is intentionally separate from the raw answer.",
            "concept_ids": concepts or [task["linked_concepts"][0]["id"]],
        })

    def concept(self, snapshot: dict, key: str) -> dict:
        return next(item for item in snapshot["concepts"] if item["concept_key"] == key)

    def complete_m1(self) -> dict:
        task = self.tasks["M1"]
        self.service.update_task({"task_id": task["id"], "workflow_state": "IN_PROGRESS"})
        self.record("M1", evidence_type="EXPLANATION", target=1)
        return self.service.update_task({"task_id": task["id"], "workflow_state": "COMPLETED"})


class TestBootstrapAndCatalog(WinterBase):
    def test_uninitialized_snapshot_has_no_fake_state(self):
        with tempfile.TemporaryDirectory(prefix="uos-winter-empty-") as raw:
            workspace = LearningWorkspace(pathlib.Path(raw))
            workspace.initialize()
            before = WinterPreparationService(workspace).snapshot()
            self.assertFalse(before["initialized"])
            self.assertEqual(before["preview"]["weeks"], 6)
            self.assertEqual(workspace.home()["counts"]["evidence"], 0)

    def test_bootstrap_is_idempotent_and_does_not_create_evidence(self):
        again = self.service.bootstrap()
        self.assertEqual(again["project"]["id"], self.snapshot["project"]["id"])
        self.assertEqual(len(again["tasks"]), 43)
        self.assertEqual(len(again["resources"]), 9)
        self.assertEqual(len(again["concepts"]), 45)
        self.assertEqual(again["progress"]["evidence_recorded"], 0)
        self.assertEqual(again["progress"]["completed_required"], 0)
        self.assertEqual(again["progress"]["mastery_distribution"], {
            "L0": 45, "L1": 0, "L2": 0, "L3": 0,
        })
        self.assertEqual(again["progress"]["in_progress_required"], 0)
        self.assertEqual(again["progress"]["needs_review_required"], 0)
        self.assertEqual(again["progress"]["task_completion_requires_successful_evidence"], True)
        self.assertEqual(again["available_now"], ["M1", "C1", "L2"])

    def test_curriculum_scope_workload_and_tracks(self):
        self.assertEqual(len(self.snapshot["tracks"]), 4)
        self.assertTrue(all(track["id"] != "integration_project" for track in self.snapshot["tracks"]))
        self.assertEqual(self.snapshot["plan"]["weeks"], 6)
        self.assertEqual(self.snapshot["plan"]["weekly_target_minutes"], [480, 600])
        self.assertEqual(self.snapshot["plan"]["scope"], "WINTER_PREPARATION_ONLY")
        self.assertIs(self.snapshot["plan"]["spring_timetable_created"], False)
        required = [task for task in self.snapshot["tasks"] if not task["optional"]]
        optional = [task for task in self.snapshot["tasks"] if task["optional"]]
        self.assertEqual(len(required), 41)
        self.assertEqual(len(optional), 2)
        self.assertEqual(sum(task["estimated_minutes"] for task in required), 3255)
        self.assertEqual(sum(task["estimated_minutes"] for task in optional), 135)
        self.assertTrue(all(60 <= task["estimated_minutes"] <= 180 for task in self.snapshot["tasks"]))
        self.assertEqual([week["planned_minutes"] for week in self.snapshot["journey"]], [570, 570, 540, 540, 555, 480])
        self.assertTrue(all(480 <= week["planned_minutes"] <= 600 for week in self.snapshot["journey"]))
        self.assertEqual(self.snapshot["integration_project"]["task_keys"], ["P1", "P2", "P3"])

    def test_task_detail_contract_has_all_required_sections(self):
        task = self.tasks["M8"]
        for field in (
            "objective", "why_matters", "prerequisite_concepts", "resources",
            "steps", "required_exercises", "expected_output", "acceptance_criteria",
            "linked_concepts", "related_tasks", "evidence",
        ):
            self.assertIn(field, task)
        self.assertEqual(task["derived_status"], "BLOCKED")
        self.assertIn("M5", task["blocked_by_task_keys"])
        self.assertEqual(task["steps"][0][:4], "Read")
        self.assertGreaterEqual(len(task["steps"]), 3)
        self.assertGreaterEqual(len(task["required_exercises"]), 2)
        self.assertGreaterEqual(len(task["acceptance_criteria"]), 3)
        self.assertTrue(any(item["concept_key"] == "mathematical_induction" for item in task["linked_concepts"]))

    def test_single_original_pdf_with_multiple_verified_ranges(self):
        original = [
            resource for resource in self.snapshot["resources"]
            if resource["file_name"] == "FA26_MATH1860J_Week13_all_lecture_slides.pdf"
        ]
        self.assertEqual(len(original), 1)
        resource = original[0]
        self.assertEqual(resource["origin"], "ORIGINAL_MATERIAL")
        self.assertEqual(resource["status"], "AVAILABLE")
        self.assertEqual(resource["size_bytes"], 7378583)
        self.assertEqual(
            resource["sha256"],
            "2CC84444C80284E8D2F88D8405B77F9240A945435BF81E1AB224465B369C78C4",
        )
        labels = [binding["location"]["label"] for binding in resource["bindings"]]
        self.assertTrue(any("25–63" in label for label in labels))
        self.assertTrue(any("64–73" in label for label in labels))
        self.assertTrue(any("346–362" in label for label in labels))
        self.assertEqual(len({binding["task_keys"] and tuple(binding["task_keys"]) for binding in resource["bindings"]}), len(resource["bindings"]))

    def test_official_descriptions_and_pending_materials_are_distinct(self):
        official = [item for item in self.snapshot["resources"] if item["origin"] == "OFFICIAL_SOURCE"]
        pending = [item for item in self.snapshot["resources"] if item["status"] == "PENDING"]
        self.assertEqual(len(official), 4)
        self.assertEqual(len(pending), 4)
        self.assertTrue(all(item["source_url"].startswith("https://gc.sjtu.edu.cn/") for item in official))
        self.assertTrue(all(item["source_url"] == "" for item in pending))
        self.assertTrue(all(item["origin"] == "PENDING_OFFICIAL_MATERIAL" for item in pending))
        self.assertTrue(all(item["notes_origin"] == "GENERATED_ANNOTATION" for item in self.snapshot["resources"]))


class TestWorkflowAndEvidence(WinterBase):
    def test_start_respects_prerequisites_and_does_not_auto_complete(self):
        m2 = self.tasks["M2"]
        with self.assertRaises(LearningConflict):
            self.service.update_task({"task_id": m2["id"], "workflow_state": "IN_PROGRESS"})
        m1 = self.tasks["M1"]
        started = self.service.update_task({"task_id": m1["id"], "workflow_state": "IN_PROGRESS"})
        self.assertEqual(next(t for t in started["tasks"] if t["task_key"] == "M1")["derived_status"], "IN_PROGRESS")
        self.assertEqual(started["progress"]["completed_required"], 0)
        with self.assertRaises(LearningConflict):
            self.service.update_task({"task_id": m1["id"], "workflow_state": "COMPLETED"})

    def test_evidence_required_before_completion_and_completion_is_persistent(self):
        self.service.update_task({"task_id": self.tasks["M1"]["id"], "workflow_state": "IN_PROGRESS"})
        with self.assertRaises(LearningConflict):
            self.service.update_task({"task_id": self.tasks["M1"]["id"], "workflow_state": "COMPLETED"})
        recorded = self.record("M1")
        m1_after_evidence = next(t for t in recorded["tasks"] if t["task_key"] == "M1")
        self.assertEqual(m1_after_evidence["derived_status"], "IN_PROGRESS")
        self.assertEqual(recorded["progress"]["completed_required"], 0)
        completed = self.service.update_task({"task_id": self.tasks["M1"]["id"], "workflow_state": "COMPLETED"})
        self.assertEqual(completed["progress"]["completed_required"], 1)
        self.assertEqual(completed["progress"]["completed_required_minutes"], 75)
        self.assertEqual(
            next(t for t in completed["tasks"] if t["task_key"] == "M1")["derived_status"],
            "COMPLETED",
        )
        reopened = LearningWorkspace(self.dir)
        home = reopened.home()
        self.assertEqual(home["counts"]["projects"], 1)
        self.assertEqual(home["counts"]["units"], 43)
        self.assertEqual(home["counts"]["sessions"], 1)
        self.assertEqual(home["counts"]["evidence"], 1)
        project = reopened.get_project(self.snapshot["project"]["id"])
        self.assertEqual(project["units"][0]["workflow_state"], "COMPLETED")
        self.assertEqual(project["evidence"][0]["source"], "WINTER_EVIDENCE_CAPTURE")
        self.assertEqual(project["sessions"][0]["duration_seconds"], 0)

    def test_needs_rework_flags_but_never_upgrades(self):
        target = self.tasks["M1"]["linked_concepts"][0]
        after = self.record(
            "M1", evidence_type="EXERCISE", outcome="NEEDS_REWORK", target=2,
            concepts=[target["id"]],
        )
        concept = self.concept(after, target["concept_key"])
        other = self.concept(after, self.tasks["M1"]["linked_concepts"][1]["concept_key"])
        self.assertEqual(concept["mastery_level"], 0)
        self.assertTrue(concept["needs_review"])
        self.assertIn("reflection", concept["last_review_note"])
        self.assertEqual(concept["supporting_evidence_ids"], [after["last_action"]["evidence_id"]])
        self.assertEqual(concept["mastery_history"], [])
        self.assertEqual(other["mastery_level"], 0)
        task = next(t for t in after["tasks"] if t["task_key"] == "M1")
        self.assertEqual(task["derived_status"], "NEEDS_REVIEW")
        self.assertEqual(task["successful_evidence_count"], 0)
        self.assertIn("M1", after["evidence_missing"])

    def test_successful_evidence_only_upgrades_explicitly_selected_concepts(self):
        concepts = self.tasks["M1"]["linked_concepts"]
        after = self.record(
            "M1", evidence_type="EXERCISE", outcome="SUCCESSFUL", scope="STANDARD",
            target=2, concepts=[concepts[0]["id"]],
        )
        first = self.concept(after, concepts[0]["concept_key"])
        second = self.concept(after, concepts[1]["concept_key"])
        self.assertEqual(first["mastery_level"], 2)
        self.assertFalse(first["needs_review"])
        self.assertEqual(first["mastery_history"][-1]["from"], 0)
        self.assertEqual(first["mastery_history"][-1]["to"], 2)
        self.assertEqual(first["mastery_history"][-1]["basis"], "USER_REPORTED_EVIDENCE")
        self.assertEqual(second["mastery_level"], 0)
        self.assertEqual(after["progress"]["mastery_distribution"], {
            "L0": 44, "L1": 0, "L2": 1, "L3": 0,
        })
        # Finishing the task does not touch the untouched linked concept.
        completed = self.service.update_task({
            "task_id": self.tasks["M1"]["id"], "workflow_state": "COMPLETED",
        })
        self.assertEqual(self.concept(completed, second["concept_key"])["mastery_level"], 0)
        self.assertEqual(self.concept(completed, first["concept_key"])["mastery_level"], 2)

    def test_mastery_level_requires_matching_evidence_type_and_transfer_scope(self):
        concept_id = self.tasks["M1"]["linked_concepts"][0]["id"]
        with self.assertRaises(LearningValidationError):
            self.record(
                "M1", evidence_type="EXPLANATION", outcome="SUCCESSFUL",
                scope="STANDARD", target=2, concepts=[concept_id],
            )
        with self.assertRaises(LearningValidationError):
            self.record(
                "M1", evidence_type="EXERCISE", outcome="SUCCESSFUL",
                scope="STANDARD", target=3, concepts=[concept_id],
            )
        self.assertEqual(self.service.snapshot()["progress"]["evidence_recorded"], 0)
        after = self.record(
            "M1", evidence_type="EXERCISE", outcome="SUCCESSFUL",
            scope="UNFAMILIAR", target=3, concepts=[concept_id],
        )
        self.assertEqual(self.concept(after, "logic_connectives")["mastery_level"], 3)
        self.assertEqual(after["progress"]["mastery_distribution"]["L3"], 1)

    def test_evidence_must_target_a_concept_linked_to_the_task(self):
        with self.assertRaises(LearningValidationError):
            self.record(
                "M1", evidence_type="EXPLANATION", outcome="SUCCESSFUL", target=1,
                concepts=[self.tasks["C1"]["linked_concepts"][0]["id"]],
            )
        with self.assertRaises(LearningValidationError):
            self.service.record_evidence({
                "task_id": self.tasks["M1"]["id"],
                "evidence_type": "EXPLANATION", "outcome": "SUCCESSFUL",
                "scope": "STANDARD", "target_level": 1,
                "concept_ids": [self.tasks["M1"]["linked_concepts"][0]["id"]],
                "content": "short",
            })

    def test_generic_workflow_mutation_cannot_bypass_winter_completion_rule(self):
        unit = self.tasks["M1"]
        before = self.workspace.storage.load()

        def force(state):
            target = next(item for item in state["units"] if item["id"] == unit["id"])
            target["workflow_state"] = "COMPLETED"
            target["status"] = "PRACTICING"
            return target

        with self.assertRaises(LearningValidationError):
            self.workspace.storage.mutate(force, lambda *_args: None)
        after = self.workspace.storage.load()
        self.assertEqual(after["units"], before["units"])

    def test_track_reorder_persists_and_rejects_dependency_violation(self):
        math = sorted(
            [task for task in self.snapshot["tasks"] if task["track_id"] == "mathematical_foundations" and not task["optional"]],
            key=lambda task: task["order"],
        )
        ids = [task["id"] for task in math]
        # M2 and M3 are siblings after M1, so swapping them is valid.
        valid = [ids[0], ids[2], ids[1], *ids[3:]]
        reordered = self.service.reorder_tasks({
            "track_id": "mathematical_foundations", "ordered_task_ids": valid,
        })
        keys = [
            task["task_key"] for task in sorted(
                [task for task in reordered["tasks"] if task["track_id"] == "mathematical_foundations" and not task["optional"]],
                key=lambda task: task["order"],
            )
        ]
        self.assertEqual(keys[:3], ["M1", "M3", "M2"])
        reopened = WinterPreparationService(LearningWorkspace(self.dir)).snapshot()
        reopened_m2 = next(task for task in reopened["tasks"] if task["task_key"] == "M2")
        self.assertEqual(reopened_m2["order"], 2)
        # M2 cannot move ahead of its prerequisite M1.
        invalid = [ids[1], ids[0], ids[2], *ids[3:]]
        with self.assertRaises(LearningConflict):
            self.service.reorder_tasks({
                "track_id": "mathematical_foundations", "ordered_task_ids": invalid,
            })
        self.assertEqual(self.service.snapshot()["tasks"][1]["task_key"], "M3")

    def test_event_log_uses_existing_learning_workspace_jsonl(self):
        self.service.update_task({"task_id": self.tasks["M1"]["id"], "workflow_state": "IN_PROGRESS"})
        self.record("M1")
        self.service.update_task({"task_id": self.tasks["M1"]["id"], "workflow_state": "COMPLETED"})
        rows = self.workspace.storage.events.tail(20)
        types = [row["event_type"] for row in rows]
        self.assertIn("learning.winter.bootstrapped", types)
        self.assertIn("learning.winter.task_workflow.updated", types)
        self.assertIn("learning.winter.evidence.recorded", types)
        self.assertFalse((self.dir / "store" / "winter_preparation.json").exists())
        self.assertTrue((self.dir / "store" / "learning_workspace.json").exists())

    def test_invalid_write_rolls_back_both_state_and_event(self):
        before_state = self.workspace.storage.load()
        before_events = len(self.workspace.storage.events.tail(500))
        with self.assertRaises(LearningValidationError):
            self.record(
                "M1", evidence_type="EXPLANATION", outcome="SUCCESSFUL", target=2,
            )
        after_state = self.workspace.storage.load()
        self.assertEqual(after_state, before_state)
        self.assertEqual(len(self.workspace.storage.events.tail(500)), before_events)


class TestCliBridge(WinterBase):
    def test_fixed_bridge_actions_round_trip_json(self):
        root = config.ROOT
        request = {"action": "winter_snapshot", "payload": {}}
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(root / "run.py"),
             "--data-dir", str(self.dir), "learning", "api", "--stdin"],
            input=json.dumps(request), text=True, encoding="utf-8",
            capture_output=True, cwd=str(root), timeout=30, check=True,
        )
        envelope = json.loads(completed.stdout)
        self.assertEqual(envelope["schema"], "uos.learning.bridge.v1")
        self.assertTrue(envelope["ok"])
        self.assertEqual(envelope["action"], "winter_snapshot")
        self.assertEqual(len(envelope["data"]["tasks"]), 43)
        task = envelope["data"]["tasks"][0]
        update = subprocess.run(
            [sys.executable, "-X", "utf8", str(root / "run.py"),
             "--data-dir", str(self.dir), "learning", "api", "--stdin"],
            input=json.dumps({
                "action": "winter_update_task",
                "payload": {"task_id": task["id"], "workflow_state": "IN_PROGRESS"},
            }),
            text=True, encoding="utf-8", capture_output=True, cwd=str(root),
            timeout=30, check=True,
        )
        updated = json.loads(update.stdout)
        self.assertTrue(updated["ok"])
        self.assertEqual(updated["data"]["tasks"][0]["derived_status"], "IN_PROGRESS")


if __name__ == "__main__":
    unittest.main()
