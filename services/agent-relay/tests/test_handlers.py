import sys
import tempfile
import unittest
from itertools import count
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import store as store_mod

from schedule_agents.engines import AgnoAdapter, LocalEngineAdapter
from schedule_agents.envelope import TaskEnvelope
from schedule_agents.handlers import TaskDispatcher, TaskHandlerRegistry, commit_draft
from schedule_agents.handlers.schedule import ScheduleTaskHandler
from schedule_agents.providers import ProviderRouter


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-14T10:00:00+00:00",
        )
        self.router = ProviderRouter.from_config({})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_dispatcher_routes_schedule_envelope(self):
        registry = TaskHandlerRegistry()
        registry.register(ScheduleTaskHandler(), ["schedule"])
        dispatcher = TaskDispatcher(registry)
        envelope = TaskEnvelope.from_schedule_intake({"id": "it_h1", "text": "写实验报告"})
        result = dispatcher.dispatch(
            envelope,
            {
                "store": self.store,
                "router": self.router,
                "offline": True,
                "ts": "2026-12-14T10:00:00+00:00",
            },
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.task_type, "schedule")
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 1)

    def test_dispatcher_reports_unsupported_task_type(self):
        dispatcher = TaskDispatcher(TaskHandlerRegistry())
        envelope = TaskEnvelope(
            task_type="video", source="cairn", objective="剪辑", idempotency_key="k"
        )
        result = dispatcher.dispatch(envelope, {"store": self.store, "router": self.router})
        self.assertFalse(result.ok)
        self.assertTrue(result.unsupported)

    def test_commit_draft_holds_human_locked_conflict(self):
        self.store.put_block(
            {
                "block_id": "locked",
                "start_time": "2026-12-14T18:00:00+08:00",
                "end_time": "2026-12-14T19:00:00+08:00",
                "is_human_locked": True,
            }
        )
        draft = {
            "diff": {
                "added": [],
                "moved": [
                    {
                        "block_id": "locked",
                        "to": {
                            "start_time": "2026-12-14T20:00:00+08:00",
                            "end_time": "2026-12-14T21:00:00+08:00",
                        },
                    }
                ],
                "removed": [],
            },
            "reasons": [{"title": "move", "evidence_refs": []}],
        }
        record = commit_draft(self.store, draft, actor="agno")
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "HIGH")

    def test_engine_adapters_are_explicit_about_state(self):
        envelope = TaskEnvelope.from_schedule_intake({"id": "it_e1", "text": "x"})
        local = LocalEngineAdapter().propose(envelope)
        self.assertFalse(local.not_wired)
        agno = AgnoAdapter().propose(envelope)
        self.assertTrue(agno.not_wired)
        self.assertEqual(agno.diff["added"], [])


if __name__ == "__main__":
    unittest.main()
