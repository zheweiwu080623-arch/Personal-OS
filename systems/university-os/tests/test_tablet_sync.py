"""Synthetic end-to-end tests for tablet-bridge-v0.1.

No real device or background worker is used.  ``FakeAdb`` implements only the
fixed command surface the production adapter is allowed to call.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, observations, tablet_sync  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402


class FakeAdb:
    def __init__(self, *, serial="SERIAL-A", state="device"):
        self.rows = [{"serial": serial, "state": state, "detail": "product:test"}]
        self.files: dict[str, bytes] = {}
        self.mtimes: dict[str, int] = {}
        self.clock = 1_700_000_000
        self.symlinks: list[str] = []
        self.extra_paths: list[str] = []
        self.readable = True
        self.pull_mode = "ok"
        self.pull_calls = 0

    def put(self, path: str, content: bytes) -> None:
        self.files[path] = content
        self.clock += 1
        self.mtimes[path] = self.clock

    def remove(self, path: str) -> None:
        self.files.pop(path, None)
        self.mtimes.pop(path, None)

    def move(self, old: str, new: str) -> None:
        content = self.files.pop(old)
        mtime = self.mtimes.pop(old)
        self.files[new] = content
        self.mtimes[new] = mtime

    def set_rows(self, rows: list[dict]) -> None:
        self.rows = rows

    def run(self, argv: list[str]) -> dict:
        if len(argv) >= 2 and argv[1] == "version":
            return self._ok("Android Debug Bridge version 1.0.41\n")
        if len(argv) >= 2 and argv[1] == "devices":
            lines = ["List of devices attached"]
            for row in self.rows:
                lines.append(f"{row['serial']}\t{row['state']} {row.get('detail', '')}")
            return self._ok("\n".join(lines) + "\n")
        if len(argv) >= 5 and argv[1] == "-s":
            if argv[3] == "pull":
                return self._pull(argv[4], pathlib.Path(argv[5]))
            if argv[3] == "shell":
                return self._shell(argv[4])
        return {"stdout": "", "stderr": "unexpected command", "exit_code": 2}

    def _shell(self, command: str) -> dict:
        if command == "getprop ro.build.version.release":
            return self._ok("13\n")
        if command == "getprop ro.build.version.sdk":
            return self._ok("33\n")
        if command.startswith("test -d "):
            return {"stdout": "", "stderr": "", "exit_code": 0 if self.readable else 1}
        if command.startswith("find "):
            if "-type l" in command:
                return self._ok("\x00".join(self.symlinks) + ("\x00" if self.symlinks else ""))
            paths = list(self.files) + list(self.extra_paths)
            return self._ok("\x00".join(paths) + ("\x00" if paths else ""))
        if command.startswith("stat -c"):
            path = _quoted_path(command)
            if path not in self.files:
                return {"stdout": "", "stderr": "not found", "exit_code": 1}
            return self._ok(f"{self.mtimes[path]}|{len(self.files[path])}\n")
        if command.startswith("sha256sum "):
            path = _quoted_path(command)
            if path not in self.files:
                return {"stdout": "", "stderr": "not found", "exit_code": 1}
            digest = hashlib.sha256(self.files[path]).hexdigest()
            return self._ok(f"{digest}  {path}\n")
        return {"stdout": "", "stderr": "unexpected shell command", "exit_code": 2}

    def _pull(self, remote: str, destination: pathlib.Path) -> dict:
        self.pull_calls += 1
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = self.files.get(remote, b"")
        if self.pull_mode == "interrupted":
            destination.write_bytes(content[: max(1, len(content) // 2)])
            return {"stdout": "", "stderr": "transport interrupted", "exit_code": 1}
        if self.pull_mode == "hash_mismatch":
            destination.write_bytes(b"different bytes")
            return self._ok("1 file pulled\n")
        destination.write_bytes(content)
        return self._ok("1 file pulled\n")

    @staticmethod
    def _ok(stdout: str) -> dict:
        return {"stdout": stdout, "stderr": "", "exit_code": 0}


class TabletBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-tablet-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.target = self.dir / "tablet-artifacts"
        self.adb = FakeAdb()
        self.adb.put("/sdcard/Documents/StarNote/a.pdf", b"alpha")
        self.adb.put("/sdcard/Documents/StarNote/b.pdf", b"bravo")
        self.adb.put("/sdcard/Documents/StarNote/c.txt", b"charlie")
        self.source = self._register()

    def _register(self, **overrides):
        config_row = {
            "schema": "tablet_sync_source.v1",
            "source_id": "tablet:test:starnote",
            "device_alias": "matepad",
            "device_id_ref": tablet_sync.device_ref("SERIAL-A"),
            "remote_root": "/sdcard/Documents/StarNote",
            "local_target": str(self.target),
            "enabled": True,
            "allowed_extensions": [".pdf", ".txt"],
            "adb_path": "/fake/adb",
            "max_file_bytes": 1024 * 1024,
            "max_files": 50,
            "max_depth": 3,
            "poll_interval_sec": 900,
            "task_mappings": [],
        }
        config_row.update(overrides)
        manager = tablet_sync.TabletSync(self.svc)
        record = manager.register_source(config_row)
        self.manager = tablet_sync.TabletSync(self.svc, runner=self.adb)
        return record

    def sync(self):
        return self.manager.sync([self.source["id"]], trigger_type="manual")

    def run_one(self):
        return self.sync()["runs"][0]

    def artifact_rows(self):
        return self.manager.artifacts.all()


class TestDiscoveryAndAuthorization(TabletBase):
    def test_no_device_unavailable(self):
        self.adb.set_rows([])
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.UNAVAILABLE)
        self.assertIn("NO_DEVICE", result["errors"][0])

    def test_unauthorized_device(self):
        self.adb.set_rows([{"serial": "SERIAL-A", "state": "unauthorized", "detail": ""}])
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.UNAUTHORIZED)

    def test_offline_device(self):
        self.adb.set_rows([{"serial": "SERIAL-A", "state": "offline", "detail": ""}])
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.UNAVAILABLE)

    def test_multiple_ambiguous_rows_fail_closed(self):
        self.adb.set_rows([
            {"serial": "SERIAL-A", "state": "device", "detail": ""},
            {"serial": "SERIAL-A", "state": "device", "detail": ""},
        ])
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.FAILED)
        self.assertIn("DEVICE_AMBIGUOUS", result["errors"][0])

    def test_discovery_reports_android_and_storage(self):
        result = self.manager.discover(adb_path="/fake/adb")
        self.assertEqual(result["status"], tablet_sync.SUCCESS)
        self.assertEqual(result["devices"][0]["android_version"], "13")
        self.assertTrue(result["devices"][0]["shared_storage_readable"])


class TestIncrementalSync(TabletBase):
    def test_synthetic_end_to_end_and_second_run_idempotent(self):
        first = self.run_one()
        self.assertEqual(first["status"], tablet_sync.SUCCESS)
        self.assertEqual((first["created"], first["transferred"], first["verified"]), (3, 3, 3))
        first_ids = {
            "artifacts": sorted(row["artifact_id"] for row in self.artifact_rows()),
            "versions": sorted(row["version_id"] for row in self.manager.versions.all()),
            "evidence": sorted(row["id"] for row in self.svc.evidence.query(source=self.source["id"])),
            "observations": sorted(row["id"] for row in self.manager.observations.all()),
        }
        self.assertEqual(len(first_ids["artifacts"]), 3)
        self.assertEqual(len(first_ids["versions"]), 3)
        self.assertEqual(len(first_ids["evidence"]), 3)
        self.assertEqual(len(first_ids["observations"]), 3)

        second = self.run_one()
        self.assertEqual(second["status"], tablet_sync.SUCCESS)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["transferred"], 0)
        self.assertEqual(second["deduplicated"], 3)
        second_ids = {
            "artifacts": sorted(row["artifact_id"] for row in self.artifact_rows()),
            "versions": sorted(row["version_id"] for row in self.manager.versions.all()),
            "evidence": sorted(row["id"] for row in self.svc.evidence.query(source=self.source["id"])),
            "observations": sorted(row["id"] for row in self.manager.observations.all()),
        }
        self.assertEqual(first_ids, second_ids)
        self.assertEqual(self.adb.pull_calls, 3)
        status = self.manager.status()
        self.assertEqual(status["sources"][0]["latest_run"]["status"], tablet_sync.SUCCESS)
        self.assertEqual(
            {row["change"] for row in status["sources"][0]["latest_run"]["changes"]},
            {"UNCHANGED"},
        )

    def test_same_path_content_change_creates_new_version(self):
        self.run_one()
        path = "/sdcard/Documents/StarNote/a.pdf"
        self.adb.put(path, b"alpha-v2")
        result = self.run_one()
        self.assertEqual(result["modified"], 1)
        artifact = next(row for row in self.artifact_rows()
                        if row["normalized_remote_path"] == "a.pdf")
        versions = [row for row in self.manager.versions.all()
                    if row["artifact_id"] == artifact["artifact_id"]]
        self.assertEqual(len(versions), 2)
        self.assertEqual(len({row["version_id"] for row in versions}), 2)
        for row in versions:
            self.assertTrue((self.target / row["local_blob_path"]).is_file())
            self.assertEqual(row["content_extraction_status"],
                             "CONTENT_EXTRACTION_REQUIRED")

    def test_created_modified_moved_missing_unchanged(self):
        self.adb.put("/sdcard/Documents/StarNote/f.pdf", b"foxtrot")
        self.run_one()
        root = "/sdcard/Documents/StarNote/"
        self.adb.put(root + "a.pdf", b"alpha-v2")
        self.adb.move(root + "b.pdf", root + "d.pdf")
        self.adb.remove(root + "f.pdf")
        self.adb.put(root + "e.pdf", b"echo")
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.SUCCESS)
        self.assertEqual(
            {
                "created": result["created"],
                "modified": result["modified"],
                "moved": result["moved"],
                "missing": result["missing"],
                "unchanged": result["unchanged"],
            },
            {"created": 1, "modified": 1, "moved": 1, "missing": 1, "unchanged": 1},
        )
        self.assertEqual(
            {row["change"] for row in result["changes"]},
            {"CREATED", "MODIFIED", "MOVED", "MISSING_AT_SOURCE", "UNCHANGED"},
        )
        old_b = next(row for row in self.artifact_rows()
                     if row["normalized_remote_path"] == "b.pdf")
        new_d = next(row for row in self.artifact_rows()
                     if row["normalized_remote_path"] == "d.pdf")
        self.assertEqual(old_b["moved_to_artifact_id"], new_d["artifact_id"])
        self.assertEqual(new_d["moved_from_artifact_id"], old_b["artifact_id"])

    def test_missing_keeps_local_blob_and_history(self):
        self.run_one()
        missing_path = "/sdcard/Documents/StarNote/b.pdf"
        artifact = next(row for row in self.artifact_rows()
                        if row["normalized_remote_path"] == "b.pdf")
        version = self.manager.versions.get(artifact["version_id"])
        local_blob = self.target / version["local_blob_path"]
        evidence_before = len(self.svc.evidence.query(source=self.source["id"]))
        self.adb.remove(missing_path)
        result = self.run_one()
        self.assertEqual(result["missing"], 1)
        self.assertTrue(local_blob.is_file())
        self.assertGreater(len(self.svc.evidence.query(source=self.source["id"])), evidence_before)
        refreshed = self.manager.artifacts.get(artifact["artifact_id"])
        self.assertTrue(refreshed["missing_at_source"])
        self.assertEqual(refreshed["version_id"], artifact["version_id"])

    def test_same_filename_different_paths_are_distinct_artifacts(self):
        self.adb.files.clear()
        self.adb.mtimes.clear()
        root = "/sdcard/Documents/StarNote/"
        self.adb.put(root + "one/report.pdf", b"same-name-a")
        self.adb.put(root + "two/report.pdf", b"same-name-b")
        self.run_one()
        rows = [row for row in self.artifact_rows() if row["filename"] == "report.pdf"]
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["artifact_id"], rows[1]["artifact_id"])
        self.adb.put(root + "one/report.pdf", b"same-name-a-v2")
        self.run_one()
        updated = self.manager.artifacts.get(rows[0]["artifact_id"])
        stable = self.manager.artifacts.get(rows[1]["artifact_id"])
        self.assertNotEqual(updated["version_id"], stable["version_id"])
        self.assertEqual(stable["content_hash"], hashlib.sha256(b"same-name-b").hexdigest())


class TestFailureAtomicity(TabletBase):
    def setUp(self):
        super().setUp()
        self.run_one()
        self.cursor = self.svc.sources.get(self.source["id"])["cursor"]
        self.path = "/sdcard/Documents/StarNote/a.pdf"
        self.adb.put(self.path, b"alpha-v2")

    def assert_failed_without_cursor_advance(self, result):
        self.assertIn(result["status"], {tablet_sync.PARTIAL, tablet_sync.FAILED})
        self.assertGreaterEqual(result["failed"], 1)
        current = self.svc.sources.get(self.source["id"])
        self.assertEqual(current["cursor"], self.cursor)
        artifact = next(row for row in self.artifact_rows()
                        if row["normalized_remote_path"] == "a.pdf")
        self.assertEqual(artifact["content_hash"], hashlib.sha256(b"alpha").hexdigest())

    def test_interrupted_transfer_does_not_advance_cursor(self):
        self.adb.pull_mode = "interrupted"
        self.assert_failed_without_cursor_advance(self.run_one())

    def test_hash_mismatch_does_not_advance_cursor(self):
        self.adb.pull_mode = "hash_mismatch"
        self.assert_failed_without_cursor_advance(self.run_one())

    def test_disk_write_failure_does_not_advance_cursor(self):
        with mock.patch("university_os.tablet_sync._atomic_commit_blob",
                        side_effect=OSError("disk write failed")):
            self.assert_failed_without_cursor_advance(self.run_one())

    def test_retry_after_failure_does_not_duplicate(self):
        self.adb.pull_mode = "hash_mismatch"
        self.run_one()
        self.adb.pull_mode = "ok"
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.SUCCESS)
        artifact = next(row for row in self.artifact_rows()
                        if row["normalized_remote_path"] == "a.pdf")
        versions = [row for row in self.manager.versions.all()
                    if row["artifact_id"] == artifact["artifact_id"]]
        self.assertEqual(len(versions), 2)
        evidence = self.svc.evidence.query(source=self.source["id"])
        import_evidence = [row for row in evidence if row["event"] == "artifact_imported"]
        self.assertEqual(len({row["dedup_key"] for row in import_evidence}), len(import_evidence))
        repeat = self.run_one()
        self.assertEqual(repeat["transferred"], 0)
        self.assertEqual(len(self.manager.versions.all()), 4)

    def test_corrupt_local_blob_is_quarantined_and_repaired(self):
        artifact = next(row for row in self.artifact_rows()
                        if row["normalized_remote_path"] == "a.pdf")
        version = self.manager.versions.get(artifact["version_id"])
        blob = self.target / version["local_blob_path"]
        blob.write_bytes(b"corrupt-local-copy")
        self.adb.put(self.path, b"alpha")
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.SUCCESS)
        self.assertEqual(result["transferred"], 1)
        self.assertEqual(result["verified"], 1)
        self.assertEqual(blob.read_bytes(), b"alpha")
        self.assertTrue(any((self.target / ".quarantine").iterdir()))
        self.assertEqual(
            len([row for row in self.manager.versions.all()
                 if row["artifact_id"] == artifact["artifact_id"]]),
            1,
        )


class TestPathSafety(TabletBase):
    def test_outside_root_and_control_path_are_rejected(self):
        self.adb.extra_paths = ["/sdcard/Documents/Other/secret.pdf"]
        self.adb.put("/sdcard/Documents/StarNote/bad\nname.pdf", b"bad")
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.PARTIAL)
        paths = {row["normalized_remote_path"] for row in self.artifact_rows()}
        self.assertNotIn("/sdcard/Documents/Other/secret.pdf", paths)
        self.assertFalse(any("bad" in path for path in paths))

    def test_symlink_fails_closed(self):
        self.adb.symlinks = ["/sdcard/Documents/StarNote/link.pdf"]
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.FAILED)
        self.assertEqual(self.adb.pull_calls, 0)
        self.assertEqual(self.artifact_rows(), [])


class TestObservationIntegration(TabletBase):
    def test_observation_is_retrievable_but_task_stays_open(self):
        task = self.svc.plan.add_task("Read exported note", priority=2)
        self._register(task_mappings=[{
            "pattern": "*.pdf",
            "task_ref": task["id"],
            "confidence": 0.88,
            "reason": "test-only explicit mapping",
        }])
        result = self.run_one()
        self.assertEqual(result["status"], tablet_sync.SUCCESS)
        rows = [row for row in self.manager.observations.all()
                if row.get("artifact_ref")]
        self.assertTrue(rows)
        self.assertTrue(all(row["version_ref"] for row in rows))
        self.assertTrue(all(row["source_run_ref"] for row in rows))
        self.assertTrue(any(row.get("task_candidate", {}).get("requires_confirmation")
                            for row in rows if row.get("task_candidate")))
        self.assertEqual(self.svc.plan.col("tasks").get(task["id"])["status"], "open")
        self.assertFalse(any(row.get("status") == observations.RESOLVED for row in rows))

    def test_status_contract_labels_polling_not_realtime(self):
        status = self.manager.status()
        self.assertEqual(status["schema"], "tablet_sync.v1")
        self.assertTrue(status["polling"]["real_time"] is False)
        self.assertEqual(status["polling"]["label"], "每 15 分钟检查一次")
        self.assertNotIn("serial", json.dumps(status).lower())


def _quoted_path(command: str) -> str:
    matches = re.findall(r"'([^']+)'", command)
    return matches[-1] if matches else ""


if __name__ == "__main__":
    unittest.main()
