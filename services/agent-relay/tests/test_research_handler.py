import contextlib
import io
import json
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

from schedule_agents import run_loop
from schedule_agents.envelope import TaskEnvelope
from schedule_agents.handlers import TaskDispatcher, TaskHandlerRegistry
from schedule_agents.handlers.research import DRAFT_SCHEMA, ResearchTaskHandler, safe_key
from schedule_agents.providers import FakeProvider, ProviderRouter


def make_router(script=None):
    if not script:
        return ProviderRouter.from_config({})
    return ProviderRouter(
        {"fake": FakeProvider(script)},
        {"ingest": "fake", "planner": "fake", "critic": "fake", "researcher": "fake"},
    )


def research_envelope(objective="调研 RAG 检索增强生成；对比向量库方案", key="it_research_1", payload=None):
    payload = dict(payload or {})
    payload.setdefault("project_id", "rproj_test")
    payload.setdefault("creation_mode", "user_explicit")
    return TaskEnvelope(
        task_type="research",
        source="cairn",
        objective=objective,
        idempotency_key=key,
        context_refs=["note:literature-review"],
        constraints=["不编造来源"],
        payload=payload,
    )


class ResearchHandlerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.writeback = self.root / "writeback"
        counter = count()
        self.store = store_mod.ScheduleLoopStore(
            self.root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: "2026-12-14T10:00:00+00:00",
        )
        self.handler = ResearchTaskHandler()
        self.ctx = {
            "store": self.store,
            "router": make_router(),
            "offline": True,
            "ts": "2026-12-14T10:00:00+00:00",
            "tz": "+08:00",
            "writeback_dir": str(self.writeback),
        }

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_user_explicit_task_is_validated_and_auto_applies_linked_blocks(self):
        result = self.handler.handle(research_envelope(payload={"project_id": "rproj_test"}), self.ctx)
        self.assertTrue(result.ok)
        self.assertEqual(result.task_type, "research")
        self.assertFalse(result.held)
        self.assertEqual(len(result.changeset_ids), 1)

        draft_path = self.writeback / "research_drafts" / "it_research_1.json"
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        self.assertEqual(draft["schema"], DRAFT_SCHEMA)
        self.assertEqual(draft["idempotency_key"], "it_research_1")
        self.assertEqual(draft["task_type"], "research")
        self.assertEqual(draft["project_id"], "rproj_test")
        self.assertEqual(result.detail.get("project_id"), "rproj_test")
        self.assertEqual(len(draft["subtasks"]), 2)
        self.assertTrue(draft["fallback_used"])
        self.assertEqual(draft["task_id"], result.task_id)
        self.assertEqual(draft["changeset_status"], "Applied")
        self.assertEqual(draft["critic_review"]["verdict"], "OnTrack")
        self.assertTrue(draft["critic_review"]["fallback_used"])

        self.assertEqual(len(self.store.list_tasks()), 1)
        blocks = self.store.list_blocks()
        self.assertEqual(len(blocks), 2)
        self.assertTrue(all(block["task_id"] == result.task_id for block in blocks))
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertEqual(record["status"], "Applied")
        self.assertEqual(record["risk_level"], "LOW")
        self.assertEqual(record["base_revision"], 0)
        self.assertTrue(record["snapshot_id"])
        self.assertEqual(self.store.revision(), 1)
        task = self.store.get_task(result.task_id)
        self.assertEqual(task["source_ref"]["source_id"], "research:it_research_1")
        self.assertEqual(task["project_ref"], {"kind": "research_project", "id": "rproj_test"})
        self.assertEqual(task["task_status"], "planned")
        self.assertEqual(task["verification_status"], "unverified")
        self.assertEqual(task["acceptance_status"], "pending")

    def test_agent_generated_research_task_waits_for_validator_and_hitl(self):
        envelope = research_envelope(payload={"creation_mode": "agent_proposal"})
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        self.assertFalse(result.detail["task_persisted"])
        self.assertEqual(self.store.list_tasks(), [])
        self.assertEqual(self.store.list_blocks(), [])
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertEqual(record["status"], "AwaitingApproval")
        proposed = record["diff"]["task_changes"]["added"][0]
        self.assertEqual(
            proposed["project_ref"],
            {"kind": "research_project", "id": "rproj_test"},
        )
        self.assertEqual(proposed["task_status"], "planned")
        approved = self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        self.assertEqual(approved["status"], "Applied")
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 2)

    def test_user_research_task_persists_explicit_kind_target_and_evidence(self):
        envelope = research_envelope(payload={
            "creation_mode": "user_explicit",
            "task_kind": "literature",
            "target_ref": {"kind": "research_literature", "id": "rlit_123"},
            "evidence_refs": [{"kind": "research_literature", "id": "rlit_123"}],
        })
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.ok)
        self.assertFalse(result.held)
        task = self.store.get_task(result.task_id)
        self.assertEqual(task["task_kind"], "literature")
        self.assertEqual(task["metadata"]["target_ref"], {"kind": "literature", "id": "rlit_123"})
        self.assertEqual(task["evidence_refs"], [{"kind": "research_literature", "id": "rlit_123"}])
        self.assertTrue(result.detail["task_persisted"])

    def test_replay_is_idempotent_and_keeps_ledger_untouched(self):
        first = self.handler.handle(research_envelope(), self.ctx)
        revision = self.store.revision()
        second = self.handler.handle(research_envelope(), self.ctx)
        self.assertTrue(second.ok)
        self.assertEqual(second.reason, "already-processed")
        self.assertEqual(second.task_id, first.task_id)
        self.assertEqual(second.changeset_ids, first.changeset_ids)
        self.assertEqual(self.store.revision(), revision)
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 2)
        proposed = [
            event
            for event in self.store.list_events(100)
            if event["kind"] == "changeset_proposed"
        ]
        self.assertEqual(len(proposed), 1)

    def test_live_researcher_output_is_parsed_into_draft(self):
        answer = json.dumps(
            {
                "title": "RAG 调研",
                "subtasks": [
                    {"title": "检索增强生成综述", "goal": "梳理核心方法", "estimated_minutes": 40},
                    {"title": "向量库对比", "goal": "对比三种向量库", "estimated_minutes": 50},
                ],
                "draft_text": "# RAG 调研\n- 综述\n- 向量库对比",
                "estimated_minutes": 90,
            },
            ensure_ascii=False,
        )
        ctx = {
            **self.ctx,
            "offline": False,
            "router": make_router(
                {
                    "research planning agent": answer,
                    "Review the structured research draft": json.dumps(
                        {
                            "verdict": "NeedsRevision",
                            "findings": [{"issue": "补齐检索关键词", "severity": "LOW"}],
                        },
                        ensure_ascii=False,
                    ),
                }
            ),
        }
        result = self.handler.handle(research_envelope(), ctx)
        self.assertTrue(result.ok)
        draft = json.loads(
            (self.writeback / "research_drafts" / "it_research_1.json").read_text(encoding="utf-8")
        )
        self.assertFalse(draft["fallback_used"])
        self.assertEqual(draft["title"], "RAG 调研")
        self.assertEqual(
            [item["title"] for item in draft["subtasks"]],
            ["检索增强生成综述", "向量库对比"],
        )
        self.assertIn("向量库对比", draft["draft_text"])
        self.assertEqual(draft["critic_review"]["verdict"], "NeedsRevision")
        self.assertFalse(draft["critic_review"]["fallback_used"])
        self.assertEqual(draft["critic_review"]["findings"][0]["issue"], "补齐检索关键词")
        self.assertEqual(len(self.store.list_blocks()), 2)

    def test_live_researcher_unparseable_output_falls_back(self):
        ctx = {
            **self.ctx,
            "offline": False,
            "router": make_router({"research planning agent": "not json at all"}),
        }
        result = self.handler.handle(research_envelope("调研高效记忆系统"), ctx)
        self.assertTrue(result.ok)
        draft = json.loads(
            (self.writeback / "research_drafts" / "it_research_1.json").read_text(encoding="utf-8")
        )
        self.assertTrue(draft["fallback_used"])
        self.assertEqual(len(draft["subtasks"]), 1)

    def test_ddl_buffer_conflict_is_held_until_human_approval(self):
        envelope = research_envelope(payload={"deadline": "2026-12-14T10:00:00+00:00"})
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.ok)
        self.assertTrue(result.held)
        record = self.store.get_changeset(result.changeset_ids[0])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "HIGH")
        self.assertEqual(self.store.list_blocks(), [])
        self.assertEqual(self.store.revision(), 0)

        approved = self.store.apply_changeset(result.changeset_ids[0], decided_by="human")
        self.assertEqual(approved["status"], "Applied")
        self.assertEqual(len(self.store.list_blocks()), 2)
        self.assertEqual(self.store.revision(), 1)

    def test_safe_key_prevents_path_traversal(self):
        self.assertEqual(safe_key("../../etc/passwd"), "etc_passwd")
        self.assertTrue(safe_key("").startswith("research_"))
        envelope = research_envelope(key="../../escape")
        result = self.handler.handle(envelope, self.ctx)
        self.assertTrue(result.ok)
        draft_files = list((self.writeback / "research_drafts").glob("*.json"))
        self.assertEqual(len(draft_files), 1)
        self.assertEqual(draft_files[0].parent, self.writeback / "research_drafts")

    def test_missing_writeback_dir_is_rejected_without_mutation(self):
        ctx = {key: value for key, value in self.ctx.items() if key != "writeback_dir"}
        result = self.handler.handle(research_envelope(), ctx)
        self.assertFalse(result.ok)
        self.assertIn("writeback_dir", result.reason)
        self.assertEqual(self.store.list_tasks(), [])

    def test_dispatcher_routes_research_envelope(self):
        registry = TaskHandlerRegistry()
        registry.register(self.handler, ["research"])
        result = TaskDispatcher(registry).dispatch(research_envelope(), self.ctx)
        self.assertTrue(result.ok)
        self.assertEqual(result.task_type, "research")
        self.assertEqual(len(self.store.list_tasks()), 1)


