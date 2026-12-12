"""M4 —— 行动链：pigeon.result.get（读执行回执）+ uos.receipt.append（回执落证据）。"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                        # noqa: E402
from university_os.orchestrator import build_services   # noqa: E402
from university_os.protocol import tools                # noqa: E402
from university_os.tools import PigeonAdapter           # noqa: E402


def make_fake_pigeon() -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp(prefix="uos-m4-pigeon-"))
    (root / "pigeon.py").write_text("# fake\n", encoding="utf-8")
    outbox = root / "outbox"
    outbox.mkdir()
    (outbox / "reply-20261014-120000-user_qq_com.eml.sent").write_text("x", encoding="utf-8")
    (outbox / "sendmail-20261014-121000-weekly.eml.sent").write_text("y", encoding="utf-8")
    return root


class TestReceiptLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-m4-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)

    def test_pigeon_result_get_reads_outbox(self):
        self.svc.pigeon = PigeonAdapter(pigeon_dir=make_fake_pigeon())
        result = tools.call(self.svc, "pigeon.result.get", {})
        self.assertTrue(result["ok"])
        self.assertTrue(result["data"]["available"])
        self.assertEqual(result["data"]["schema"], "pigeon.results.v1")
        self.assertEqual(result["data"]["count"], 2)
        self.assertTrue(all(r["executor"] == "pigeon" for r in result["data"]["receipts"]))

    def test_pigeon_result_get_offline_is_marked_unavailable(self):
        result = tools.call(self.svc, "pigeon.result.get", {})
        self.assertTrue(result["ok"])
        self.assertFalse(result["data"]["available"])

    def test_receipt_requires_approval_then_lands_as_evidence(self):
        blocked = tools.call(self.svc, "uos.receipt.append",
                             {"executor": "pigeon", "action_ref": "mail:abc",
                              "result": "sent", "raw_ref": "outbox/a.eml.sent"})
        self.assertTrue(blocked["blocked"])
        req_id = blocked["permission"]["request_id"]
        self.svc.gate.approve(req_id)

        done = tools.call(self.svc, "uos.receipt.append",
                          {"executor": "pigeon", "action_ref": "mail:abc",
                           "result": "sent", "raw_ref": "outbox/a.eml.sent",
                           "approval_id": req_id})
        self.assertTrue(done["ok"])
        ev_id = done["data"]["evidence_id"]
        recs = [r for r in self.svc.evidence.all() if r["event"] == "execution_receipt"]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["id"], ev_id)
        self.assertEqual(recs[0]["provenance"]["action_ref"], "mail:abc")
        self.assertEqual(recs[0]["confidence"], "LOW")

    def test_receipt_is_idempotent(self):
        # 同一个动作再来一条回执：不新增证据，只算"重复观察"。
        b1 = tools.call(self.svc, "uos.receipt.append",
                        {"executor": "pigeon", "action_ref": "mail:dup"})
        r1 = b1["permission"]["request_id"]
        self.svc.gate.approve(r1)
        tools.call(self.svc, "uos.receipt.append",
                   {"executor": "pigeon", "action_ref": "mail:dup", "approval_id": r1})
        n1 = len([r for r in self.svc.evidence.all() if r["event"] == "execution_receipt"])

        b2 = tools.call(self.svc, "uos.receipt.append",
                        {"executor": "pigeon", "action_ref": "mail:dup"})
        r2 = b2["permission"]["request_id"]
        self.svc.gate.approve(r2)
        again = tools.call(self.svc, "uos.receipt.append",
                           {"executor": "pigeon", "action_ref": "mail:dup",
                            "approval_id": r2})
        self.assertTrue(again["data"]["duplicate"])
        n2 = len([r for r in self.svc.evidence.all() if r["event"] == "execution_receipt"])
        self.assertEqual(n2, n1)


if __name__ == "__main__":
    unittest.main()
