import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pipeline
import relay


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    run_git(path, "init", "-b", "main")
    run_git(path, "config", "user.name", "Pipeline Test")
    run_git(path, "config", "user.email", "pipeline@example.invalid")
    run_git(path, "config", "core.autocrlf", "false")
    run_git(path, "config", "credential.helper", "")
    run_git(path, "config", "credential.interactive", "false")
    (path / "README.md").write_text("# fixture\n", encoding="utf-8")
    run_git(path, "add", "README.md")
    run_git(path, "commit", "-m", "fixture")


class PipelineSandbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        init_repo(self.repo)
        self.saved = {
            name: getattr(relay, name)
            for name in (
                "ROOT",
                "DB_PATH",
                "TASKS_DIR",
                "ARTIFACTS_DIR",
                "LOGS_DIR",
                "REPORTS_DIR",
                "ROOT_REPORTS_DIR",
                "WORKTREES_DIR",
                "CONTRACTS_DIR",
            )
        }
        relay.ROOT = self.root / "relay"
        relay.DB_PATH = relay.ROOT / "relay.sqlite3"
        relay.TASKS_DIR = relay.ROOT / "tasks"
        relay.ARTIFACTS_DIR = relay.ROOT / "artifacts"
        relay.LOGS_DIR = relay.ROOT / "logs"
        relay.REPORTS_DIR = relay.ROOT / "reports"
        relay.ROOT_REPORTS_DIR = relay.ROOT / "root-reports"
        relay.WORKTREES_DIR = relay.ROOT / "worktrees"
        relay.CONTRACTS_DIR = relay.ROOT / "contracts"

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(relay, name, value)
        self.temp.cleanup()

    def create_task(self, task_id: str, dependencies: list[str] | None = None) -> dict:
        return pipeline.create_task(
            task_id=task_id,
            title=task_id,
            objective=f"objective {task_id}",
            repository_id="fixture",
            source_repo=str(self.repo),
            dependencies=dependencies or [],
            acceptance_criteria=["must pass"],
            test_commands=[[sys.executable, "-c", "raise SystemExit(0)"]],
            constraints=["no network"],
            queue_id="unit",
            enabled=True,
        )


