import json
import pathlib
import sys
import tempfile
import unittest
from itertools import count
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod

from schedule_agents.envelope import TaskEnvelope
from schedule_agents.handlers.research_decision import ResearchDecisionHandler
from schedule_agents.research_loop import ResearchLoopEffectuator


def decision_envelope(key="rd_test_1", kind="decision"):
    return TaskEnvelope(
        task_type="research_decision",
        source="cairn:workspace",
        objective="Record human-reviewed fixture comparison",
        idempotency_key=key,
        payload={
            "kind": kind,
            "project_id": "rproj_test",
            "evidence_run_ids": ["rrun_fixture_1"],
            "evidence_refs": [{
                "kind": "research_run",
                "run_id": "rrun_fixture_1",
                "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
            }],
            "evidence_scope": "TEST_ONLY_SYNTHETIC_FIXTURE",
            "reason": "Human reviewed this only as non-production fixture evidence.",
            "title": "Fixture comparison memo" if kind == "memo" else "Fixture decision",
            "decision": "ACCEPTED",
            "memo_type": "RESEARCH_DECISION_BRIEF",
            "decision_brief": {"recommendation": "Do not treat fixture results as production evidence."},
        },
    )


class ResearchDecisionHandlerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            self.root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-16T03:00:00+00:00",
        )
        self.handler = ResearchDecisionHandler()

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_decision_proposal_is_held_at_medium_risk_and_replay_is_idempotent(self):
        first = self.handler.handle(decision_envelope(), {"store": self.store})
        self.assertTrue(first.ok)
        self.assertTrue(first.held)
        self.assertEqual(len(first.changeset_ids), 1)
        record = self.store.get_changeset(first.changeset_ids[0])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "MEDIUM")
        self.assertEqual(
            record["diff"]["research_decisions"]["added"][0]["evidence_run_ids"],
            ["rrun_fixture_1"],
        )
        self.assertEqual(self.store.list_research_records(), [])
        second = self.handler.handle(decision_envelope(), {"store": self.store})
        self.assertEqual(second.changeset_ids, first.changeset_ids)
        self.assertEqual(len(self.store.list_checkpoints()), 1)
        self.store.apply_changeset(first.changeset_ids[0], decided_by="human")
        self.assertEqual(len(self.store.list_research_records("decision")), 1)

    def test_memo_effectuator_writes_verified_receipt_once_and_retries_failures(self):
        result = self.handler.handle(
            decision_envelope("rd_memo_1", kind="memo"), {"store": self.store}
        )
        self.assertTrue(result.held)
        self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        calls = []
        outcomes = [
            {"ok": False, "error": "temporary UOS unavailable"},
            {"ok": True, "data": {"id": "rmemo_uos_1"}},
        ]

        def runner(action, payload):
            calls.append((action, payload))
            return outcomes[min(len(calls) - 1, len(outcomes) - 1)]

        effectuator = ResearchLoopEffectuator(
            self.store,
            writeback_dir=self.root / "writeback",
            uos_data_dir=str(self.root / "uos"),
            runner=runner,
        )
        first = effectuator.tick()
        self.assertEqual(first["failed"], 1)
        receipts = list((self.root / "uos" / "research_loop" / "receipts").glob("*.json"))
        self.assertEqual(len(receipts), 1)
        failed = json.loads(receipts[0].read_text(encoding="utf-8"))
        self.assertEqual(failed["execution_status"], "Failed")
        self.assertEqual(failed["verification_status"], "Unverified")
        self.assertTrue(failed["retryable"])
        self.assertEqual(failed["action"], "generate_research_memo")

        second = effectuator.tick()
        self.assertEqual(second["processed"], 1)
        receipt = json.loads(receipts[0].read_text(encoding="utf-8"))
        self.assertEqual(receipt["execution_status"], "Succeeded")
        self.assertEqual(receipt["verification_status"], "Verified")
        self.assertEqual(receipt["accepted_status"], "Pending")
        self.assertEqual(receipt["artifact_refs"][0]["id"], "rmemo_uos_1")
        self.assertEqual(calls[-1][1]["evidence_run_ids"], ["rrun_fixture_1"])
        self.assertEqual(calls[-1][1]["evidence_scope"], "TEST_ONLY_SYNTHETIC_FIXTURE")
        self.assertTrue(calls[-1][1]["idempotency_key"].startswith("ledger:"))
        count_before = len(calls)
        effectuator.tick()
        self.assertEqual(len(calls), count_before)

    def test_effectuator_default_uos_command_passes_explicit_data_dir(self):
        effectuator = ResearchLoopEffectuator(
            self.store,
            writeback_dir=self.root / "writeback",
            uos_data_dir=str(self.root / "explicit-uos"),
        )
        with patch(
            "schedule_agents.research_loop.subprocess.run",
            return_value=SimpleNamespace(stdout='{"ok": true, "data": {"id": "rmemo_1"}}'),
        ) as mocked:
            result = effectuator._run_uos("generate_research_memo", {"project_id": "rproj_test"})
        self.assertTrue(result["ok"])
        argv = mocked.call_args.args[0]
        data_index = argv.index("--data-dir")
        self.assertEqual(argv[data_index + 1], str(self.root / "explicit-uos"))
        self.assertLess(data_index, argv.index("research"))

    def test_bound_research_task_is_carried_into_approval_and_receipt(self):
        task = self.store.create_task({
            "task_id": "task_research01",
            "title": "Write the decision memo",
            "source_ref": {"source_id": "research:bound"},
            "project_ref": {"kind": "research_project", "id": "rproj_test"},
            "task_kind": "memo",
            "task_status": "waiting_review",
            "acceptance_status": "pending",
        })
        envelope = decision_envelope("rd_bound_1", kind="memo")
        envelope.payload["task_id"] = task["task_id"]
        result = self.handler.handle(envelope, {"store": self.store})
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        self.assertEqual(result.task_id, task["task_id"])
        self.assertTrue(result.detail["task_persisted"])
        record = self.store.get_changeset(result.changeset_ids[0])
        memo = record["diff"]["research_memos"]["added"][0]
        self.assertEqual(memo["task_id"], task["task_id"])
        self.assertEqual(memo["task_ref"], {"kind": "task", "id": task["task_id"]})
        self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        effectuator = ResearchLoopEffectuator(
            self.store,
            writeback_dir=self.root / "writeback",
            uos_data_dir=str(self.root / "uos"),
            runner=lambda _action, _payload: {"ok": True, "data": {"id": "rmemo_bound_1"}},
        )
        effectuator.tick()
        receipt_file = next((self.root / "uos" / "research_loop" / "receipts").glob("*.json"))
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
        self.assertEqual(receipt["task_id"], task["task_id"])
        self.assertEqual(receipt["task_ref"], {"kind": "task", "id": task["task_id"]})
        self.assertEqual(receipt["accepted_status"], "Pending")

    def test_bound_research_task_must_belong_to_the_same_project(self):
        self.store.create_task({
            "task_id": "task_research02",
            "title": "Other project task",
            "source_ref": {"source_id": "research:other"},
            "project_ref": {"kind": "research_project", "id": "rproj_other"},
        })
        envelope = decision_envelope("rd_wrong_project")
        envelope.payload["task_id"] = "task_research02"
        result = self.handler.handle(envelope, {"store": self.store})
        self.assertFalse(result.ok)
        self.assertIn("in this project", result.reason)
        self.assertEqual(self.store.list_changesets(), [])


if __name__ == "__main__":
    unittest.main()

