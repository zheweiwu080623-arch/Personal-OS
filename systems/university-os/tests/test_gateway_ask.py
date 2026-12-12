"""Agent Gateway（university_os/gateway.py 的 ask）—— 现状行为测试。

覆盖：空输入、成功调用、缺 Runtime、超时/非零退出、fallback 与 deterministic、
来源引用与证据/会话持久化、以及 relevant_context_request 的真实行为。
全部离线：mock runtime，不联网、不要凭据、不做外部写入。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, gateway          # noqa: E402
from university_os.context import ContextItem      # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402
from university_os.store import Collection         # noqa: E402


RUNTIME_LLM = {"kind": "llm-cmd", "available": True, "detail": "已配置 UNIVERSITY_OS_LLM_CMD"}
RUNTIME_NONE = {"kind": "none", "available": False, "detail": "没有可用的 Agent Runtime"}


class FakeCairn:
    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"schema": "cairn.state.tasks.v1", "count": 1,
                                     "tasks": [{"id": "c1", "title": "复习数学",
                                                "status": "todo", "due_at": "2026-10-15",
                                                "priority": 1}]}}


class GatewayBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-gw-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)
        self.svc.cairn = FakeCairn()
        self.svc.ctx.add(ContextItem(type="GOAL", content="本学期把数学基础打扎实",
                                     domain="academics", key="goal.math", source="user"))

    def convs(self):
        return Collection(gateway.conversations_path(self.svc.data_dir))

    def agent_evidence(self):
        return [r for r in self.svc.evidence.all() if r.get("source") == "agent-gateway"]


class TestGatewayAsk(GatewayBase):
    def test_blank_input_short_circuits(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_NONE)):
            out = gateway.ask(self.svc, "   ")
        self.assertEqual(out["status"], "runtime_unavailable")
        self.assertEqual(out["error"], "空问题")
        self.assertIsNone(out["answer"])
        self.assertEqual(out["agent_runtime"], "none")
        self.assertIsNone(self.convs().get(out["conversation_id"]), "空问题不该落库")
        self.assertEqual(self.agent_evidence(), [], "空问题不该落证据")

    def test_success_path_records_answer_sources_and_evidence(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_LLM)), \
                mock.patch.object(gateway, "_call_runtime",
                                  return_value={"ok": True, "text": "先复习数学，再背单词",
                                                "runtime": "llm-cmd"}):
            out = gateway.ask(self.svc, "我今天该做什么？")
        self.assertEqual(out["status"], "ok")
        self.assertIn("先复习数学", out["answer"])
        self.assertIn("cairn:tasks", out["relevant_sources"])
        self.assertTrue(out["evidence_ids"])
        conv = self.convs().get(out["conversation_id"])
        self.assertEqual(len(conv["turns"]), 1)
        self.assertEqual(conv["turns"][0]["status"], "ok")
        self.assertTrue(self.agent_evidence())

    def test_missing_runtime_returns_fallback_not_fake_answer(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_NONE)):
            out = gateway.ask(self.svc, "我今天该做什么？")
        self.assertEqual(out["status"], "runtime_unavailable")
        self.assertIsNone(out["answer"])
        self.assertEqual(out["fallback"]["kind"], "deterministic")
        self.assertIn("确定性摘要", out["fallback"]["answer"])
        self.assertEqual(out["error"], RUNTIME_NONE["detail"])

    def test_deterministic_answer_when_explicitly_allowed(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_NONE)):
            out = gateway.ask(self.svc, "我今天该做什么？", allow_deterministic=True)
        self.assertEqual(out["status"], "deterministic")
        self.assertIn("确定性摘要", out["answer"])

    def test_runtime_timeout_is_reported_as_unavailable(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_LLM)), \
                mock.patch.object(gateway, "_call_runtime",
                                  return_value={"ok": False, "runtime": "llm-cmd",
                                                "error": "Runtime 超过 180s 未返回（已放弃等待）"}):
            out = gateway.ask(self.svc, "hi")
        self.assertEqual(out["status"], "runtime_unavailable")
        self.assertIn("超过 180s", out["error"])
        self.assertIsNotNone(out["fallback"])

    def test_nonzero_exit_is_reported_not_silently_succeeded(self):
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_LLM)), \
                mock.patch.object(gateway, "_call_runtime",
                                  return_value={"ok": False, "runtime": "codex-cli",
                                                "error": "Codex CLI 没有返回可解析的消息（退出码 1）：x"}):
            out = gateway.ask(self.svc, "hi")
        self.assertEqual(out["status"], "runtime_unavailable")
        self.assertIn("退出码 1", out["error"])

    def test_prompt_carries_minimal_context_and_source_refs(self):
        captured = {}
        def fake_call(runtime, prompt, timeout):
            captured["prompt"] = prompt
            return {"ok": True, "text": "ok", "runtime": "llm-cmd"}
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_LLM)), \
                mock.patch.object(gateway, "_call_runtime", side_effect=fake_call):
            gateway.ask(self.svc, "我今天该做什么？")
        prompt = captured["prompt"]
        self.assertIn("cairn:tasks", prompt)
        self.assertIn("复习数学", prompt)        # 最小上下文带任务标题
        self.assertIn("数学基础打扎实", prompt)   # 带 GOAL 内容
        self.assertIn("用户问题：我今天该做什么？", prompt)

    def test_relevant_context_request_is_accepted_but_ignored(self):
        """现状：ask 接受 relevant_context_request 但实现里没用它。

        这不是要修的 bug，而是「未实现」的现状 —— 本测试把这条行为钉死，
        等将来真的实现动态上下文检索时再改。
        """
        captured = {}
        def fake_call(runtime, prompt, timeout):
            captured["prompt"] = prompt
            return {"ok": True, "text": "ok", "runtime": "llm-cmd"}
        with mock.patch.object(gateway, "detect_runtime", return_value=dict(RUNTIME_LLM)), \
                mock.patch.object(gateway, "_call_runtime", side_effect=fake_call):
            gateway.ask(self.svc, "hi", relevant_context_request="只看数学作业")
        self.assertNotIn("只看数学作业", captured["prompt"])


if __name__ == "__main__":
    unittest.main()
