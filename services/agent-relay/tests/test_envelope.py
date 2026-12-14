import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from schedule_agents.decomposer import (
    TaskDraft,
    UnsupportedTaskType,
    decompose,
    process_envelope,
)
from schedule_agents.envelope import ENVELOPE_SCHEMA, TaskEnvelope
from schedule_agents.providers import FakeProvider, ProviderRouter


class TaskEnvelopeTests(unittest.TestCase):
    def test_from_schedule_intake_builds_stable_key(self):
        line = {"id": "it_abc", "text": "周五交机器学习作业"}
        envelope = TaskEnvelope.from_schedule_intake(line)
        self.assertEqual(envelope.schema, ENVELOPE_SCHEMA)
        self.assertEqual(envelope.task_type, "schedule")
        self.assertEqual(envelope.idempotency_key, "it_abc")
        self.assertEqual(envelope.objective, "周五交机器学习作业")
        self.assertIn("schedule-loop", envelope.requested_capabilities)

    def test_unknown_task_type_is_rejected(self):
        with self.assertRaises(ValueError):
            TaskEnvelope(task_type="music", source="x", objective="y", idempotency_key="k")

    def test_roundtrip_via_dict(self):
        envelope = TaskEnvelope(
            task_type="code",
            source="cairn",
            objective="修一个解析器 bug",
            idempotency_key="it_code_1",
            constraints=["不联网"],
            requested_capabilities=["codex"],
        )
        self.assertEqual(TaskEnvelope.from_dict(envelope.to_dict()), envelope)


class DecomposerTests(unittest.TestCase):
    def test_schedule_decomposes_to_one_draft_offline(self):
        envelope = TaskEnvelope.from_schedule_intake({"id": "it_1", "text": "写实验报告"})
        drafts = decompose(envelope)
        self.assertEqual(len(drafts), 1)
        self.assertIsInstance(drafts[0], TaskDraft)
        self.assertEqual(drafts[0].title, "写实验报告")

    def test_unsupported_types_raise(self):
        envelope = TaskEnvelope(
            task_type="video", source="cairn", objective="剪辑", idempotency_key="k"
        )
        with self.assertRaises(UnsupportedTaskType):
            decompose(envelope)

    def test_process_envelope_reports_unsupported_without_mutation(self):
        envelope = TaskEnvelope(
            task_type="document", source="cairn", objective="写总结", idempotency_key="k"
        )
        result = process_envelope(envelope)
        self.assertFalse(result["ok"])
        self.assertTrue(result["unsupported"])
        self.assertEqual(result["task_type"], "document")

    def test_process_envelope_routes_schedule_through_ingest(self):
        router = ProviderRouter(
            {
                "fake": FakeProvider(
                    {
                        "Extract standardized": (
                            '[{"title":"物理作业","deadline":null,'
                            '"estimated_minutes":60,"priority":"HIGH","source_index":0}]'
                        )
                    }
                )
            },
            {"ingest": "fake", "planner": "fake", "critic": "fake"},
        )
        envelope = TaskEnvelope.from_schedule_intake({"id": "it_2", "text": "物理作业"})
        result = process_envelope(envelope, router=router)
        self.assertTrue(result["ok"])
        self.assertEqual(result["drafts"][0]["title"], "物理作业")


if __name__ == "__main__":
    unittest.main()