class PipelineStateTests(PipelineSandbox):
    def test_baseline_dirty_manifest_captures_current_working_tree(self):
        (self.repo / "dirty.txt").write_text("uncommitted\n", encoding="utf-8")
        task = self.create_task("A")

        manifest_path = pipeline.pipeline_root() / task["baseline_dirty_manifest_ref"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        self.assertFalse(manifest["clean"])
        self.assertEqual("agent_relay.pipeline_baseline_dirty.v1", manifest["schema"])
        self.assertEqual("dirty.txt", manifest["entries"][0]["path"])
        self.assertEqual(task["baseline_head"], manifest["head"])

    def test_dependency_gate_keeps_task_ready_but_unschedulable(self):
        self.create_task("A")
        self.create_task("B", ["A"])

        schedulable = pipeline._schedulable_implementation("unit")
        self.assertEqual(["A"], [task["task_id"] for task in schedulable])
        satisfied, waiting = pipeline.dependencies_satisfied(pipeline.get_task("B"))
        self.assertFalse(satisfied)
        self.assertEqual(["A:READY"], waiting)

    def test_security_gate_defaults_to_blocked(self):
        status = pipeline.security_status()
        self.assertEqual("SECURITY_BLOCKED", status["status"])
        self.assertFalse(status["os_path_sandbox"])
        self.assertFalse(status["auto_dsh_allowed"])

    def test_snapshot_includes_explicitly_allowed_ignored_tree(self):
        (self.repo / ".gitignore").write_text("/generated/\n", encoding="utf-8")
        run_git(self.repo, "add", ".gitignore")
        run_git(self.repo, "commit", "-m", "ignore generated")
        generated = self.repo / "generated" / "nested"
        generated.mkdir(parents=True)
        (generated / "evidence.json").write_text(
            '{"status": "PASS"}\n', encoding="utf-8"
        )
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "snapshot"
            manifest = pipeline.snapshot_worktree(
                self.repo,
                destination,
                include_paths=["generated"],
            )
            copied = (destination / "generated" / "nested" / "evidence.json")
            self.assertTrue(copied.is_file())
        self.assertEqual(
            ["generated/nested/evidence.json"],
            manifest["ignored_paths_included"],
        )
        baseline = pipeline.build_baseline_dirty_manifest(
            self.repo, "allowed-ignored", ["generated"]
        )
        self.assertEqual(
            ["generated/nested/evidence.json"],
            baseline["ignored_allowed_files"],
        )
        self.assertIn(
            "generated/nested/evidence.json",
            {entry["path"] for entry in baseline["entries"]},
        )

    def test_overlay_copies_ignored_files_only_when_allowed(self):
        (self.repo / ".gitignore").write_text("/generated/\n", encoding="utf-8")
        run_git(self.repo, "add", ".gitignore")
        run_git(self.repo, "commit", "-m", "ignore generated")
        generated = self.repo / "generated"
        generated.mkdir()
        (generated / "bundle.bin").write_bytes(b"fixed bundle")
        executor = self.root / "executor"
        init_repo(executor)

        manifest = pipeline.overlay_source_working_tree(
            self.repo,
            executor,
            include_paths=["generated"],
        )

        self.assertEqual(
            b"fixed bundle", (executor / "generated" / "bundle.bin").read_bytes()
        )
        self.assertEqual(
            ["generated/bundle.bin"], manifest["ignored_files_included"]
        )


class ReviewContractTests(unittest.TestCase):
    def test_redacts_windows_paths_with_either_separator(self):
        value = relay.redact_dsh_paths(
            "open D:/media/repo/file.txt and "
            "D:\\Personal\\repo\\file.txt"
        )
        self.assertNotIn("D:/Personal", value)
        self.assertNotIn("D:\\Personal", value)
        self.assertEqual(2, value.count("<path>"))

    def test_redacts_known_paths_containing_spaces(self):
        path = Path(tempfile.gettempdir()) / "personal-os-example.txt"
        value = pipeline.redact_known_paths(
            "report D:/media/repo%20example/example.txt",
            [path],
        )
        self.assertEqual("report <path>", value)

    def test_task_diff_uses_repository_relative_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline"
            final = root / "final"
            baseline.mkdir()
            final.mkdir()
            (baseline / "same.txt").write_text("same\n", encoding="utf-8")
            (final / "same.txt").write_text("same\n", encoding="utf-8")
            (final / "new.txt").write_text("new\n", encoding="utf-8")
            patch, changes = pipeline.task_diff(baseline, final)
        self.assertEqual(["new.txt"], [item["path"] for item in changes])
        self.assertIn("diff --git a/new.txt b/new.txt", patch)
        self.assertNotIn("review-bundles", patch)
        self.assertNotIn(str(Path(temp)), patch)

    def test_pass_requires_exact_criterion_evidence(self):
        task = {"task_id": "A", "acceptance_criteria": ["must pass"]}
        value = {
            "schema": "agent_relay.review_result.v2",
            "task_id": "A",
            "revision": 1,
            "snapshot_hash": "abc",
            "verdict": "PASS",
            "summary": "looks good",
            "findings": [],
            "tests_observed": ["test log"],
            "criteria_evidence": [],
        }
        with self.assertRaises(pipeline.PipelineError) as caught:
            pipeline.validate_review_result(
                value, task=task, revision=1, snapshot_hash="abc"
            )
        self.assertEqual("REVIEW_CONTRACT_INVALID", caught.exception.category)

    def test_review_normalizes_numbered_criteria_and_missing_schema_header(self):
        task = {"task_id": "A", "acceptance_criteria": ["must pass"]}
        value = {
            "task_id": "A",
            "revision": 1,
            "snapshot_hash": "abc",
            "verdict": "PASS",
            "summary": "checked",
            "findings": [],
            "tests_observed": ["test log"],
            "criteria_evidence": [
                {
                    "criterion": "1. must pass",
                    "status": "SATISFIED",
                    "evidence_refs": ["review-request.json"],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "review-request.json").write_text("{}\n", encoding="utf-8")
            result = pipeline.validate_review_result(
                value,
                task=task,
                revision=1,
                snapshot_hash="abc",
                bundle_root=root,
            )
        self.assertTrue(result["schema_inferred"])
        self.assertEqual("must pass", result["criteria_evidence"][0]["criterion"])

    def test_changes_required_needs_complete_finding(self):
        task = {"task_id": "A", "acceptance_criteria": ["must pass"]}
        value = {
            "schema": "agent_relay.review_result.v2",
            "task_id": "A",
            "revision": 1,
            "snapshot_hash": "abc",
            "verdict": "CHANGES_REQUIRED",
            "summary": "fix it",
            "findings": [{"severity": "HIGH"}],
            "tests_observed": ["test log"],
            "criteria_evidence": [
                {
                    "criterion": "must pass",
                    "status": "UNSATISFIED",
                    "evidence_refs": ["test log"],
                }
            ],
        }
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_review_result(
                value, task=task, revision=1, snapshot_hash="abc"
            )

    def test_codex_stream_allows_one_malformed_line_with_one_completion(self):
        stdout = (
            '{"type":"item.completed","item":{"id":"1"}}\n'
            '{"type":"item.completed","item":{"text":"truncated\n'
            '{"type":"turn.completed","turn":{"id":"t1"}}\n'
        )

        events, warning = pipeline._validate_codex_event_stream(stdout)

        self.assertEqual(2, len(events))
        self.assertEqual(1, warning["parse_error_count"])
        self.assertEqual(1, warning["turn_completed_count"])
        self.assertEqual("structured_turn_completed", warning["completion_evidence"])
        self.assertNotIn("truncated", json.dumps(warning))

    def test_codex_stream_rejects_two_malformed_lines(self):
        stdout = (
            '{"type":"item.completed"\n'
            '{"type":"item.completed"\n'
            '{"type":"turn.completed","turn":{"id":"t1"}}\n'
        )
        with self.assertRaises(pipeline.PipelineError) as caught:
            pipeline._validate_codex_event_stream(stdout)
        self.assertEqual("CODEX_EVENT_INVALID", caught.exception.category)


class PhaseAContractTests(unittest.TestCase):
    def test_phase_a_queue_is_exact_and_disabled(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "contracts"
            / "phase_a_task_queue.v1.json"
        )
        value = json.loads(path.read_text(encoding="utf-8"))
        tasks = {item["task_id"]: item for item in value["tasks"]}
        self.assertEqual(
            ["P0-001", "P0-002", "P0-003", "P0-004", "P0-005"],
            [item["task_id"] for item in value["tasks"]],
        )
        self.assertEqual([], tasks["P0-001"]["dependencies"])
        self.assertEqual([], tasks["P0-002"]["dependencies"])
        self.assertEqual(["P0-001", "P0-002"], tasks["P0-003"]["dependencies"])
        self.assertEqual(["P0-003"], tasks["P0-004"]["dependencies"])
        self.assertEqual(["P0-004"], tasks["P0-005"]["dependencies"])
        self.assertFalse(value["enabled"])
        self.assertTrue(value["approval_required"])


if __name__ == "__main__":
    unittest.main()
