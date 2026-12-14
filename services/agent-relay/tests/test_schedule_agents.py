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
from university_os.schedule_loop import validator as validator_mod

from schedule_agents.providers import FakeProvider, ProviderRouter
from schedule_agents.roles import (
    CriticAgent,
    IngestAgent,
    PlannerAgent,
    normalize_deadline,
)
from schedule_agents.run_loop import process_line as runner_process_line
from schedule_agents.workflow import ScheduleLoopWorkflow


def fake_provider(script):
    return FakeProvider(script)


class ProviderTests(unittest.TestCase):
    def test_router_resolves_roles_and_reserved_provider(self):
        router = ProviderRouter.from_config(
            {
                "roles": {"ingest": "fake", "planner": "deepseek", "critic": "claude"},
                "providers": {
                    "fake": {"type": "fake", "script": {"x": "y"}},
                    "deepseek": {"type": "deepseek"},
                    "claude": {"type": "openai-compatible", "enabled": False},
                },
            }
        )
        self.assertEqual(router.for_role("ingest").name, "fake")
        self.assertEqual(router.for_role("planner").name, "deepseek")
        result = router.for_role("critic").complete("prompt")
        self.assertFalse(result["ok"])
        self.assertIn("not wired", result["error"])


class RoleTests(unittest.TestCase):
    def test_ingest_extracts_and_dedupes(self):
        provider = fake_provider(
            {
                "Extract standardized": (
                    '[{"title":"Calc HW3","deadline":"2026-12-18T23:59:00+08:00",'
                    '"estimated_minutes":90,"priority":"HIGH","source_index":0},'
                    '{"title":"calc hw3","deadline":null,"estimated_minutes":60,'
                    '"priority":"MEDIUM","source_index":1}]'
                )
            }
        )
        agent = IngestAgent(provider, now=lambda: "2026-12-12T10:00:00+00:00")
        result = agent.ingest(["Calc HW3 due Friday", "calc hw3 again"])
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["tasks"]), 1)
        task = result["tasks"][0]
        self.assertEqual(task["source_ref"]["source_id"], "ingest:0")
        self.assertIn("Calc HW3 due Friday", task["source_ref"]["raw_excerpt"])

    def test_planner_llm_diff_kept_verbatim(self):
        provider = fake_provider(
            {
                "local replanning scheduler": (
                    '{"added":[{"block_id":"blk_new","task_id":null,'
                    '"start_time":"2026-12-13T10:00:00+08:00",'
                    '"end_time":"2026-12-13T11:00:00+08:00",'
                    '"is_human_locked":false,"source":"agent","status":"Planned"}],'
                    '"moved":[],"removed":[],"reasons":[{"title":"fit","evidence_refs":[]}]}'
                )
            }
        )
        agent = PlannerAgent(provider)
        result = agent.plan([], [])
        self.assertFalse(result["fallback_used"])
        self.assertEqual(len(result["diff"]["added"]), 1)

    def test_planner_fallback_touches_nothing_existing(self):
        provider = fake_provider({})
        agent = PlannerAgent(provider)
        existing = [
            {
                "block_id": "keep",
                "task_id": "task_keep",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
            }
        ]
        result = agent.deterministic_fallback(
            [{"task_id": "task_new", "estimated_minutes": 45}], existing
        )
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["diff"]["moved"], [])
        self.assertEqual(result["diff"]["removed"], [])
        self.assertEqual(len(result["diff"]["added"]), 1)

    def test_critic_parses_candidate_preferences(self):
        provider = fake_provider(
            {
                "Compare the planned": (
                    '{"verdict":"Drifted","candidate_preferences":'
                    '[{"rule":"evening deep study overruns","confidence":0.7,'
                    '"evidence_refs":["evt_1"]}]}'
                )
            }
        )
        result = CriticAgent(provider).review([], [{"id": "evt_1"}])
        self.assertEqual(result["verdict"], "Drifted")
        self.assertEqual(len(result["candidate_preferences"]), 1)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )
        self.workflow = ScheduleLoopWorkflow(
            self.store,
            ProviderRouter(
                {
                    "fake": fake_provider(
                        {
                            "Extract standardized": (
                                '[{"title":"Physics quiz","deadline":null,'
                                '"estimated_minutes":60,"priority":"MEDIUM","source_index":0}]'
                            )
                        }
                    )
                },
                {"ingest": "fake", "planner": "fake", "critic": "fake"},
            ),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_ingest_creates_tasks(self):
        result = self.workflow.ingest(["Physics quiz next week"])
        self.assertTrue(result["ok"])
        self.assertEqual(len(self.store.list_tasks()), 1)

    def test_plan_fallback_produces_valid_low_risk_changeset(self):
        self.workflow.ingest(["Physics quiz next week"])
        result = self.workflow.plan()
        self.assertEqual(result["state"], "VALIDATED")
        self.assertTrue(result["validation"]["ok"])
        self.assertEqual(result["validation"]["risk_level"], "LOW")
        changeset = self.store.get_changeset(result["changeset"]["changeset_id"])
        self.assertEqual(changeset["status"], "Validated")

    def test_decide_approve_applies_blocks(self):
        self.workflow.ingest(["Physics quiz next week"])
        planned = self.workflow.plan()
        changeset_id = planned["changeset"]["changeset_id"]
        self.workflow.decide(changeset_id, "approve")
        self.assertEqual(self.workflow.state(), "APPLIED")
        self.assertEqual(len(self.store.list_blocks()), 1)
        self.assertEqual(self.store.revision(), 1)

    def test_decide_reject_keeps_state(self):
        self.workflow.ingest(["Physics quiz next week"])
        planned = self.workflow.plan()
        self.workflow.decide(planned["changeset"]["changeset_id"], "reject")
        self.assertEqual(self.workflow.state(), "REJECTED")
        self.assertEqual(self.store.list_blocks(), [])

    def test_suspend_and_resume(self):
        self.workflow.ingest(["Physics quiz next week"])
        self.workflow.plan()
        self.workflow.suspend("needs human look")
        self.assertEqual(self.workflow.state(), "PAUSED")
        result = self.workflow.resume()
        self.assertTrue(result["resumed"])
        self.assertEqual(self.workflow.state(), "VALIDATED")

    def test_rollback_restores_tasks_and_revision(self):
        self.workflow.ingest(["Physics quiz next week"])
        planned = self.workflow.plan()
        snapshot = self.store.list_checkpoints()[0]
        self.workflow.decide(planned["changeset"]["changeset_id"], "approve")
        self.workflow.rollback(snapshot["snapshot_id"])
        self.assertEqual(self.workflow.state(), "ROLLED_BACK")
        self.assertEqual(len(self.store.list_blocks()), 0)


class DeadlineNormalizationTests(unittest.TestCase):
    def test_full_iso_kept_verbatim(self):
        value = "2026-12-20T09:00:00+08:00"
        self.assertEqual(normalize_deadline(value, "2026-12-13T02:00:00+00:00"), value)

    def test_month_day_gets_current_year(self):
        result = normalize_deadline("12-20 09:00", "2026-12-13T02:00:00+00:00")
        self.assertIn("2026-12-20", result)

    def test_past_month_day_rolls_to_next_year(self):
        result = normalize_deadline("12-01 09:00", "2026-12-13T02:00:00+00:00")
        self.assertIn("2027-12-01", result)

    def test_planner_fallback_uses_injected_now(self):
        provider = FakeProvider({})
        agent = PlannerAgent(provider, now=lambda: "2026-12-12T10:00:00+00:00")
        plan = agent.deterministic_fallback(
            [{"task_id": "task_new", "estimated_minutes": 45}],
            [],
            now="2026-12-12T10:00:00+00:00",
        )
        block = plan["diff"]["added"][0]
        self.assertEqual(block["start_time"], "2026-12-12T11:00:00+00:00")


class OrchestrationConvergenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            Path(self.tmp.name),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-12T10:00:00+00:00",
        )
        self.router = ProviderRouter(
            {"fake": FakeProvider({})},
            {"ingest": "fake", "planner": "fake", "critic": "fake"},
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_runner_process_line_delegates_to_single_workflow(self):
        line = {
            "id": "it_converge",
            "ts": "2026-12-12T10:00:00+00:00",
            "source": "test",
            "text": "Physics quiz Monday",
        }
        result = runner_process_line(self.store, self.router, line, offline=True)
        self.assertFalse(result["duplicate"])
        self.assertEqual(self.store.revision(), 1)
        # The same intake line through the workflow is idempotent, proving both
        # entry points share one deterministic orchestration.
        workflow = ScheduleLoopWorkflow(self.store, self.router)
        replay = workflow.process_intake_line(line, offline=True)
        self.assertTrue(replay["duplicate"])
        self.assertEqual(replay["reason"], "empty-diff")
        self.assertEqual(
            self.store.get_changeset(result["changeset_id"])["status"], "Applied"
        )


if __name__ == "__main__":
    unittest.main()
