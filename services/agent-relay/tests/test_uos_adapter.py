import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uos_adapter


def receipt() -> dict:
    return {
        "schema": "agent_relay.receipt.v1",
        "receipt_id": "receipt_abc",
        "task_id": "relay_0123456789abcdef",
        "idempotency_key": "a" * 64,
        "base_commit": "b" * 40,
        "patch_ref": "artifacts/relay_0123456789abcdef/patch-iter-0.diff",
        "quality_status": {"status": "PASS"},
        "test_result": {
            "passed": True,
            "exit_code": 0,
            "artifact_refs": ["artifacts/test-result.json"],
        },
        "dsh_verdict": {
            "verdict": "PASS",
            "artifact_refs": ["artifacts/dsh-audit.json"],
        },
        "timestamp": "2026-10-31T00:00:00+00:00",
    }


class UOSAdapterTests(unittest.TestCase):
    def test_builds_pending_request_without_calling_uos(self):
        request = uos_adapter.build_request(receipt(), uos_task_ref="uos:task:demo")
        self.assertEqual(request["status"], "PENDING_USER_APPROVAL")
        self.assertEqual(request["tool"], "uos.receipt.append")
        self.assertEqual(request["action_ref"], "agent-relay:relay_0123456789abcdef")
        self.assertEqual(request["uos_task_ref"], "uos:task:demo")
        self.assertEqual(request["approval"]["level"], "YELLOW")
        self.assertEqual(request["arguments"]["status"], "completed")

    def test_task_id_and_action_ref_validation(self):
        value = receipt()
        value["task_id"] = "../escape"
        with self.assertRaises(uos_adapter.AdapterError):
            uos_adapter.build_request(value)

    def test_idempotent_write(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt_path = root / "receipt.json"
            receipt_path.write_text(json.dumps(receipt()), encoding="utf-8")
            first = uos_adapter.write_pending_request(
                receipt_path, output_dir=root / "outbox"
            )
            second = uos_adapter.write_pending_request(
                receipt_path, output_dir=root / "outbox"
            )
            self.assertEqual(first["status"], "CREATED")
            self.assertEqual(second["status"], "DUPLICATE")
            self.assertEqual(first["request_path"], second["request_path"])
            self.assertTrue(Path(first["request_path"]).exists())

    def test_request_hash_excludes_created_at(self):
        first = uos_adapter.build_request(
            receipt(), created_at="2026-11-01T00:00:00+00:00"
        )
        second = uos_adapter.build_request(
            receipt(), created_at="2026-11-01T00:00:09+00:00"
        )
        self.assertNotEqual(first["created_at"], second["created_at"])
        self.assertEqual(first["request_hash"], second["request_hash"])

    def test_cross_second_replay_is_duplicate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt_path = root / "receipt.json"
            receipt_path.write_text(json.dumps(receipt()), encoding="utf-8")
            with mock.patch.object(
                uos_adapter,
                "_utc_now",
                side_effect=[
                    "2026-11-01T00:00:00+00:00",
                    "2026-11-01T00:00:09+00:00",
                ],
            ):
                first = uos_adapter.write_pending_request(
                    receipt_path, output_dir=root / "outbox"
                )
                second = uos_adapter.write_pending_request(
                    receipt_path, output_dir=root / "outbox"
                )
            self.assertEqual(first["status"], "CREATED")
            self.assertEqual(second["status"], "DUPLICATE")
            self.assertEqual(
                first["request"]["request_hash"],
                second["request"]["request_hash"],
            )

    def test_concurrent_processes_create_one_record(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt_path = root / "receipt.json"
            outbox = root / "outbox"
            receipt_path.write_text(json.dumps(receipt()), encoding="utf-8")
            adapter = Path(__file__).resolve().parents[1] / "uos_adapter.py"
            processes = [
                subprocess.Popen(
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        str(adapter),
                        "--receipt",
                        str(receipt_path),
                        "--output-dir",
                        str(outbox),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    shell=False,
                )
                for _ in range(4)
            ]
            results = []
            for process in processes:
                stdout, stderr = process.communicate(timeout=30)
                self.assertEqual(process.returncode, 0, stderr)
                results.append(json.loads(stdout))
            self.assertEqual(
                sorted(item["status"] for item in results),
                ["CREATED", "DUPLICATE", "DUPLICATE", "DUPLICATE"],
            )
            records = list(outbox.rglob("*.json"))
            self.assertEqual(len(records), 1)


if __name__ == "__main__":
    unittest.main()
