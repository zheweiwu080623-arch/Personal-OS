import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from schedule_agents import run_loop
from schedule_agents.trace import TRACE_SCHEMA, TraceRecorder, build_run


class TracePersistenceTests(unittest.TestCase):
    def test_legacy_v1_trace_is_loaded_and_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runs_trace.json"
            path.write_text(
                json.dumps(
                    {
                        "schema": "personal-os.collab.run-trace.v1",
                        "runs": [
                            {
                                "run_id": "it_old_1",
                                "task_type": "schedule",
                                "idempotency_key": "it_old_1",
                                "task_id": "task_legacy123",
                                "total_ms": 12,
                                "stages": [
                                    {"stage": "intake_received", "status": "done", "at": "2026-12-14T10:00:00+00:00", "duration_ms": 0},
                                    {"stage": "decomposed", "status": "done", "at": "2026-12-14T10:00:01+00:00", "duration_ms": 0},
                                    {"stage": "handler_proposal", "status": "done", "at": "2026-12-14T10:00:02+00:00", "duration_ms": 0, "changeset_id": "cs_1"},
                                    {"stage": "validator", "status": "done", "at": "2026-12-14T10:00:03+00:00", "duration_ms": 0, "risk_level": "MEDIUM"},
                                    {"stage": "awaiting_approval", "status": "waiting", "at": "2026-12-14T10:00:04+00:00", "duration_ms": 0},
                                ],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            recorder = TraceRecorder.load(path)
            self.assertEqual(len(recorder.runs), 1)
            run = recorder.runs[0]
            self.assertEqual(run["schema"], TRACE_SCHEMA)
            self.assertEqual(
                [node["role"] for node in run["nodes"]],
                ["Intake/Trigger", "Decomposer", "Domain Solver", "Critic", "Validator", "HITL Gate"],
            )
            self.assertEqual(run["status"], "awaiting_approval")
            self.assertEqual(run["changeset_id"], "cs_1")
            self.assertEqual(run["nodes"][-1]["status"], "waiting")
            self.assertIsNone(run["task_ref"])
            self.assertEqual(run["link_state"], "unlinked")
            self.assertEqual(len(run["steps"]), 6)
            self.assertEqual(run["steps"][0]["executor"]["kind"], "system")
            self.assertEqual(run["steps"][-1]["executor"]["kind"], "human")

    def test_rolling_window_dedupes_and_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runs_trace.json"
            recorder = TraceRecorder(max_runs=3)
            for index in range(5):
                recorder.record(
                    f"it_{index}",
                    {"task_id": f"task_{index}", "changeset_id": f"cs_{index}", "held": False},
                    {"id": f"it_{index}", "task_type": "schedule", "text": f"任务 {index}"},
                    risk_level="LOW",
                    total_ms=index,
                    detail={"proposed_by": "planner-agent", "timings": {"plan_ms": index}},
                )
            recorder.record(
                "it_2",
                {"task_id": "task_2", "changeset_id": "cs_2", "held": True},
                {"id": "it_2", "task_type": "schedule", "text": "任务 2"},
                risk_level="HIGH",
                total_ms=99,
                detail={"proposed_by": "planner-agent", "timings": {"plan_ms": 22}},
            )
            recorder.write(path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["schema"], TRACE_SCHEMA)
            self.assertEqual(raw["max_runs"], 3)
            self.assertEqual(len(raw["runs"]), 3)
            self.assertEqual(raw["runs"][0]["run_id"], "it_2")
            self.assertEqual(raw["runs"][0]["total_ms"], 99)

            reloaded = TraceRecorder.load(path, max_runs=3)
            self.assertEqual([run["run_id"] for run in reloaded.runs], ["it_2", "it_4", "it_3"])
            self.assertEqual(len(reloaded.runs[0]["nodes"]), 6)
            self.assertEqual(reloaded.runs[0]["nodes"][2]["duration_ms"], 22)

    def test_build_run_contains_six_nodes_and_bounds_excerpts(self):
        long_text = "很长的输入" * 100
        run = build_run(
            "it_1",
            {"task_id": "task_12345678", "changeset_id": "cs_1", "held": False},
            {"id": "it_1", "task_type": "research", "text": long_text, "source": "cairn"},
            risk_level="LOW",
            total_ms=55,
            detail={
                "proposed_by": "researcher-agent",
                "subtasks": [{"title": "子任务一"}],
                "draft_text": "draft",
                "diff": {"added": [{"block_id": "b1", "start_time": "2026-12-15T11:00:00+08:00", "end_time": "2026-12-15T12:00:00+08:00"}]},
                "critic_review": {"ok": True, "verdict": "OnTrack", "findings": []},
                "validation": {"ok": True, "risk_level": "LOW", "errors": [], "warnings": []},
                "timings": {"decompose_ms": 10, "plan_ms": 5, "critic_ms": 3, "validate_ms": 2},
            },
        )
        self.assertEqual(run["schema"], TRACE_SCHEMA)
        self.assertEqual(len(run["nodes"]), 6)
        self.assertEqual(run["nodes"][0]["role"], "Intake/Trigger")
        self.assertLessEqual(len(run["nodes"][0]["input_summary"]["text"]), 160)
        self.assertEqual(run["nodes"][1]["output"]["subtasks"], [{"title": "子任务一"}])
        self.assertEqual(run["nodes"][3]["output"]["verdict"], "OnTrack")
        self.assertEqual(run["nodes"][4]["status"], "done")
        self.assertEqual(run["nodes"][5]["output"]["status"], "Applied")
        self.assertEqual(len(run["steps"]), 6)
        self.assertEqual(run["steps"][2]["executor"]["kind"], "agent")
        self.assertEqual(run["steps"][2]["executor"]["label"], "researcher-agent")
        self.assertEqual(run["steps"][4]["executor"]["kind"], "ability")
        self.assertEqual(run["steps"][2]["status"], "succeeded")
        self.assertEqual(
            run["task_ref"], {"kind": "task", "id": "task_12345678"}
        )
        self.assertEqual(run["link_state"], "linked")
        self.assertEqual(run["run_status"], "succeeded")
        self.assertEqual(run["verification_status"], "unverified")
        self.assertEqual(run["acceptance_status"], "pending")

    def test_held_task_proposal_is_not_written_as_a_task_ref(self):
        run = build_run(
            "it_proposal_1",
            {"task_id": "task_proposed123", "changeset_id": "cs_1", "held": True},
            {"id": "it_proposal_1", "task_type": "learning", "text": "Proposal"},
            detail={
                "project_id": "lp_test",
                "task_persisted": False,
                "verification_status": "verified",
            },
        )
        self.assertIsNone(run["task_ref"])
        self.assertEqual(run["link_state"], "unlinked")
        self.assertEqual(
            run["project_ref"], {"kind": "learning_project", "id": "lp_test"}
        )
        self.assertEqual(run["run_status"], "waiting_approval")
        self.assertEqual(run["verification_status"], "verified")
        self.assertEqual(run["acceptance_status"], "pending")

    def test_decision_updates_hitl_node(self):
        recorder = TraceRecorder()
        recorder.record(
            "it_1",
            {"task_id": "task_1", "changeset_id": "cs_1", "held": True},
            {"id": "it_1", "task_type": "schedule", "text": "任务"},
            risk_level="HIGH",
            total_ms=5,
        )
        updated = recorder.update_decision("cs_1", "approve", "Applied")
        self.assertIsNotNone(updated)
        self.assertEqual(updated["status"], "applied")
        gate = updated["nodes"][-1]
        self.assertEqual(gate["status"], "done")
        self.assertEqual(gate["output"]["decision"], "approved")
        self.assertEqual(gate["output"]["status"], "Applied")
        self.assertEqual(updated["steps"][-1]["status"], "succeeded")
        self.assertEqual(updated["steps"][-1]["output"]["decision"], "approved")

    def test_run_loop_persists_detailed_trace_across_runs(self):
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
                "id": "it_trace_loop_1",
                "ts": "2026-12-14T10:00:00+00:00",
                "source": "test",
                "text": "整理复习笔记",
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
            trace_path = writeback / "schedule_loop" / "runs_trace.json"
            raw = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["schema"], TRACE_SCHEMA)
            self.assertEqual(raw["runs"][0]["run_id"], "it_trace_loop_1")
            self.assertEqual(len(raw["runs"][0]["nodes"]), 6)
            self.assertEqual(raw["runs"][0]["nodes"][3]["role"], "Critic")
            self.assertEqual(raw["runs"][0]["nodes"][3]["output"]["verdict"], "OnTrack")
            # A second process start re-reads the history and keeps it.
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run_loop.main(argv), 0)
            reloaded = json.loads(trace_path.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(reloaded["runs"]), 1)
            self.assertEqual(reloaded["runs"][0]["run_id"], "it_trace_loop_1")


if __name__ == "__main__":
    unittest.main()
