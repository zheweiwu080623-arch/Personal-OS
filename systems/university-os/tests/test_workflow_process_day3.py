"""Disposable process-tree safety tests for Day 3."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import textwrap
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os.workflow_process import (  # noqa: E402
    process_alive, run_managed_process,
)


class TestWorkflowProcess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-proc-")
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.fixture = self.dir / "tree_fixture.py"
        self.fixture.write_text(textwrap.dedent("""
            import os, pathlib, subprocess, sys, time
            mode, pids_file = sys.argv[1], pathlib.Path(sys.argv[2])
            me = os.getpid()
            pids_file.write_text(str(me))
            if mode == "tree_forever":
                child = subprocess.Popen([sys.executable, __file__, "child_forever", str(pids_file) + ".child"])
                time.sleep(60)
            elif mode == "child_forever":
                grand = subprocess.Popen([sys.executable, __file__, "leaf_forever", str(pids_file) + ".grand"])
                time.sleep(60)
            elif mode == "leaf_forever":
                time.sleep(60)
            elif mode == "parent_exit_child":
                child = subprocess.Popen([sys.executable, __file__, "leaf_forever", str(pids_file) + ".child"])
                time.sleep(0.2)
            else:
                print("normal complete")
        """), encoding="utf-8")

    def test_normal_completion_is_verified(self):
        result = run_managed_process(
            [sys.executable, str(self.fixture), "normal", str(self.dir / "pids")],
            cwd=str(self.dir), timeout_sec=5,
        )
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["termination_confirmed"])
        self.assertEqual(result["termination_state"], "exited_verified")

    def test_timeout_terminates_descendants_and_verifies(self):
        result = run_managed_process(
            [sys.executable, str(self.fixture), "tree_forever", str(self.dir / "pids")],
            cwd=str(self.dir), timeout_sec=1,
        )
        self.assertTrue(result["timed_out"])
        self.assertTrue(result["termination_confirmed"], result)
        self.assertEqual(result["termination_state"], "force_terminated_verified")
        for suffix in ("", ".child", ".child.grand"):
            path = pathlib.Path(str(self.dir / "pids") + suffix)
            if path.exists():
                pid = int(path.read_text(encoding="utf-8").strip())
                self.assertFalse(process_alive(pid), f"descendant still alive: {pid}")

    def test_parent_exit_child_is_cleaned(self):
        result = run_managed_process(
            [sys.executable, str(self.fixture), "parent_exit_child", str(self.dir / "pids")],
            cwd=str(self.dir), timeout_sec=5,
        )
        self.assertTrue(result["termination_confirmed"], result)
        child_path = pathlib.Path(str(self.dir / "pids") + ".child")
        if child_path.exists():
            self.assertFalse(process_alive(int(child_path.read_text(encoding="utf-8").strip())))

    def test_cancellation_uses_the_same_verified_cleanup_path(self):
        cancel = threading.Event()
        result_holder = {}

        def target():
            result_holder["result"] = run_managed_process(
                [sys.executable, str(self.fixture), "tree_forever", str(self.dir / "cancel-pids")],
                cwd=str(self.dir), timeout_sec=30, cancel_event=cancel,
            )

        thread = threading.Thread(target=target)
        thread.start()
        time.sleep(0.4)
        cancel.set()
        thread.join(8)
        result = result_holder.get("result") or {}
        self.assertTrue(result.get("cancelled"), result)
        self.assertTrue(result.get("termination_confirmed"), result)
        self.assertEqual(result.get("termination_state"), "force_terminated_verified")

    def test_pid_identity_mismatch_is_not_alive(self):
        self.assertFalse(process_alive(2_147_483_647, 1))

    def test_output_is_bounded_and_marked(self):
        script = self.dir / "spam.py"
        script.write_text("print('x' * 10000)\n", encoding="utf-8")
        result = run_managed_process(
            [sys.executable, str(script)], cwd=str(self.dir),
            timeout_sec=5, output_limit=1024,
        )
        self.assertTrue(result["stdout_truncated"])
        self.assertLessEqual(len(result["stdout"].encode("utf-8")), 1024)


if __name__ == "__main__":
    unittest.main(verbosity=2)
