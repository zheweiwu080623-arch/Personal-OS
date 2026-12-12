"""MCP read-only boundary tests.

These tests use a temporary data directory only. They never call the real
personal database, Cairn, or Pigeon.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                      # noqa: E402
from university_os.adapters.agent import manifest, mcp_server         # noqa: E402
from university_os.orchestrator import build_services                 # noqa: E402
from university_os.protocol import tools as tool_registry             # noqa: E402


class ReadOnlyBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-mcp-ro-",
                                               dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.normal = mcp_server.MCPServer(self.svc, agent="test-agent")
        self.read_only = mcp_server.MCPServer(self.svc, agent="test-agent", read_only=True)
        self._id = 0

    def rpc(self, server, method: str, params: dict | None = None):
        self._id += 1
        return server.handle({"jsonrpc": "2.0", "id": self._id,
                              "method": method, "params": params or {}})

    def tools(self, server) -> list[dict]:
        return self.rpc(server, "tools/list")["result"]["tools"]

    def call(self, server, name: str, arguments: dict | None = None, **extra):
        return self.rpc(server, "tools/call",
                        {"name": name, "arguments": arguments or {}, **extra})

    def call_ok(self, server, name: str, arguments: dict | None = None, **extra):
        resp = self.call(server, name, arguments, **extra)
        self.assertNotIn("error", resp, resp)
        return resp["result"]["structuredContent"]


class TestReadOnlySurface(ReadOnlyBase):
    def test_01_read_only_list_contains_only_audited_tools(self):
        listed = self.tools(self.read_only)
        names = [t["name"] for t in listed]
        self.assertEqual(names, manifest.read_only_tool_names())
        self.assertEqual(len(names), len(manifest.READ_ONLY_TOOL_ALLOWLIST))
        for name in manifest.READ_ONLY_TOOL_ALLOWLIST:
            self.assertIn(name, names)
        for forbidden in ("uos.session.start", "uos.session.finish", "uos.sync.run",
                          "uos.event.append", "uos.memory.propose", "uos.task.update",
                          "uos.receipt.append"):
            self.assertNotIn(forbidden, names)
        for tool in listed:
            self.assertFalse(tool["_meta"]["uos.writes"], tool["name"])
            self.assertEqual(tool["_meta"]["uos.permission"], "green")
            self.assertTrue(tool["annotations"]["readOnlyHint"])

    def test_02_read_only_calls_still_work(self):
        self.svc.plan.add_task("read-only smoke task")
        out = self.call_ok(self.read_only, "uos.task.list", {"status": "all"})
        self.assertTrue(out["ok"])
        self.assertEqual(out["data"]["count"], 1)
        state = self.call_ok(self.read_only, "uos.state.get")
        self.assertTrue(state["ok"])
        self.assertIn("freshness", state)

    def test_03_initialize_announces_read_only(self):
        resp = self.rpc(self.read_only, "initialize", {"protocolVersion": "2025-06-18"})
        result = resp["result"]
        self.assertTrue(result["_meta"]["uos.read_only"])
        self.assertIn("只读模式", result["instructions"])
        self.assertEqual(result["_meta"]["uos.tools"], len(manifest.read_only_tool_names()))


class TestReadOnlyDenial(ReadOnlyBase):
    def test_10_direct_write_call_is_denied_before_handler(self):
        called = []
        real = tool_registry.HANDLERS["uos.event.append"]

        def spy(svc, payload, ctx):
            called.append(payload)
            return {"ok": True}

        tool_registry.HANDLERS["uos.event.append"] = spy
        try:
            before = len(self.svc.events.all())
            resp = self.call(self.read_only, "uos.event.append",
                             {"event_type": "must_not_run"})
        finally:
            tool_registry.HANDLERS["uos.event.append"] = real
        self.assertEqual(resp["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(resp["error"]["data"]["kind"], "permission_denied")
        self.assertEqual(resp["error"]["data"]["mode"], "read-only")
        self.assertEqual(resp["error"]["data"]["reason"], "not_allowlisted")
        self.assertEqual(called, [], "denied call must not reach the handler")
        self.assertEqual(len(self.svc.events.all()), before)

    def test_11_direct_task_update_is_denied_without_approval_or_mutation(self):
        task = self.svc.plan.add_task("keep me")["id"]
        before_priority = self.svc.plan.col("tasks").get(task)["priority"]
        pending_before = len(self.svc.gate.pending())
        resp = self.call(self.read_only, "uos.task.update",
                         {"task_id": task, "fields": {"priority": "high"}})
        self.assertEqual(resp["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(len(self.svc.gate.pending()), pending_before)
        self.assertEqual(self.svc.plan.col("tasks").get(task)["priority"], before_priority)

    def test_12_unknown_tool_fails_closed_as_permission_error(self):
        resp = self.call(self.read_only, "uos.made.up", {})
        self.assertEqual(resp["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(resp["error"]["data"]["reason"], "unknown_tool")

    def test_13_ambiguous_metadata_fails_closed(self):
        real_specs = tool_registry.tool_specs
        cases = [("missing writes", lambda s: s.pop("writes", None)),
                 ("non-green", lambda s: s.update(permission="yellow"))]
        try:
            for label, mutate in cases:
                with self.subTest(case=label):
                    def patched():
                        rows = [dict(s) for s in real_specs()]
                        for row in rows:
                            if row["name"] == "uos.task.list":
                                mutate(row)
                        return rows
                    tool_registry.tool_specs = patched
                    names = [t["name"] for t in self.tools(self.read_only)]
                    self.assertNotIn("uos.task.list", names)
                    resp = self.call(self.read_only, "uos.task.list", {})
                    self.assertEqual(resp["error"]["code"], mcp_server.READ_ONLY_DENIED)
                    self.assertEqual(resp["error"]["data"]["reason"],
                                     "unsafe_or_missing_metadata")
        finally:
            tool_registry.tool_specs = real_specs

    def test_14_agent_context_cannot_sync_in_read_only_mode(self):
        resp = self.call(self.read_only, "uos.agent_context",
                         {"request": "today", "allow_sync": True})
        self.assertEqual(resp["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(resp["error"]["data"]["reason"], "argument_not_read_only")
        self.assertEqual(resp["error"]["data"]["argument"], "allow_sync")

    def test_15_agent_context_read_only_path_does_not_sync(self):
        out = self.call_ok(self.read_only, "uos.agent_context",
                           {"request": "today", "allow_sync": False})
        self.assertEqual(out["data"]["sync"]["synced"], [])
        self.assertFalse(out["data"]["sync"]["result"])

    def test_16_session_extension_writes_are_denied(self):
        before = len(self.svc.sessions.all())
        start = self.rpc(self.read_only, "uos/session/start", {"request": "x"})
        finish = self.rpc(self.read_only, "uos/session/finish",
                          {"session_id": "sess_nope"})
        self.assertEqual(start["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(finish["error"]["code"], mcp_server.READ_ONLY_DENIED)
        self.assertEqual(len(self.svc.sessions.all()), before)

    def test_17_denials_are_auditable(self):
        self.call(self.read_only, "uos.sync.run", {"policy": "SYNC_IF_STALE"})
        rec = self.svc.audit.tail(1)[0]
        self.assertEqual(rec["decision"], "blocked-read-only")
        self.assertEqual(rec["tool"], "uos.sync.run")
        self.assertEqual(rec["permission"], "read-only")
        self.assertEqual(rec["result"], "blocked")

    def test_18_tool_error_is_not_a_permission_error(self):
        resp = self.call(self.read_only, "uos.evidence.why",
                         {"task_id": "ext:cairn:task:missing"})
        self.assertNotIn("error", resp)
        self.assertTrue(resp["result"]["isError"])
        self.assertFalse(resp["result"]["structuredContent"]["ok"])
        self.assertIn("给 task_id 或 subject", resp["result"]["structuredContent"]["error"])

    def test_19_read_only_call_does_not_write_session_ledger(self):
        started = self.rpc(self.normal, "uos/session/start", {"request": "normal"})
        sid = started["result"]["session_id"]
        before = len(self.svc.sessions.get(sid)["tools_used"])
        self.call_ok(self.read_only, "uos.state.get", session=sid)
        after = len(self.svc.sessions.get(sid)["tools_used"])
        self.assertEqual(after, before, "read-only call must not be recorded as a session step")


class TestNormalModeCompatibility(ReadOnlyBase):
    def test_20_normal_mode_still_lists_and_calls_write_tools(self):
        names = [t["name"] for t in self.tools(self.normal)]
        self.assertEqual(len(names), len(tool_registry.TOOL_SPECS))
        self.assertIn("uos.event.append", names)
        before = len(self.svc.events.all())
        out = self.call_ok(self.normal, "uos.event.append",
                           {"event_type": "normal_mode_still_works"})
        self.assertTrue(out["ok"])
        self.assertEqual(len(self.svc.events.all()), before + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
