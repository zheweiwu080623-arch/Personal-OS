import json
import unittest
from pathlib import Path

from jsonschema import Draft7Validator


SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"


def validate(name, payload):
    schema = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    Draft7Validator(schema).validate(payload)


class WorkbenchContractTests(unittest.TestCase):
    def test_project_task_intent_context_and_command_validate(self):
        project_ref = {"kind": "research_project", "id": "rproj_1"}
        validate("project.v1.schema.json", {
            "schema": "personal-os.project.v1",
            "ref": project_ref,
            "domain": "research",
            "title": "Memory research",
            "status": "active",
            "source": "university-os.research",
            "boundary": "real_untested",
        })
        validate("task.v1.schema.json", {
            "schema": "personal-os.task.v1",
            "task_id": "task_12345678",
            "ref": {"kind": "task", "id": "task_12345678"},
            "project_ref": project_ref,
            "domain": "research",
            "task_kind": "literature",
            "title": "Read one paper",
            "task_status": "waiting_review",
            "acceptance_status": "pending",
            "dependencies": [],
            "acceptance_criteria": ["Notes cite a page"],
        })
        validate("task-intent.v1.schema.json", {
            "schema": "personal-os.task-intent.v1",
            "intent_id": "intent_12345678",
            "task_type": "research",
            "source": "agent",
            "objective": "Decide the next literature task",
            "context_refs": [project_ref],
            "constraints": [],
            "idempotency_key": "intent-key-1",
            "payload": {},
            "status": "queued",
        })
        validate("workspace-context.v2.schema.json", {
            "schema": "personal-os.workspace-context.v2",
            "domain": "learning",
            "project_ref": project_ref,
            "task_ref": {"kind": "task", "id": "task_12345678"},
            "view": "task-workbench",
            "filters": {"domain": ["learning"], "task_status": ["ready"]},
            "side_panel": {"type": "workflow", "selected_run_ref": None},
        })
        validate("workspace-command.v1.schema.json", {
            "schema": "personal-os.workspace-command.v1",
            "task_id": "task_12345678",
            "command": "mark_ready",
            "expected_revision": 42,
            "idempotency_key": "task-ready-1",
        })

    def test_ids_and_intent_do_not_smuggle_formal_task_fields(self):
        intent = {
            "schema": "personal-os.task-intent.v1",
            "task_type": "research",
            "source": "agent",
            "objective": "Proposal only",
            "context_refs": [],
            "constraints": [],
            "idempotency_key": "proposal-key",
            "payload": {},
            "task_id": "task_12345678",
        }
        with self.assertRaises(Exception):
            validate("task-intent.v1.schema.json", intent)
        with self.assertRaises(Exception):
            validate("task.v1.schema.json", {
                "schema": "personal-os.task.v1",
                "task_id": "intent_12345678",
                "project_ref": {"kind": "project", "id": "legacy"},
                "domain": "research",
                "task_kind": "literature",
                "title": "Invalid",
                "task_status": "planned",
                "acceptance_status": "pending",
            })

    def test_workflow_axes_are_independent_and_legacy_trace_remains_unlinked(self):
        run = {
            "schema": "personal-os.workflow-run.v2",
            "run_id": "it_workflow_1",
            "domain": "research",
            "task_type": "research",
            "project_ref": {"kind": "research_project", "id": "rproj_1"},
            "task_ref": None,
            "run_status": "succeeded",
            "verification_status": "unverified",
            "acceptance_status": "pending",
            "link_state": "unlinked",
            "steps": [],
        }
        validate("workflow-run.v2.schema.json", run)
        validate("workflow-run.v2.schema.json", {
            **run,
            "task_ref": {"kind": "task", "id": "task_12345678"},
            "run_status": "failed",
            "verification_status": "verified",
            "acceptance_status": "accepted",
            "link_state": "linked",
        })
        with self.assertRaises(Exception):
            validate("workflow-run.v2.schema.json", {**run, "run_status": "verified"})
        validate("workflow-run.v1.schema.json", {
            "schema": "personal-os.workflow-run.v1",
            "run_id": "it_legacy_1",
            "domain": "research",
            "task_type": "research",
            "status": "verified",
            "steps": [],
        })


if __name__ == "__main__":
    unittest.main()
