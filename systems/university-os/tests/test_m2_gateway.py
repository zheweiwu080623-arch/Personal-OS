"""M2 —— 只读 Agent Gateway（uos.gateway.snapshot）测试。

验收点（MODULE_MIGRATION_PLAN M2）：
  一次调用同时拿到三个系统的只读状态；任一个来源不可用时，其余照常返回并如实标注。
全部离线：用假适配器，不联网。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                        # noqa: E402
from university_os.orchestrator import build_services   # noqa: E402
from university_os.protocol import tools                # noqa: E402


class FakeCairn:
    def health(self):
        return {"ok": True, "pid": 1, "counts": {"tasks": 3}}

    def today(self):
        return {"ok": True, "date": "2026-10-14", "events": [{"title": "课"}]}


class FakePigeon:
    def status(self):
        return {"ok": True, "data": {"running": True}}

    def budget(self):
        return {"ok": True, "data": {"daily_cny": 6.0}}


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-m2-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)

    def test_registered_read_only(self):
        spec = next(s for s in tools.tool_specs() if s["name"] == "uos.gateway.snapshot")
        self.assertFalse(spec["writes"])
        self.assertEqual(spec["permission"], "green")

    def test_offline_returns_uos_and_marks_others_unavailable(self):
        result = tools.call(self.svc, "uos.gateway.snapshot", {})
        self.assertTrue(result["ok"])
        data = result["data"]
        self.assertTrue(data["uos"]["available"])
        self.assertFalse(data["cairn"]["available"])
        self.assertFalse(data["pigeon"]["available"])
        self.assertTrue(any("cairn" in n for n in result["notes"]))

    def test_with_adapters_all_three_available(self):
        self.svc.cairn = FakeCairn()
        self.svc.pigeon = FakePigeon()
        result = tools.call(self.svc, "uos.gateway.snapshot", {})
        data = result["data"]
        self.assertTrue(data["cairn"]["available"])
        self.assertTrue(data["pigeon"]["available"])
        self.assertTrue(data["uos"]["available"])
        self.assertEqual(data["cairn"]["health"]["counts"]["tasks"], 3)
        self.assertEqual(data["pigeon"]["budget"]["daily_cny"], 6.0)

    def test_one_source_down_does_not_take_down_others(self):
        class HalfDeadPigeon(FakePigeon):
            def status(self):
                return {"ok": False, "error": "连接被拒绝"}

        self.svc.cairn = FakeCairn()
        self.svc.pigeon = HalfDeadPigeon()
        result = tools.call(self.svc, "uos.gateway.snapshot", {})
        data = result["data"]
        self.assertTrue(data["cairn"]["available"])
        self.assertTrue(data["pigeon"]["available"])          # 块级：至少 budget 可用
        self.assertFalse(data["pigeon"]["status"]["available"])
        self.assertEqual(data["pigeon"]["status"]["reason"], "连接被拒绝")


if __name__ == "__main__":
    unittest.main()
