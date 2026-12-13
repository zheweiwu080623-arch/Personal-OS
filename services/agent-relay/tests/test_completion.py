import json
import pathlib
import sys
import tempfile
import unittest
from itertools import count

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod

from schedule_agents.completion import (
    complete_task,
    consume_completions,
    future_blocks,
    intents_from_uos_planning,
    postpone_task,
)
from schedule_agents.providers import FakeProvider, ProviderRouter


FIXED_NOW = "2026-12-12T10:00:00+00:00"
FUTURE_START = "2027-01-10T09:00:00+08:00"
FUTURE_END = "2027-01-10T10:00:00+08:00"


def build_store(root):
    counter = count()
    return store_mod.ScheduleLoopStore(
        root,
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
        now=lambda: FIXED_NOW,
    )


def critic_router():
    provider = FakeProvider(
        {
            "Compare the planned": (
                '{"verdict":"Drifted","candidate_preferences":'
                '[{"rule":"evening deep study overruns","confidence":0.7,'
                '"evidence_refs":["evt_1"]}]}'
            )
        }
    )
    return ProviderRouter(
        {"fake": provider},
        {"ingest": "fake", "planner": "fake", "critic": "fake"},
    )


def seed_task_and_block(store, *, locked=False):
    store.create_task(
        {
            "task_id": "task_complete_me",
            "title": "机器学习作业",
            "source_ref": {"source_id": "ingest:it_1", "raw_excerpt": "作业通知"},
            "estimated_minutes": 60,
            "priority": "HIGH",
            "proposed_by": "ingest-agent",
        }
    )
    store.put_block(
        {
            "block_id": "blk_future",
            "task_id": "task_complete_me",
            "start_time": FUTURE_START,
            "end_time": FUTURE_END,
            "is_human_locked": locked,
        }
    )


class CompletionFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = build_store(pathlib.Path(self.tmp.name))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_complete_releases_future_blocks_via_checkpointed_changeset(self):
        seed_task_and_block(self.store)
        result = complete_task(
            self.store,
            critic_router(),
            {"task_id": "task_complete_me", "action": "complete"},
            offline=False,
        )
        self.assertTrue(result["ok"])
        self.assertFalse(result["held"])
        self.assertEqual(self.store.revision(), 1)
        self.assertEqual(future_blocks(self.store, "task_complete_me"), [])
        task = self.store.get_task("task_complete_me")
        self.assertEqual(task["execution_status"], "Completed")
        self.assertEqual(task["acceptance_status"], "PendingReview")
        self.assertEqual(len(self.store.list_checkpoints()), 1)
        candidates = json.loads(
            (pathlib.Path(self.tmp.name) / "schedule_loop_memory_candidates.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(candidates["candidates"][0]["status"], "pending_review")
        self.assertEqual(candidates["candidates"][0]["confidence"], 0.7)
        self.assertEqual(candidates["candidates"][0]["evidence_refs"], ["evt_1"])

    def test_complete_is_idempotent(self):
        seed_task_and_block(self.store)
        first = complete_task(
            self.store, critic_router(), {"task_id": "task_complete_me"}, offline=False
        )
        self.assertTrue(first["ok"])
        second = complete_task(
            self.store, critic_router(), {"task_id": "task_complete_me"}, offline=False
        )
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.store.revision(), 1)
        self.assertEqual(len(self.store.list_blocks()), 0)

    def test_human_locked_future_block_release_is_held(self):
        seed_task_and_block(self.store, locked=True)
        result = complete_task(
            self.store,
            critic_router(),
            {"task_id": "task_complete_me"},
            offline=False,
        )
        self.assertTrue(result["held"])
        record = self.store.get_changeset(result["changeset_id"])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "HIGH")
        # completion fact is recorded; the locked block is not touched
        self.assertEqual(self.store.get_task("task_complete_me")["execution_status"], "Completed")
        self.assertEqual(len(self.store.list_blocks()), 1)

    def test_postpone_moves_future_blocks_and_is_held(self):
        seed_task_and_block(self.store)
        result = postpone_task(self.store, {"task_id": "task_complete_me"})
        self.assertTrue(result["ok"])
        self.assertTrue(result["held"])
        record = self.store.get_changeset(result["changeset_id"])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(len(record["diff"]["moved"]), 1)
        # nothing moved until a human approves
        block = self.store.list_blocks()[0]
        self.assertEqual(block["start_time"], FUTURE_START)
        self.store.apply_changeset(result["changeset_id"], decided_by="human")
        moved = self.store.list_blocks()[0]
        self.assertNotEqual(moved["start_time"], FUTURE_START)
        self.assertIn("2027-01-11", moved["start_time"])

    def test_consume_completions_processes_and_unlinks_inbox_files(self):
        seed_task_and_block(self.store)
        inbox = pathlib.Path(self.tmp.name) / "inbox"
        inbox.mkdir()
        (inbox / "completion-1.json").write_text(
            json.dumps(
                {
                    "schema": "personal-os.schedule-loop.completion.v1",
                    "action": "complete",
                    "task_id": "task_complete_me",
                    "source": "cairn",
                }
            ),
            encoding="utf-8",
        )
        (inbox / "decision-1.json").write_text(
            json.dumps({"decision": "approve", "changeset_id": "cs_unknown"}),
            encoding="utf-8",
        )
        processed = consume_completions(self.store, critic_router(), inbox, offline=False)
        self.assertEqual(processed, 1)
        self.assertEqual(list(inbox.glob("*.json")), [inbox / "decision-1.json"])
        self.assertEqual(self.store.get_task("task_complete_me")["execution_status"], "Completed")


class UosPlanningIntentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = build_store(pathlib.Path(self.tmp.name) / "loop")
        self.target = pathlib.Path(self.tmp.name) / "uos"

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_done_planning_record_becomes_complete_intent(self):
        self.store.create_task(
            {
                "task_id": "task_uos_flow",
                "title": "复习物理",
                "source_ref": {"source_id": "ingest:it_2", "raw_excerpt": "x"},
                "proposed_by": "ingest-agent",
            }
        )
        planning_path = self.target / "store" / "tasks.json"
        planning_path.parent.mkdir(parents=True, exist_ok=True)
        planning_path.write_text(
            json.dumps(
                [
                    {
                        "id": "task_uosid",
                        "kind": "task",
                        "title": "复习物理",
                        "status": "done",
                        "source": "schedule_loop",
                        "loop_task_id": "task_uos_flow",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        intents = intents_from_uos_planning(self.store, self.target)
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0]["action"], "complete")
        self.assertEqual(intents[0]["task_id"], "task_uos_flow")

    def test_open_planning_record_produces_no_intent(self):
        self.store.create_task(
            {
                "task_id": "task_uos_open",
                "title": "读书",
                "source_ref": {"source_id": "ingest:it_3", "raw_excerpt": "x"},
                "proposed_by": "ingest-agent",
            }
        )
        planning_path = self.target / "store" / "tasks.json"
        planning_path.parent.mkdir(parents=True, exist_ok=True)
        planning_path.write_text(
            json.dumps(
                [
                    {
                        "id": "task_uosid2",
                        "kind": "task",
                        "title": "读书",
                        "status": "open",
                        "source": "schedule_loop",
                        "loop_task_id": "task_uos_open",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.assertEqual(intents_from_uos_planning(self.store, self.target), [])


if __name__ == "__main__":
    unittest.main()
