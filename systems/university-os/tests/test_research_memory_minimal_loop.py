"""R05: synthetic proof for the four-operation memory loop.

No personal store is read or written. Every case runs in a temporary
University OS data directory.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.context import ContextItem  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402
from university_os.protocol import context_packet  # noqa: E402


class ResearchMemoryMinimalLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-r05-memory-",
            dir=str(config.scratch_dir()),
        )
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.data_dir, with_adapters=False)

    def test_write_retrieve_and_context_injection(self):
        memory = self.svc.mem.create(
            "semantic",
            "合成对话记录：讨论模型调用与工具选择时，应先保存可复核的证据。",
            source="user",
            tags=["synthetic", "r05", "tool-selection"],
        )
        hits = self.svc.mem.retrieve("工具选择 证据")
        self.assertEqual([hit["id"] for hit in hits], [memory["id"]])

        self.svc.ctx.add(ContextItem(
            type="CONSTRAINT",
            content="合成测试要求：所有结论必须引用可复核证据。",
            domain="research",
            source="user",
        ))
        packet = context_packet.build(
            self.svc,
            "根据工具选择的合成对话，下一步怎么做？",
            domains=["research"],
            allow_sync=False,
            limit=4,
        )
        self.assertEqual(packet["schema"], "uos.agent_context.v1")
        self.assertIn(memory["id"], {
            item["id"] for item in packet["relevant_memory"]
        })

    def test_missing_data_and_invalid_inputs_are_explicit(self):
        self.assertEqual(self.svc.mem.retrieve("完全不存在的合成记忆"), [])
        with self.assertRaises(ValueError):
            self.svc.mem.create("semantic", "   ")
        with self.assertRaises(ValueError):
            self.svc.mem.create("unknown-tier", "合法内容")
        with self.assertRaises(ValueError):
            self.svc.mem.create("semantic", 123)  # type: ignore[arg-type]

    def test_forget_is_non_retrievable_but_auditable(self):
        memory = self.svc.mem.create(
            "episodic",
            "合成对话：临时记住会议地点在 A 楼。",
            source="user",
            tags=["synthetic", "forget"],
        )
        archived = self.svc.mem.archive(memory["id"])
        self.assertEqual(archived["status"], "ARCHIVED")
        self.assertEqual(self.svc.mem.retrieve("会议地点 A 楼"), [])
        self.assertIsNotNone(self.svc.mem.read(memory["id"]))

        packet = context_packet.build(
            self.svc,
            "会议地点在哪里？",
            allow_sync=False,
            limit=4,
        )
        self.assertNotIn(memory["id"], {
            item["id"] for item in packet["relevant_memory"]
        })

    def test_forget_after_missing_record_is_an_error_free_negative(self):
        self.assertIsNone(self.svc.mem.archive("mem_does_not_exist"))
        self.assertIsNone(self.svc.mem.read("mem_does_not_exist"))


if __name__ == "__main__":
    unittest.main()
