import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import git_audit
import process_runner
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
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return result.stdout


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    run_git(path, "init", "-b", "main")
    run_git(path, "config", "user.name", "Relay Test")
    run_git(path, "config", "user.email", "relay@example.invalid")
    run_git(path, "config", "core.autocrlf", "false")
    run_git(path, "config", "credential.helper", "")
    run_git(path, "config", "credential.interactive", "false")


def commit_all(repo: Path, message: str = "fixture") -> str:
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", message)
    return run_git(repo, "rev-parse", "HEAD").strip()


def valid_audit(criterion: str = "must pass") -> dict:
    return {
        "schema": "agent_relay.audit.v1",
        "verdict": "PASS",
        "summary": "all checked",
        "findings": [],
        "tests_observed": ["fixture test"],
        "criteria_evidence": [
            {
                "criterion": criterion,
                "status": "SATISFIED",
                "evidence_refs": ["test-result-iter-0.json"],
            }
        ],
        "audit_complete": True,
        "artifact_retention_ok": True,
        "changed_file_count": 1,
        "head_pinned": True,
        "stash_entries": 0,
        "git_control_unchanged": True,
        "session_id": "session-test",
    }


class RelaySandbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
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
        relay.ROOT = self.root
        relay.DB_PATH = self.root / "relay.sqlite3"
        relay.TASKS_DIR = self.root / "tasks"
        relay.ARTIFACTS_DIR = self.root / "artifacts"
        relay.LOGS_DIR = self.root / "logs"
        relay.REPORTS_DIR = self.root / "reports"
        relay.ROOT_REPORTS_DIR = self.root / "root-reports"
        relay.WORKTREES_DIR = self.root / "worktrees"
        relay.CONTRACTS_DIR = self.root / "contracts"

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(relay, name, value)
        self.temp.cleanup()

    def make_task(self, repo: Path, criterion: str = "must pass") -> dict:
        return relay.create_task(
            "test objective",
            "test",
            ["no network"],
            [criterion],
            [sys.executable, "-c", "print('ok')"],
            source_repo=str(repo),
        )


