"""M1 —— cairn.* / pigeon.* 只读契约测试。

全部离线：不联网、不碰真实 Cairn/Pigeon。
验收点（milestones/phase-1.md）：
  1. 契约出现在工具清单里，且 writes:false；
  2. 每条有 input_schema（JSON Schema，type=object）；
  3. 适配器缺失/失败时返回结构化降级（available:false + 可读 reason），**永不抛异常**；
  4. 有测试断言这些工具没有写路径。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                   # noqa: E402
from university_os.orchestrator import build_services              # noqa: E402
from university_os.protocol import tools                           # noqa: E402


M1_TOOLS = (
    "cairn.health",
    "cairn.today",
    "cairn.tasks.list",
    "cairn.sources.status",
    "cairn.profile",
    "pigeon.status",
    "pigeon.budget",
)


class FakeCairn:
    def health(self):
        return {"ok": True, "pid": 123, "counts": {"tasks": 1}}

    def today(self):
        return {"ok": True, "date": "2026-10-14", "events": []}

    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"schema": "cairn.state.tasks.v1", "count": 1,
                                     "tasks": [{"id": "a", "title": "写 README",
                                                "status": "todo"}]}}

    def sources(self):
        return {"ok": True, "data": {"schema": "cairn.sources.status.v1",
                                     "connectors": [{"id": "email", "name": "邮箱"}],
                                     "canvas_watch": {"enabled": True}}}

    def profile(self):
        return {"ok": True, "data": {"schema": "cairn.profile.v1",
                                     "enabled": True, "keywords": ["TOEFL"]}}


class DeadCairn:
    def health(self):
        return {"ok": False, "error": "连接被拒绝"}


class FakePigeon:
    def status(self):
        return {"ok": True, "data": {"schema": "pigeon.status.v1", "running": True}}

    def budget(self):
        return {"ok": True, "data": {"schema": "pigeon.budget.v1", "daily_cny": 6.0}}


class TestM1Contracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-m1-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)

    def test_all_contracts_are_registered_read_only(self):
        names = set(tools.TOOL_NAMES)
        for name in M1_TOOLS:
            self.assertIn(name, names)
        specs = {s["name"]: s for s in tools.tool_specs()}
        for name in M1_TOOLS:
            s = specs[name]
            self.assertFalse(s["writes"], f"{name} 应该是只读")
            self.assertEqual(s["permission"], "green")
            self.assertEqual(s["input_schema"]["type"], "object")
            self.assertIs(s["input_schema"]["additionalProperties"], False)

    def test_offline_degrades_without_throwing(self):
        for name in M1_TOOLS:
            result = tools.call(self.svc, name, {})
            self.assertTrue(result["ok"], f"{name} 离线时应该照常返回，而不是抛异常")
            self.assertFalse(result["data"]["available"], f"{name} 离线时应报告不可用")
            self.assertTrue(result["unknowns"], f"{name} 离线时应带 unknown 说明")

    def test_happy_path_with_fake_adapters(self):
        self.svc.cairn = FakeCairn()
        self.svc.pigeon = FakePigeon()
        health = tools.call(self.svc, "cairn.health", {})
        self.assertTrue(health["ok"] and health["data"]["available"])
        self.assertEqual(health["data"]["pid"], 123)
        profile = tools.call(self.svc, "cairn.profile", {})
        self.assertEqual(profile["data"]["schema"], "cairn.profile.v1")
        sources = tools.call(self.svc, "cairn.sources.status", {})
        self.assertEqual(sources["data"]["schema"], "cairn.sources.status.v1")
        tasks = tools.call(self.svc, "cairn.tasks.list", {"status": "open"})
        self.assertTrue(tasks["data"]["available"])
        self.assertEqual(tasks["data"]["count"], 1)
        self.assertEqual(tasks["data"]["items"][0]["source"], "Cairn")
        pstat = tools.call(self.svc, "pigeon.status", {})
        self.assertEqual(pstat["data"]["schema"], "pigeon.status.v1")
        pbud = tools.call(self.svc, "pigeon.budget", {})
        self.assertEqual(pbud["data"]["daily_cny"], 6.0)

    def test_failure_is_structured_not_an_exception(self):
        self.svc.cairn = DeadCairn()
        result = tools.call(self.svc, "cairn.health", {})
        self.assertTrue(result["ok"])
        self.assertFalse(result["data"]["available"])
        self.assertIn("连接被拒绝", result["data"]["error"])


if __name__ == "__main__":
    unittest.main()
