import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod
from schedule_agents.workspace_commands import (
    COMMAND_SCHEMA,
    RECEIPT_ACCEPT_SCHEMA,
    consume_workspace_commands,
)


class WorkspaceCommandConsumerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = store_mod.ScheduleLoopStore(self.root / "ledger")
        self.inbox = self.root / "inbox"
        self.inbox.mkdir()
        self.store.create_task({
            "task_id": "task_workspace01",
            "title": "Command target",
            "source_ref": {"source_id": "test"},
            "project_ref": {"kind": "research_project", "id": "rproj_1"},
            "task_status": "planned",
            "verification_status": "unverified",
            "acceptance_status": "pending",
        })
        receipt_dir = self.root / "research_loop" / "receipts"
        receipt_dir.mkdir(parents=True)
        (receipt_dir / "rcpt_verified01.json").write_text(json.dumps({
            "receipt_id": "rcpt_verified01",
            "task_id": "task_workspace01",
            "execution_status": "Succeeded",
            "verification_status": "Verified",
            "accepted_status": "Pending",
            "stale": False,
        }), encoding="utf-8")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _write(self, name, payload):
        (self.inbox / name).write_text(json.dumps(payload), encoding="utf-8")

    def test_relay_applies_task_command_and_explicit_receipt_acceptance(self):
        self._write("command-1.json", {
            "schema": COMMAND_SCHEMA,
            "command_id": "cmd_ready_1",
            "task_id": "task_workspace01",
            "command": "mark_ready",
            "expected_revision": 0,
            "note": "reviewed",
        })
        self._write("receipt-1.json", {
            "schema": RECEIPT_ACCEPT_SCHEMA,
            "task_id": "task_workspace01",
            "receipt_id": "rcpt_verified01",
        })
        processed = consume_workspace_commands(self.store, self.inbox, receipt_roots=[self.root])
        self.assertEqual(processed, 2)
        task = self.store.get_task("task_workspace01")
        self.assertEqual(task["task_status"], "ready")
        self.assertEqual(task["acceptance_status"], "pending")
        self.assertEqual(self.store.revision(), 1)
        receipt = json.loads(
            (self.root / "research_loop" / "receipts" / "rcpt_verified01.json").read_text("utf-8")
        )
        self.assertEqual(receipt["accepted_status"], "Accepted")
        self.assertEqual(receipt["accepted_by"], "user")
        self.assertEqual(list(self.inbox.glob("*.json")), [])

    def test_stale_command_and_wrong_task_receipt_are_retained_as_rejected(self):
        self._write("command-stale.json", {
            "schema": COMMAND_SCHEMA,
            "command_id": "cmd_stale_2",
            "task_id": "task_workspace01",
            "command": "mark_ready",
            "expected_revision": 99,
        })
        self._write("receipt-wrong.json", {
            "schema": RECEIPT_ACCEPT_SCHEMA,
            "task_id": "task_other01",
            "receipt_id": "rcpt_verified01",
        })
        self.assertEqual(
            consume_workspace_commands(self.store, self.inbox, receipt_roots=[self.root]),
            0,
        )
        self.assertEqual(self.store.get_task("task_workspace01")["task_status"], "planned")
        self.assertEqual(self.store.revision(), 0)
        self.assertTrue((self.inbox / "command-stale.rejected.json").exists())
        self.assertTrue((self.inbox / "receipt-wrong.rejected.json").exists())
        receipt = json.loads(
            (self.root / "research_loop" / "receipts" / "rcpt_verified01.json").read_text("utf-8")
        )
        self.assertEqual(receipt["accepted_status"], "Pending")

    def test_learning_preparation_receipt_requires_explicit_acceptance(self):
        learning_task = self.store.create_task({
            "task_id": "task_learning99",
            "title": "Review hypothesis tests",
            "source_ref": {"source_id": "learning:test"},
            "project_ref": {"kind": "learning_project", "id": "lp_course"},
            "task_kind": "learning",
            "task_status": "waiting_review",
            "verification_status": "unverified",
            "acceptance_status": "pending",
        })
        receipt_dir = self.root / "learning_loop" / "receipts"
        receipt_dir.mkdir(parents=True)
        receipt_id = "rcpt_learning_0123456789abcdef"
        receipt_path = receipt_dir / f"{receipt_id}.json"
        receipt_path.write_text(json.dumps({
            "receipt_id": receipt_id,
            "task_id": learning_task["task_id"],
            "task_ref": {"kind": "task", "id": learning_task["task_id"]},
            "execution_status": "Succeeded",
            "verification_status": "Verified",
            "accepted_status": "Pending",
            "stale": False,
            "artifact_refs": [{"kind": "learning_prep", "id": "learning_prep_cs_1"}],
        }), encoding="utf-8")
        self._write("receipt-learning.json", {
            "schema": RECEIPT_ACCEPT_SCHEMA,
            "task_id": learning_task["task_id"],
            "receipt_id": receipt_id,
        })
        self.assertEqual(
            consume_workspace_commands(self.store, self.inbox, receipt_roots=[self.root]),
            1,
        )
        accepted = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(accepted["accepted_status"], "Accepted")
        self.assertEqual(accepted["accepted_by"], "user")
        self.assertEqual(
            self.store.get_task(learning_task["task_id"])["acceptance_status"],
            "pending",
        )


if __name__ == "__main__":
    unittest.main()