class GitAuditTests(unittest.TestCase):
    def test_untracked_staged_unstaged_deleted_renamed_binary_and_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            out = root / "audit"
            init_repo(repo)
            (repo / "tracked.txt").write_text("base", encoding="utf-8")
            (repo / "delete.txt").write_text("delete me", encoding="utf-8")
            (repo / "rename-old.txt").write_text("rename me", encoding="utf-8")
            (repo / "binary.bin").write_bytes(b"old\x00binary")
            base = commit_all(repo)

            (repo / "tracked.txt").write_text("staged value", encoding="utf-8")
            run_git(repo, "add", "tracked.txt")
            (repo / "tracked.txt").write_text("staged plus unstaged", encoding="utf-8")
            (repo / "delete.txt").unlink()
            os.rename(repo / "rename-old.txt", repo / "rename-new.txt")
            (repo / "binary.bin").write_bytes(b"new\x00binary")
            (repo / "untracked.txt").write_text("untracked", encoding="utf-8")

            bundle = git_audit.build_audit_bundle(
                repo, task_id="audit_test", base_commit=base, output_dir=out
            )
            statuses = {item["status"][0] for item in bundle["changed_files"]}
            self.assertTrue({"A", "M", "D", "R"}.issubset(statuses))
            self.assertIn(
                "untracked.txt",
                {item["path"] for item in bundle["changed_files"]},
            )
            self.assertTrue(bundle["audit_complete"])
            patch = Path(bundle["patch_ref"]).read_text(
                encoding="utf-8", errors="replace"
            )
            self.assertIn("staged plus unstaged", patch)
            manifest = json.loads(
                Path(bundle["file_manifest_ref"]).read_text(encoding="utf-8")
            )
            paths = {item["path"] for item in manifest["files"]}
            self.assertIn("untracked.txt", paths)
            self.assertIn("rename-new.txt", paths)

    def test_symlink_classification_hashes_target_without_following_it(self):
        fake_path = mock.Mock()
        fake_path.lstat.return_value = mock.Mock(st_size=12)
        fake_path.is_symlink.return_value = True
        with mock.patch("git_audit.os.readlink", return_value="target.txt"):
            kind, digest, binary, size = git_audit.classify_file(fake_path)
        self.assertEqual(kind, "symlink")
        self.assertFalse(binary)
        self.assertEqual(size, len(os.fsencode("target.txt")))
        self.assertEqual(
            digest,
            __import__("hashlib").sha256(os.fsencode("target.txt")).hexdigest(),
        )
        fake_path.open.assert_not_called()

    def test_sensitive_changed_file_is_explicit_and_blocks_complete_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            out = root / "audit"
            init_repo(repo)
            (repo / "base.txt").write_text("base", encoding="utf-8")
            base = commit_all(repo)
            (repo / ".env").write_text("DUMMY=value\n", encoding="utf-8")
            bundle = git_audit.build_audit_bundle(
                repo, task_id="secret_test", base_commit=base, output_dir=out
            )
            self.assertFalse(bundle["audit_complete"])
            self.assertEqual(bundle["omissions"][0]["path"], ".env")

    def test_oversized_changed_file_is_hashed_but_blocks_complete_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            init_repo(repo)
            (repo / "large.txt").write_text("base", encoding="utf-8")
            base = commit_all(repo)
            (repo / "large.txt").write_text("x" * 32, encoding="utf-8")
            bundle = git_audit.build_audit_bundle(
                repo,
                task_id="size_test",
                base_commit=base,
                output_dir=root / "audit",
                max_file_bytes=8,
            )
            self.assertFalse(bundle["audit_complete"])
            entry = next(
                item
                for item in bundle["changed_file_manifest"]
                if item["path"] == "large.txt"
            )
            self.assertEqual(len(entry["sha256"]), 64)
            self.assertIn(
                "file_size_limit",
                {item["reason"] for item in bundle["omissions"]},
            )

    def test_ignored_files_are_enumerated_and_unexpected_ignored_content_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            init_repo(repo)
            (repo / ".gitignore").write_text(
                "secret_data.txt\ncache/\n",
                encoding="utf-8",
            )
            (repo / "tracked.txt").write_text("base\n", encoding="utf-8")
            base = commit_all(repo)
            (repo / "tracked.txt").write_text("changed\n", encoding="utf-8")
            (repo / "secret_data.txt").write_text(
                "unexpected ignored content\n",
                encoding="utf-8",
            )
            (repo / "cache").mkdir()
            (repo / "cache" / "payload.bin").write_bytes(b"\x00cache")
            bundle = git_audit.build_audit_bundle(
                repo,
                task_id="ignored_test",
                base_commit=base,
                output_dir=root / "audit",
            )
            ignored = {item["path"]: item for item in bundle["ignored_files"]}
            self.assertEqual(
                set(ignored),
                {"cache/payload.bin", "secret_data.txt"},
            )
            self.assertTrue(ignored["secret_data.txt"]["blocks_audit"])
            self.assertFalse(ignored["cache/payload.bin"]["blocks_audit"])
            self.assertFalse(ignored["secret_data.txt"]["content_included"])
            self.assertFalse(bundle["audit_complete"])
            self.assertEqual(
                {item["path"] for item in bundle["blocking_ignored_files"]},
                {"secret_data.txt"},
            )
            manifest = json.loads(
                Path(bundle["file_manifest_ref"]).read_text(encoding="utf-8")
            )
            self.assertEqual(
                set(item["path"] for item in manifest["ignored_files"]),
                {"cache/payload.bin", "secret_data.txt"},
            )
            self.assertEqual(
                manifest["ignored_files_policy"]["policy_version"],
                1,
            )

    def test_safe_ignored_cache_is_visible_but_non_blocking(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            init_repo(repo)
            (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
            (repo / "tracked.txt").write_text("base\n", encoding="utf-8")
            base = commit_all(repo)
            (repo / "tracked.txt").write_text("changed\n", encoding="utf-8")
            cache = repo / "__pycache__"
            cache.mkdir()
            (cache / "module.pyc").write_bytes(b"\x00bytecode")
            bundle = git_audit.build_audit_bundle(
                repo,
                task_id="safe_ignored_test",
                base_commit=base,
                output_dir=root / "audit",
            )
            self.assertEqual(
                [item["path"] for item in bundle["ignored_files"]],
                ["__pycache__/module.pyc"],
            )
            self.assertFalse(bundle["blocking_ignored_files"])
            self.assertTrue(bundle["audit_complete"])


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.task = {"task_id": "relay_test", "acceptance_criteria": ["must pass"]}
        self.test_pass = {"exit_code": 0, "timed_out": False}
        self.dsh_pass = {"exit_code": 0, "timed_out": False}
        self.events = [
            {
                "type": "status",
                "phase": "turn_end",
                "reason": {"kind": "completed"},
            },
            {"type": "final", "text": "{}"},
        ]

    def test_quality_gate_passes_only_with_complete_evidence(self):
        gate = relay.quality_gate(
            self.task, self.test_pass, self.dsh_pass, self.events, 0, valid_audit()
        )
        self.assertEqual(gate["status"], "PASS")

    def test_failed_or_timed_out_test_cannot_pass_even_if_dsh_passes(self):
        for result in (
            {"exit_code": 1, "timed_out": False},
            {"exit_code": 0, "timed_out": True},
        ):
            gate = relay.quality_gate(
                self.task, result, self.dsh_pass, self.events, 0, valid_audit()
            )
            self.assertEqual(gate["status"], "BLOCKED")

    def test_noop_change_cannot_pass_without_explicit_allowance(self):
        audit = valid_audit()
        audit["changed_file_count"] = 0
        gate = relay.quality_gate(
            self.task, self.test_pass, self.dsh_pass, self.events, 0, audit
        )
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertFalse(gate["checks"]["non_empty_change"])

    def test_artifact_retention_limit_blocks_pass(self):
        audit = valid_audit()
        audit["artifact_retention_ok"] = False
        gate = relay.quality_gate(
            self.task, self.test_pass, self.dsh_pass, self.events, 0, audit
        )
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertFalse(gate["checks"]["artifact_retention_ok"])

    def test_missing_final_or_turn_end_cannot_pass(self):
        for events in ([self.events[0]], [self.events[1]], []):
            gate = relay.quality_gate(
                self.task, self.test_pass, self.dsh_pass, events, 0, valid_audit()
            )
            self.assertEqual(gate["status"], "BLOCKED")

    def test_parse_errors_blocking_findings_and_missing_criteria(self):
        audit = valid_audit()
        audit["findings"] = [
            {
                "severity": "blocking",
                "path": "x",
                "issue": "bad",
                "required_fix": "fix",
            }
        ]
        audit["criteria_evidence"] = []
        gate = relay.quality_gate(
            self.task, self.test_pass, self.dsh_pass, self.events, 1, audit
        )
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertFalse(gate["checks"]["ndjson_no_parse_errors"])
        self.assertFalse(gate["checks"]["no_blocking_findings"])
        self.assertFalse(gate["checks"]["all_criteria_evidenced"])

    def test_invalid_json_fails_closed(self):
        with self.assertRaises(relay.RelayError):
            relay.extract_json_object("not json")
        with self.assertRaises(relay.RelayError):
            relay.extract_json_object(
                '```json\n{"schema":"agent_relay.audit.v1"}\n```'
            )
        with self.assertRaises(relay.RelayError):
            relay.extract_json_object(
                'example {"verdict":"PASS"} actual {"verdict":"CHANGES_REQUESTED"}'
            )

    def test_audit_requires_criteria_evidence(self):
        audit = valid_audit()
        audit.pop("criteria_evidence")
        with self.assertRaises(relay.RelayError):
            relay.validate_audit(audit)

    def test_audit_rejects_unknown_empty_and_contradictory_pass(self):
        audit = valid_audit()
        audit["extra"] = True
        with self.assertRaises(relay.RelayError):
            relay.validate_audit(audit)

    def test_timeout_config_fails_closed(self):
        with mock.patch.dict("os.environ", {"RELAY_DSH_TIMEOUT": "not-a-number"}):
            with self.assertRaises(relay.RelayError) as caught:
                relay.env_timeout("RELAY_DSH_TIMEOUT", 600)
        self.assertEqual(caught.exception.category, "INVALID_CONFIG")
        audit = valid_audit()
        audit["tests_observed"] = []
        with self.assertRaises(relay.RelayError):
            relay.validate_audit(audit)
        audit = valid_audit()
        audit["findings"] = [
            {
                "severity": "blocking",
                "path": "x",
                "issue": "bad",
                "required_fix": "fix",
            }
        ]
        with self.assertRaises(relay.RelayError):
            relay.validate_audit(audit)

    def test_terminal_status_exit_code_mapping(self):
        self.assertEqual(relay.status_exit_code("PASSED"), 0)
        self.assertEqual(relay.status_exit_code("FAILED"), 1)
        self.assertEqual(relay.status_exit_code("BLOCKED"), 2)
        self.assertEqual(relay.status_exit_code("NEEDS_USER"), 3)


class ProcessRunnerTests(unittest.TestCase):
    def test_timeout_terminates_child_process_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pid_file = root / "pids.txt"
            code = (
                "import subprocess,sys,time,pathlib;"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);"
                f"pathlib.Path({str(pid_file)!r}).write_text("
                "f'{__import__(\"os\").getpid()},{child.pid}',encoding='utf-8');"
                "time.sleep(30)"
            )
            result = process_runner.run_bounded_process(
                [sys.executable, "-c", code],
                cwd=root,
                stdout_path=root / "stdout.log",
                stderr_path=root / "stderr.log",
                timeout=1,
            )
            self.assertTrue(result["timed_out"])
            parent_pid, child_pid = [
                int(value) for value in pid_file.read_text(encoding="utf-8").split(",")
            ]
            self.assertFalse(relay.process_alive(parent_pid))
            self.assertFalse(relay.process_alive(child_pid))

    def test_process_logs_redact_common_credentials(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = "sk-" + "a" * 24
            result = relay.run_process(
                [
                    sys.executable,
                    "-c",
                    (
                        "print('authorization=Bearer top-secret-token');"
                        f"print({marker!r})"
                    ),
                ],
                root,
                root / "redaction",
                10,
            )
            self.assertNotIn(marker, result["stdout"])
            self.assertNotIn("top-secret-token", result["stdout"])
            stdout_text = Path(result["stdout_log"]).read_text(encoding="utf-8")
            self.assertNotIn(marker, stdout_text)
            self.assertIn("<redacted>", stdout_text)


class CodexIsolationTests(unittest.TestCase):
    def test_isolated_codex_config_keeps_secret_out_of_argv(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "codex-home"
            home.mkdir()
            (home / "config.toml").write_text(
                'model = "test-model"\n'
                'model_provider = "local"\n'
                '[model_providers.local]\n'
                'name = "local"\n'
                'base_url = "http://127.0.0.1:1/"\n'
                'wire_api = "responses"\n'
                'experimental_bearer_token = "dummy-token-not-real"\n',
                encoding="utf-8",
            )
            with mock.patch.dict("os.environ", {"CODEX_HOME": str(home)}):
                args, env = relay.codex_isolated_config()
            self.assertIn("--ignore-user-config", args)
            self.assertNotIn("dummy-token-not-real", " ".join(args))
            self.assertEqual(env["RELAY_CODEX_PROVIDER_TOKEN"], "dummy-token-not-real")


class StateAndWorktreeTests(RelaySandbox):
    def test_invalid_transition_is_rejected(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("a", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        with self.assertRaises(relay.RelayError) as caught:
            relay.transition(task["task_id"], "PASSED", "illegal")
        self.assertEqual(caught.exception.category, "INVALID_TRANSITION")

    def test_worktree_is_isolated_and_source_unchanged(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        before = git_audit.repository_state(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        worktree = Path(setup["worktree_path"])
        self.assertTrue((worktree / ".git").is_dir())
        remote = subprocess.run(
            ["git", "remote"],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            shell=False,
        )
        self.assertEqual(remote.stdout.strip(), "")
        (worktree / "a.txt").write_text("changed", encoding="utf-8")
        self.assertEqual((repo / "a.txt").read_text(encoding="utf-8"), "base")
        integrity = relay.verify_source_unchanged(task["task_id"])
        self.assertTrue(integrity["unchanged"])
        after = git_audit.repository_state(repo)
        self.assertEqual(before["head"], after["head"])
        self.assertEqual(before["status_sha256"], after["status_sha256"])

    def test_self_commit_in_task_checkout_is_detected(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        worktree = Path(setup["worktree_path"])
        run_git(worktree, "config", "user.name", "Relay Test")
        run_git(worktree, "config", "user.email", "relay@example.invalid")
        (worktree / "a.txt").write_text("changed", encoding="utf-8")
        run_git(worktree, "add", "a.txt")
        run_git(worktree, "commit", "-m", "self commit")
        with self.assertRaises(relay.RelayError) as caught:
            relay.verify_worktree_integrity(task["task_id"])
        self.assertEqual(caught.exception.category, "WORKTREE_INTEGRITY_FAILED")

    def test_stash_is_detected_in_task_checkout(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        worktree = Path(setup["worktree_path"])
        (worktree / "a.txt").write_text("stashed", encoding="utf-8")
        run_git(worktree, "stash", "push", "-u", "-m", "hidden")
        with self.assertRaises(relay.RelayError):
            relay.verify_worktree_integrity(task["task_id"])

    def test_git_control_mutation_is_detected(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        worktree = Path(setup["worktree_path"])
        run_git(worktree, "config", "--local", "alias.sneaky", "status")
        with self.assertRaises(relay.RelayError):
            relay.verify_worktree_integrity(task["task_id"])

    def test_write_preflight_create_read_delete(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        result = relay.preflight_workspace_write(
            task["task_id"], Path(setup["worktree_path"])
        )
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(
            list(Path(setup["worktree_path"]).glob(".relay-write-preflight-*"))
        )

    def test_write_preflight_denial_blocks_before_model(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        setup = relay.prepare_worktree(task["task_id"], repo)
        with mock.patch.object(
            relay.tempfile,
            "NamedTemporaryFile",
            side_effect=PermissionError("denied"),
        ):
            with self.assertRaises(relay.RelayError) as caught:
                relay.preflight_workspace_write(
                    task["task_id"], Path(setup["worktree_path"])
                )
        self.assertEqual(
            caught.exception.category, "WORKSPACE_PRECHECK_FAILED"
        )

    def test_dirty_source_is_refused_by_default(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        (repo / "dirty.txt").write_text("dirty", encoding="utf-8")
        task = self.make_task(repo)
        with self.assertRaises(relay.RelayError) as caught:
            relay.prepare_worktree(task["task_id"], repo)
        self.assertEqual(caught.exception.category, "DIRTY_SOURCE_REPO")

    def test_two_tasks_cannot_lease_same_repository(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        first = self.make_task(repo)
        second = self.make_task(repo)
        relay.prepare_worktree(first["task_id"], repo)
        relay.set_repo_lock_pid(first["task_id"], os.getpid())
        with self.assertRaises(relay.RelayError) as caught:
            relay.prepare_worktree(second["task_id"], repo)
        self.assertEqual(caught.exception.category, "REPO_BUSY")

    def test_release_repo_lock_allows_next_task(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        first = self.make_task(repo)
        second = self.make_task(repo)
        relay.prepare_worktree(first["task_id"], repo)
        relay.release_repo_lock(first["task_id"])
        setup = relay.prepare_worktree(second["task_id"], repo)
        self.assertTrue(Path(setup["worktree_path"]).exists())

    def test_recover_stale_lease_marks_blocked_and_releases_lock(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.prepare_worktree(task["task_id"], repo)
        relay.update_task_fields(
            task["task_id"],
            worker_pid=999999999,
            process_status="RUNNING",
        )
        relay.set_repo_lock_pid(task["task_id"], 999999999)
        recovered = relay.recover_task(task["task_id"])
        self.assertEqual(recovered["current_status"], "BLOCKED")
        self.assertEqual(
            relay.get_task(task["task_id"])["process_exit_code"],
            2,
        )
        self.assertTrue(Path(recovered["receipt"]).exists())
        self.assertTrue(Path(recovered["report"]).exists())
        with relay.connect() as connection:
            lock = connection.execute(
                "SELECT released_at FROM repo_locks WHERE task_id = ?",
                (task["task_id"],),
            ).fetchone()
        self.assertIsNotNone(lock["released_at"])

    def test_recover_fix_repairs_snapshot_without_changing_truth(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        snapshot = relay.task_snapshot_path(task["task_id"])
        snapshot.write_text("{}", encoding="utf-8")
        recovered = relay.recover_task(task["task_id"], fix_snapshot=True)
        self.assertEqual(recovered["current_status"], "BLOCKED")
        self.assertFalse(recovered["snapshot_mismatch_after"]["mismatch"])
        self.assertEqual(
            relay.get_task(task["task_id"])["status"],
            "BLOCKED",
        )

    def test_cancel_running_worker_marks_blocked_with_nonzero_exit(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.prepare_worktree(task["task_id"], repo)
        relay.transition(task["task_id"], "PLANNING", "test")
        creationflags = (
            subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        worker = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
            creationflags=creationflags,
        )
        try:
            relay.update_task_fields(
                task["task_id"],
                worker_pid=worker.pid,
                process_status="RUNNING",
            )
            relay.set_repo_lock_pid(task["task_id"], worker.pid)
            cancelled = relay.cancel_task(task["task_id"])
            self.assertEqual(cancelled["current_status"], "BLOCKED")
            self.assertEqual(cancelled["process_exit_code"], 2)
            self.assertFalse(relay.process_alive(worker.pid))
            self.assertTrue(Path(cancelled["receipt"]).exists())
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=10)

    def test_recover_reports_stale_heartbeat_without_auto_pass(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.prepare_worktree(task["task_id"], repo)
        relay.transition(task["task_id"], "PLANNING", "test")
        creationflags = (
            subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        worker = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
            creationflags=creationflags,
        )
        try:
            relay.update_task_fields(
                task["task_id"],
                worker_pid=worker.pid,
                process_status="RUNNING",
                last_heartbeat_at="2000-01-01T00:00:00+00:00",
            )
            with mock.patch.dict(
                "os.environ",
                {"RELAY_STALE_HEARTBEAT_SECONDS": "60"},
            ):
                recovered = relay.recover_task(task["task_id"])
            self.assertEqual(recovered["current_status"], "PLANNING")
            self.assertEqual(recovered["action"], "NO_ACTION")
            self.assertIn(
                "stale_worker_heartbeat",
                {item["kind"] for item in recovered["findings"]},
            )
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=10)

    def test_artifact_retention_blocks_without_deleting(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        artifacts = relay.task_paths(task["task_id"])["artifacts"]
        for index in range(3):
            (artifacts / f"large-{index}.bin").write_bytes(b"x" * 10)
        report = relay.artifact_retention_report(
            task["task_id"],
            max_total_bytes=1,
            max_log_bytes=1,
            max_files=1,
        )
        self.assertFalse(report["within_limits"])
        self.assertIn("task_total_bytes", report["violations"])
        self.assertTrue((artifacts / "large-0.bin").exists())

    def test_dsh_review_bundle_is_inside_checkout_and_relative(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        base = commit_all(repo)
        task = self.make_task(repo)
        relay.update_task_fields(
            task["task_id"],
            worktree_path=str(repo),
            source_repo=str(repo),
            base_commit=base,
            git_control_sha256=git_audit.git_control_fingerprint(repo)["sha256"],
        )
        (repo / "a.txt").write_text("changed", encoding="utf-8")
        out = self.root / "audit"
        snapshot = git_audit.build_audit_bundle(
            repo,
            task_id=task["task_id"],
            base_commit=base,
            output_dir=out,
        )
        safe_input, audit_path, stage_dir = relay.stage_dsh_review_inputs(
            relay.get_task(task["task_id"]),
            repo,
            snapshot,
            {
                "command": [sys.executable, "-c", "print('ok')"],
                "exit_code": 0,
                "timed_out": False,
                "passed": True,
                "artifact_refs": [],
            },
        )
        self.assertTrue(audit_path.is_relative_to(repo / ".git" / "relay-audit"))
        self.assertTrue(stage_dir.is_relative_to(repo / ".git" / "relay-audit"))
        self.assertNotIn("source_repo", safe_input["task"])
        self.assertNotIn("worktree_path", safe_input["task"])
        self.assertEqual(
            safe_input["audit_snapshot"]["file_manifest_ref"],
            "FILE_MANIFEST.json",
        )
        manifest = json.loads(
            (stage_dir / "FILE_MANIFEST.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["repository"], ".")
        prompt = relay.dsh_prompt(
            safe_input["task"],
            audit_path.relative_to(repo),
        )
        self.assertNotIn(str(repo), prompt)
        self.assertNotIn(
            str(repo),
            audit_path.read_text(encoding="utf-8"),
        )
        self.assertIn(".git/relay-audit/iter-0/audit-input.json", prompt)

    def test_relay_git_root_supports_isolated_clone(self):
        foreign = self.root / "relay-source-clone"
        run_git(
            self.root,
            "clone",
            "--no-hardlinks",
            str(Path(__file__).resolve().parents[3]),
            str(foreign),
        )
        task = self.make_task(foreign)
        setup = relay.prepare_worktree(task["task_id"], foreign)
        self.assertEqual(
            Path(setup["source_repo"]).resolve(),
            foreign.resolve(),
        )
        self.assertTrue(Path(setup["worktree_path"]).is_dir())

    def test_interrupted_review_is_blocked_not_passed(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        task_id = task["task_id"]
        relay.transition(task_id, "PLANNING", "test")
        relay.transition(task_id, "IMPLEMENTING", "test")
        relay.transition(task_id, "TESTING", "test")
        relay.transition(task_id, "REVIEWING", "test")
        relay.update_task_fields(
            task_id, worker_pid=999999999, process_status="RUNNING"
        )
        result = relay.recover_task(task_id)
        self.assertEqual(result["current_status"], "BLOCKED")
        self.assertNotEqual(result["current_status"], "PASSED")

    def test_background_launch_records_pid_and_status_metadata(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.prepare_worktree(task["task_id"], repo)

        class FakeProcess:
            pid = 4242

        with mock.patch.object(
            relay.subprocess, "Popen", return_value=FakeProcess()
        ):
            started = relay.start_task(
                task["task_id"],
                repo=repo,
                background=True,
                allow_dirty_base=False,
                max_revisions=0,
            )
        stored = relay.get_task(task["task_id"])
        self.assertEqual(started["status"], "BACKGROUND_STARTED")
        self.assertEqual(stored["worker_pid"], 4242)
        self.assertEqual(stored["process_status"], "STARTING")
        self.assertTrue(Path(started["log"]).exists())
        self.assertFalse(relay.snapshot_mismatch(task["task_id"])["mismatch"])


class ReportTests(RelaySandbox):
    def test_final_report_traces_quality_worktree_and_evidence(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        base = commit_all(repo)
        task = self.make_task(repo)
        task_id = task["task_id"]
        relay.update_task_fields(
            task_id,
            source_repo=str(repo),
            worktree_path=str(self.root / "worktrees" / task_id),
            branch_name=f"relay/{task_id}",
            base_commit=base,
            worker_pid=777,
            process_status="EXITED",
            quality_status="PASS",
        )
        test_path = (
            relay.task_paths(task_id)["artifacts"] / "test-result-iter-0.json"
        )
        test_path.write_text(
            json.dumps({"exit_code": 0, "passed": True}), encoding="utf-8"
        )
        relay.append_artifact(task_id, test_path)
        gate_path = (
            relay.task_paths(task_id)["artifacts"] / "quality-gate-iter-0.json"
        )
        gate_path.write_text(
            json.dumps({"status": "PASS", "checks": {"fixture": True}}),
            encoding="utf-8",
        )
        relay.append_artifact(task_id, gate_path)
        report = relay.write_final_report(task_id)
        text = report.read_text(encoding="utf-8")
        self.assertIn(base, text)
        self.assertIn(f"relay/{task_id}", text)
        self.assertIn("quality-gate-iter-0.json", text)
        self.assertIn("Hard quality gate", text)

    def test_report_does_not_overwrite_global_final_report(self):
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.ROOT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        relay.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        global_root = relay.ROOT_REPORTS_DIR / "FINAL_REPORT.md"
        global_local = relay.REPORTS_DIR / "FINAL_REPORT.md"
        global_root.write_text("user root report", encoding="utf-8")
        global_local.write_text("user local report", encoding="utf-8")
        relay.write_final_report(task["task_id"])
        self.assertEqual(global_root.read_text(encoding="utf-8"), "user root report")
        self.assertEqual(global_local.read_text(encoding="utf-8"), "user local report")
        self.assertTrue((relay.REPORTS_DIR / "INDEX.jsonl").exists())


class RunIntegrationTests(RelaySandbox):
    def make_prepared_task(self) -> tuple[dict, Path]:
        repo = self.root / "repo"
        init_repo(repo)
        (repo / "a.txt").write_text("base", encoding="utf-8")
        commit_all(repo)
        task = self.make_task(repo)
        relay.prepare_worktree(task["task_id"], repo)
        return task, repo

    @staticmethod
    def audit_with_transport(value: dict) -> dict:
        audit = dict(value)
        audit.update(
            {
                "dsh_exit_code": 0,
                "dsh_timed_out": False,
                "raw_final_text": "",
                "turn_end": {"kind": "completed"},
                "parse_errors": 0,
                "final_count": 1,
                "turn_end_count": 1,
                "audit_complete": True,
                "session_id": "session-test",
                "file_manifest_ref": "FILE_MANIFEST.json",
                "patch_ref": "patch.diff",
            }
        )
        return audit

    def test_changes_requested_triggers_codex_revision_and_reaudit(self):
        task, repo = self.make_prepared_task()
        changes = valid_audit()
        changes["verdict"] = "CHANGES_REQUESTED"
        changes["findings"] = [
            {
                "severity": "blocking",
                "path": "a.txt",
                "issue": "fix needed",
                "required_fix": "fix it",
            }
        ]
        first = self.audit_with_transport(changes)
        second = self.audit_with_transport(valid_audit())
        with mock.patch.object(relay, "invoke_codex") as codex, mock.patch.object(
            relay, "run_tests", return_value={"exit_code": 0, "timed_out": False, "passed": True}
        ), mock.patch.object(relay, "invoke_dsh", side_effect=[first, second]):
            result = relay.run_task(task["task_id"], repo, max_revisions=1)
        self.assertEqual(codex.call_count, 2)
        self.assertEqual(result["status"], "PASSED")
        self.assertEqual(result["process_exit_code"], 0)
        self.assertEqual(result["iteration"], 1)
        receipt_path = Path(result["worktree_path"]).parents[1] / "artifacts" / task["task_id"] / "agent_relay.receipt.v1.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        first_key = receipt["idempotency_key"]
        relay.export_receipt(task["task_id"])
        receipt_again = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt_again["idempotency_key"], first_key)
        self.assertEqual(receipt_again["schema"], "agent_relay.receipt.v1")
        self.assertEqual(receipt_again["status"], "PASSED")
        self.assertEqual(receipt_again["process_exit_code"], 0)

    def test_integrated_failed_test_cannot_become_passed(self):
        task, repo = self.make_prepared_task()
        audit = self.audit_with_transport(valid_audit())
        with mock.patch.object(relay, "invoke_codex"), mock.patch.object(
            relay, "run_tests", return_value={"exit_code": 1, "timed_out": False, "passed": False}
        ), mock.patch.object(relay, "invoke_dsh", return_value=audit):
            result = relay.run_task(task["task_id"], repo, max_revisions=1)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["process_exit_code"], 1)
        self.assertNotEqual(result["status"], "PASSED")
        receipt_path = (
            relay.task_paths(task["task_id"])["artifacts"]
            / "agent_relay.receipt.v1.json"
        )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "FAILED")
        self.assertEqual(receipt["process_exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