class ResearchRunLoopTests(unittest.TestCase):
    def test_run_loop_dispatches_research_lines_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            writeback = root / "writeback"
            inbox = root / "inbox"
            intake = root / "intake.jsonl"
            cursor = root / "intake.cursor"
            data_dir.mkdir()
            inbox.mkdir()
            line = {
                "schema": "personal-os.schedule-loop.intake.v1",
                "id": "it_research_run_1",
                "ts": "2026-12-14T10:00:00+00:00",
                "source": "cairn",
                "task_type": "research",
                "text": "调研高效记忆系统；整理论文",
                "payload": {
                    "project_id": "rproj_run_1",
                    "creation_mode": "user_explicit",
                },
            }
            intake.write_text(json.dumps(line, ensure_ascii=False) + "\n", encoding="utf-8")
            argv = [
                "--data-dir", str(data_dir),
                "--intake", str(intake),
                "--cursor", str(cursor),
                "--decision-inbox", str(inbox),
                "--writeback-dir", str(writeback),
                "--mode", "offline",
            ]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run_loop.main(argv), 0)
            self.assertTrue((writeback / "research_drafts" / "it_research_run_1.json").exists())
            trace = json.loads(
                (writeback / "schedule_loop" / "runs_trace.json").read_text(encoding="utf-8")
            )
            self.assertEqual(trace["runs"][0]["task_type"], "research")
            blocks_file = writeback / "schedule_loop" / "schedule_loop_blocks.json"
            first_blocks = len(json.loads(blocks_file.read_text(encoding="utf-8"))["blocks"])
            self.assertEqual(first_blocks, 2)
            self.assertGreater(int(cursor.read_text(encoding="utf-8")), 0)

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run_loop.main(argv), 0)
            second_blocks = len(json.loads(blocks_file.read_text(encoding="utf-8"))["blocks"])
            self.assertEqual(second_blocks, first_blocks)
            tasks_file = writeback / "store" / "tasks.json"
            self.assertEqual(
                len(json.loads(tasks_file.read_text(encoding="utf-8"))), 1
            )


if __name__ == "__main__":
    unittest.main()
