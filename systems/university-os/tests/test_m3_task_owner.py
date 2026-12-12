"""M3 —— 任务 owner 收口（选项 A）测试。

决定（DECISIONS.md D7 → A）：
  * Cairn 是**任务权威**；`cairn.tasks.list` / `uos.cairn.tasks` 是只读快照；
  * University OS 只维护**自己的**任务（`uos.task.list`），并对任务做证据 + 评估；
  * 两者之间**绝不互相覆写**：读 Cairn 不会往 UOS 任务库写，UOS 也不会去改 Cairn。

这些不变量用测试锁死，防止将来有人图省事又搞出两份真相。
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


class FakeCairnWithTasks:
    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"schema": "cairn.state.tasks.v1", "count": 2,
                                     "tasks": [
                                         {"id": "c1", "title": "Cairn 任务一", "status": "todo"},
                                         {"id": "c2", "title": "Cairn 任务二", "status": "todo"},
                                     ]}}


class TestTaskOwner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-m3-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)

    def test_cairn_tasks_are_external_not_copied(self):
        self.svc.cairn = FakeCairnWithTasks()
        before = len(self.svc.plan.col("tasks").all())
        result = tools.call(self.svc, "cairn.tasks.list", {"status": "open"})
        self.assertEqual(result["data"]["count"], 2)
        for item in result["data"]["items"]:
            self.assertTrue(item["external"])
            self.assertEqual(item["source"], "Cairn")
        # 关键不变量：读外部任务绝不写进 UOS 本地任务库
        after = len(self.svc.plan.col("tasks").all())
        self.assertEqual(after, before, "读 Cairn 任务不应在 UOS 任务库里留下任何东西")

    def test_uos_task_list_contains_only_local_tasks(self):
        self.svc.plan.add_task("UOS 自己的任务")
        self.svc.cairn = FakeCairnWithTasks()
        local = tools.call(self.svc, "uos.task.list", {"status": "all"})
        self.assertEqual(local["data"]["count"], 1)
        item = local["data"]["items"][0]
        self.assertNotIn("external", item)
        self.assertNotIn("source", item)

    def test_uos_task_store_is_the_only_local_writer(self):
        # 契约层没有「往本地任务库塞外部任务」的路径：清点本地任务后调外部读，数量不变。
        self.svc.cairn = FakeCairnWithTasks()
        n0 = len(self.svc.plan.col("tasks").all())
        tools.call(self.svc, "uos.cairn.tasks", {"status": "open"})
        tools.call(self.svc, "cairn.tasks.list", {"status": "open"})
        self.assertEqual(len(self.svc.plan.col("tasks").all()), n0)


if __name__ == "__main__":
    unittest.main()
