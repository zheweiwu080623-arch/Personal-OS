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

from university_os.schedule_loop import intake as intake_mod
from university_os.schedule_loop import store as store_mod

from schedule_agents.providers import FakeProvider, ProviderRouter
from schedule_agents.run_loop import (
    consume_decisions,
    deterministic_task_id,
    main,
    process_line,
    read_cursor,
    read_lines,
    write_cursor,
    write_relay_heartbeat,
)


FIXED_NOW = "2026-12-12T10:00:00+00:00"


def build_store(root):
    counter = count()
    return store_mod.ScheduleLoopStore(
        root,
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
        now=lambda: FIXED_NOW,
    )


def offline_router():
    return ProviderRouter.from_config({})


def scripted_router(ingest_answer, planner_answer):
    return ProviderRouter(
        {
            "fake": FakeProvider(
                {
                    "Extract standardized": ingest_answer,
                    "local replanning scheduler": planner_answer,
                }
            )
        },
        {"ingest": "fake", "planner": "fake", "critic": "fake"},
    )


class RunLoopOfflineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = build_store(pathlib.Path(self.tmp.name))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _line(self, text="Physics quiz Monday"):
        return {
            "schema": "personal-os.schedule-loop.intake.v1",
            "id": "it_test_1",
            "ts": FIXED_NOW,
            "source": "test",
            "text": text,
        }

    def test_offline_line_creates_task_plans_and_auto_applies(self):
        result = process_line(self.store, offline_router(), self._line(), offline=True)
        self.assertFalse(result["duplicate"])
        self.assertTrue(result["fallback_used"])
        self.assertFalse(result["held"])
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 1)
        self.assertEqual(self.store.revision(), 1)
        changeset = self.store.get_changeset(result["changeset_id"])
        self.assertEqual(changeset["status"], "Applied")

    def test_replay_of_same_line_is_idempotent(self):
        first = process_line(self.store, offline_router(), self._line(), offline=True)
        events_before = self.store.list_events(limit=100)
        second = process_line(self.store, offline_router(), self._line(), offline=True)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["reason"], "empty-diff")
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 1)
        self.assertEqual(self.store.revision(), 1)
        self.assertEqual(len(self.store.list_events(limit=100)), len(events_before))

    def test_live_fallback_when_llm_produces_no_tasks(self):
        result = process_line(self.store, scripted_router("", ""), self._line(), offline=False)
        self.assertFalse(result["duplicate"])
        self.assertTrue(result["fallback_used"])
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(len(self.store.list_blocks()), 1)

    def test_offline_split_multi_splits_on_newlines(self):
        line = {
            "schema": "personal-os.schedule-loop.intake.v1",
            "id": "it_multi",
            "ts": FIXED_NOW,
            "source": "test",
            "text": "第一件事\n第二件事",
            "split_multi": True,
        }
        result = process_line(self.store, offline_router(), line, offline=True)
        self.assertFalse(result["duplicate"])
        self.assertEqual(len(self.store.list_tasks()), 2)
        self.assertEqual(len(self.store.list_blocks()), 2)

    def test_human_locked_conflict_is_held_and_replay_does_not_re_request(self):
        self.store.put_block(
            {
                "block_id": "blk_locked",
                "task_id": None,
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
                "source": "human",
            }
        )
        router = scripted_router(
            '[{"title":"Physics quiz","deadline":null,"estimated_minutes":60,'
            '"priority":"MEDIUM","source_index":0}]',
            '{"added":[{"block_id":"blk_new","task_id":null,'
            '"start_time":"2026-12-13T10:00:00+08:00",'
            '"end_time":"2026-12-13T11:00:00+08:00",'
            '"is_human_locked":false,"source":"agent","status":"Planned"}],'
            '"moved":[{"block_id":"blk_locked","to":{'
            '"start_time":"2026-12-13T11:00:00+08:00",'
            '"end_time":"2026-12-13T12:00:00+08:00"}}],"removed":[],'
            '"reasons":[{"title":"fit","evidence_refs":[]}]}',
        )
        first = process_line(self.store, router, self._line(), offline=False)
        self.assertFalse(first["duplicate"])
        self.assertTrue(first["held"])
        record = self.store.get_changeset(first["changeset_id"])
        self.assertEqual(record["status"], "AwaitingApproval")
        self.assertEqual(record["risk_level"], "HIGH")
        approvals = [e for e in self.store.list_events(limit=100) if e["kind"] == "approval_requested"]
        self.assertEqual(len(approvals), 1)

        second = process_line(self.store, router, self._line(), offline=False)
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["existing_status"], "AwaitingApproval")
        approvals_after = [e for e in self.store.list_events(limit=100) if e["kind"] == "approval_requested"]
        self.assertEqual(len(approvals_after), 1)


class RunLoopDecisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = build_store(pathlib.Path(self.tmp.name))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_consume_decisions_rollback_restores_state(self):
        line = {
            "id": "it_decision",
            "ts": FIXED_NOW,
            "text": "Chemistry report due Friday",
        }
        result = process_line(self.store, offline_router(), line, offline=True)
        if not result["changeset_id"]:
            self.fail("expected a changeset")
        self.assertEqual(self.store.get_changeset(result["changeset_id"])["status"], "Applied")
        self.assertEqual(len(self.store.list_blocks()), 1)

        snapshot_id = self.store.list_checkpoints()[0]["snapshot_id"]
        inbox = pathlib.Path(self.tmp.name) / "decision-inbox"
        inbox.mkdir()
        (inbox / "rollback.json").write_text(
            json.dumps({"decision": "rollback", "snapshot_id": snapshot_id}),
            encoding="utf-8",
        )
        consumed = consume_decisions(self.store, inbox)
        self.assertEqual(consumed, 1)
        self.assertEqual(self.store.list_blocks(), [])
        self.assertEqual(list(inbox.glob("*.json")), [])

    def test_consume_decisions_keeps_file_on_stale_approval(self):
        stale = {
            "changeset_id": "cs_stale",
            "base_revision": 0,
            "diff": {
                "added": [
                    {
                        "block_id": "blk_a",
                        "start_time": "2026-12-13T14:00:00+08:00",
                        "end_time": "2026-12-13T15:00:00+08:00",
                        "is_human_locked": False,
                    }
                ],
                "moved": [],
                "removed": [],
            },
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        advance = {
            "changeset_id": "cs_adv",
            "base_revision": 0,
            "diff": {
                "added": [
                    {
                        "block_id": "blk_b",
                        "start_time": "2026-12-13T16:00:00+08:00",
                        "end_time": "2026-12-13T17:00:00+08:00",
                        "is_human_locked": False,
                    }
                ],
                "moved": [],
                "removed": [],
            },
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(stale)
        self.store.propose_changeset(advance)
        self.store.apply_changeset("cs_adv", decided_by="system")
        inbox = pathlib.Path(self.tmp.name) / "decision-inbox"
        inbox.mkdir()
        decision_file = inbox / "approve-stale.json"
        decision_file.write_text(
            json.dumps({"decision": "approve", "changeset_id": "cs_stale"}),
            encoding="utf-8",
        )
        consumed = consume_decisions(self.store, inbox)
        self.assertEqual(consumed, 0)
        self.assertTrue(decision_file.exists())
        self.assertTrue(
            any(
                event.get("kind") == "approval_requested"
                and event.get("payload", {}).get("stale_approval")
                for event in self.store.list_events(limit=100)
            )
        )

    def test_consume_decisions_applies_edited_diff(self):
        changeset = {
            "changeset_id": "cs_edit",
            "base_revision": 0,
            "diff": {
                "added": [
                    {
                        "block_id": "blk_a",
                        "start_time": "2026-12-13T14:00:00+08:00",
                        "end_time": "2026-12-13T15:00:00+08:00",
                        "is_human_locked": False,
                    }
                ],
                "moved": [],
                "removed": [],
            },
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(changeset)
        inbox = pathlib.Path(self.tmp.name) / "decision-inbox"
        inbox.mkdir()
        (inbox / "edit-approve.json").write_text(
            json.dumps(
                {
                    "decision": "approve",
                    "changeset_id": "cs_edit",
                    "edited_diff": {
                        "added": [
                            {
                                "block_id": "blk_edited",
                                "start_time": "2026-12-13T18:00:00+08:00",
                                "end_time": "2026-12-13T19:00:00+08:00",
                                "is_human_locked": False,
                            }
                        ],
                        "moved": [],
                        "removed": [],
                    },
                }
            ),
            encoding="utf-8",
        )
        consumed = consume_decisions(self.store, inbox)
        self.assertEqual(consumed, 1)
        self.assertEqual([b["block_id"] for b in self.store.list_blocks()], ["blk_edited"])
        self.assertEqual(list(inbox.glob("*.json")), [])

    def test_consume_decisions_keeps_invalid_edited_diff(self):
        self.store.put_block(
            {
                "block_id": "locked",
                "start_time": "2026-12-13T09:00:00+08:00",
                "end_time": "2026-12-13T10:00:00+08:00",
                "is_human_locked": True,
            }
        )
        changeset = {
            "changeset_id": "cs_edit",
            "base_revision": 0,
            "diff": {"added": [], "moved": [], "removed": []},
            "risk_level": "LOW",
            "proposed_by": "planner-agent",
        }
        self.store.propose_changeset(changeset)
        inbox = pathlib.Path(self.tmp.name) / "decision-inbox"
        inbox.mkdir()
        decision_file = inbox / "edit-approve.json"
        decision_file.write_text(
            json.dumps(
                {
                    "decision": "approve",
                    "changeset_id": "cs_edit",
                    "edited_diff": {"added": [], "moved": [], "removed": ["locked"]},
                }
            ),
            encoding="utf-8",
        )
        consumed = consume_decisions(self.store, inbox)
        self.assertEqual(consumed, 0)
        self.assertTrue(decision_file.exists())
        self.assertTrue(
            any(
                event.get("kind") == "approval_requested"
                and event.get("payload", {}).get("edited_approve_invalid")
                for event in self.store.list_events(limit=100)
            )
        )

    def test_cursor_and_main_are_crash_safe_and_idempotent(self):
        intake_path = pathlib.Path(self.tmp.name) / "intake.jsonl"
        intake_mod.append_line(
            intake_path,
            intake_mod.intake_line("Physics quiz Monday", now=FIXED_NOW),
        )
        intake_mod.append_line(
            intake_path,
            intake_mod.intake_line("Essay outline Wednesday", now=FIXED_NOW),
        )
        argv = [
            "--data-dir",
            str(self.tmp.name),
            "--intake",
            str(intake_path),
            "--mode",
            "offline",
        ]
        self.assertEqual(main(argv), 0)
        self.assertEqual(len(self.store.list_tasks()), 2)
        self.assertEqual(len(self.store.list_blocks()), 2)

        self.store.close()
        self.store = build_store(pathlib.Path(self.tmp.name))
        self.assertEqual(main(argv), 0)
        self.assertEqual(len(self.store.list_tasks()), 2)
        self.assertEqual(len(self.store.list_blocks()), 2)
        self.assertEqual(len(self.store.list_events(limit=100)), 10)


class CursorTests(unittest.TestCase):
    def test_read_lines_respects_byte_offsets_and_skips_bad_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "intake.jsonl"
            path.write_text(
                json.dumps({"id": "a", "text": "one"}) + "\n"
                "{broken json\n"
                + json.dumps({"id": "b", "text": "two"}) + "\n",
                encoding="utf-8",
            )
            entries, end = read_lines(path, 0)
            self.assertEqual([e[1]["id"] for e in entries], ["a", "b"])
            self.assertGreater(end, 0)

    def test_cursor_roundtrip_and_missing_file_defaults_to_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / "cursor"
            self.assertEqual(read_cursor(path), 0)
            write_cursor(path, 42)
            self.assertEqual(read_cursor(path), 42)
            self.assertEqual(read_cursor(root / "none"), 0)

    def test_task_id_is_deterministic(self):
        self.assertEqual(deterministic_task_id("it_x"), deterministic_task_id("it_x"))

    def test_relay_heartbeat_is_atomic_file_only_and_advisory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            target = write_relay_heartbeat(
                root,
                mode="offline",
                pid=4242,
                started_at="2026-12-16T00:00:00+00:00",
                ledger_revision=7,
                now="2026-12-16T00:00:05+00:00",
            )
            self.assertEqual(target, root / "schedule_loop" / "relay_runtime.json")
            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "personal-os.relay-runtime.v1")
            self.assertEqual(payload["mode"], "offline")
            self.assertEqual(payload["ledger_revision"], 7)
            self.assertEqual(payload["last_heartbeat_at"], "2026-12-16T00:00:05+00:00")
            self.assertFalse(target.with_suffix(".tmp").exists())
            self.assertIsNone(write_relay_heartbeat(None, mode="offline"))


if __name__ == "__main__":
    unittest.main()
