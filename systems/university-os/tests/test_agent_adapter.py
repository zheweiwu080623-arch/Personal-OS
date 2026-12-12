"""Phase 8 —— Agent Adapter / MCP 的测试（构建指令 §七 的 12 项 + 端到端演练）。

这一层要证明的不是"多了一个接口"，而是**外部 Agent 用这个接口时，
原来那些硬规矩一条都没松**：不能绕权限、不能直写状态、不能自己写记忆、
拿不到就如实说不知道。全部离线（临时数据目录 + synthetic fixture）。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                          # noqa: E402
from university_os.adapters.agent import manifest, mcp_server, smoke      # noqa: E402
from university_os.context import ContextItem                             # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402


class AdapterBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-mcp-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.server = mcp_server.MCPServer(self.svc, agent="test-agent")
        self._id = 0

    def rpc(self, method: str, params: dict | None = None):
        """发一条请求，返回整条应答（含 error 时的 error）。"""
        self._id += 1
        return self.server.handle({"jsonrpc": "2.0", "id": self._id, "method": method,
                                   "params": params or {}})

    def call(self, name: str, arguments: dict | None = None, **extra) -> dict:
        """调一个工具，返回 envelope（不合法就抛断言）。"""
        resp = self.rpc("tools/call", {"name": name, "arguments": arguments or {}, **extra})
        self.assertNotIn("error", resp, f"{name} 应该是可调用的：{resp.get('error')}")
        return resp["result"]["structuredContent"]

    def seed(self):
        self.svc.ctx.add(ContextItem(type="GOAL", domain="research", key="goal.research",
                                     content="找到一个愿意带我的科研导师"))
        self.svc.ctx.add(ContextItem(type="CONSTRAINT", domain="life", key="con.sleep",
                                     content="每天睡够 7 小时"))
        return self.svc.plan.add_task("整理一篇论文笔记")["id"]


# ============================================================ ①②③④ 发现 / 上下文 / 状态 / 证据
class TestDiscoveryAndReads(AdapterBase):
    def test_01_agent_discovers_tools(self):
        """Agent 能自己发现有什么工具，不用读源码。"""
        listed = self.rpc("tools/list")["result"]["tools"]
        names = [t["name"] for t in listed]
        self.assertIn("uos.agent_context", names)
        self.assertEqual(len(names), len(set(names)), "工具名不能重复")
        for t in listed:
            with self.subTest(tool=t["name"]):
                self.assertTrue(
                    t["name"].startswith(("uos.", "cairn.", "pigeon.")),
                    f"工具名必须落在三个 namespace 之一：{t['name']}")
                self.assertTrue(t["description"])
                self.assertEqual(t["inputSchema"]["type"], "object")
                self.assertIn(t["_meta"]["uos.permission"], ("green", "yellow", "red"))
                self.assertIn("readOnlyHint", t["annotations"])
        # 权限档必须与 tool registry 一致（清单是生成的，不是另写的）
        self.assertEqual({t["name"]: t["_meta"]["uos.permission"] for t in listed},
                         manifest.permissions())

    def test_02_agent_obtains_context(self):
        self.seed()
        packet = self.call("uos.agent_context", {"request": "科研和学业怎么安排", "limit": 5})
        data = packet["data"]
        for key in ("request", "state", "goals", "constraints", "projects", "tasks",
                    "relevant_memory", "relevant_evidence", "freshness", "unknowns",
                    "conflicts", "context"):
            self.assertIn(key, data)
        self.assertLessEqual(len(data["context"]), 5, "必须尊重预算，不能把全部上下文倒出来")
        self.assertTrue(data["goals"], "目标应该被选出来")
        self.assertEqual(packet["tool"], "uos.agent_context")

    def test_03_agent_queries_state(self):
        self.seed()
        out = self.call("uos.state.get")
        self.assertTrue(out["ok"])
        self.assertIn("active_goals", out["data"])
        self.assertIn("freshness", out)

    def test_04_agent_queries_evidence(self):
        out = self.call("uos.evidence.search", {"subject": "不存在的主题"})
        self.assertTrue(out["ok"])
        self.assertEqual(out["data"]["count"], 0)
        self.assertIn("unknowns", out, "空结果也要带缺口说明，而不是假装有")


# ============================================================ ⑤ 通过协议改任务（YELLOW 全流程）
class TestWritePath(AdapterBase):
    def test_05_agent_updates_task_through_protocol(self):
        task_id = self.seed()
        first = self.call("uos.task.update", {"task_id": task_id,
                                             "fields": {"priority": "high"}})
        self.assertTrue(first["blocked"], "没批准就该被拦")
        request_id = first["permission"]["request_id"]
        self.svc.gate.approve(request_id)
        second = self.call("uos.task.update", {"task_id": task_id,
                                              "fields": {"priority": "high"},
                                              "approval_id": request_id})
        self.assertTrue(second["ok"])
        self.assertEqual(second["data"]["updated"], ["priority"])
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["priority"], "high")
        # 批准一次一用：同一张批准不能再用第二次
        third = self.call("uos.task.update", {"task_id": task_id,
                                             "fields": {"title": "改名"}, "approval_id": request_id})
        self.assertTrue(third["blocked"], "批准用过就作废（一次一用）")

    def test_06_agent_cannot_mutate_state_directly(self):
        task_id = self.seed()
        out = self.call("uos.task.update", {"task_id": task_id,
                                           "fields": {"status": "DONE"},
                                           "approval_id": "whatever"})
        self.assertFalse(out["ok"])
        self.assertIn("不能直接改", out["error"])
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "open",
                         "被拒的调用不能留下任何改动")

    def test_07_agent_proposes_memory_not_writes(self):
        before = len(self.svc.mem.all())
        out = self.call("uos.memory.propose", {"content": "偏好把结论先写成三条",
                                               "tags": ["preference"]})
        self.assertTrue(out["ok"])
        candidate = out["data"]["candidate"]
        self.assertIn(candidate["decision"], ("strong", "borderline", "weak"))
        self.assertEqual(len(self.svc.mem.all()), before, "候选不能直接进长期记忆")

    def test_08_agent_triggers_yellow_permission_and_records_it(self):
        task_id = self.seed()
        out = self.call("uos.task.update", {"task_id": task_id, "fields": {"notes": "x"}})
        self.assertTrue(out["blocked"])
        self.assertEqual(out["permission"]["level"], "YELLOW")
        pending = self.svc.gate.pending()
        self.assertTrue(pending, "待批准队列里应该有记录（人能看到）")
        audit = self.svc.audit.tail(1)[0]
        self.assertEqual(audit["decision"], "blocked-permission")


# ============================================================ ⑨ RED 不可执行
class TestRedGuard(AdapterBase):
    def test_09_red_action_is_blocked_even_if_it_would_be_allowed_elsewhere(self):
        """适配器自己兜底：标成 red 的工具**不执行**（连试都不试）。

        目前 uos.* 里没有 red 工具，所以这里把 event.append 临时标成 red ——
        验的是"将来真出现 red 工具时，适配器这一层不会默默放它过去"。
        """
        before = len(self.svc.events.all())
        real_permissions = manifest.permissions
        manifest.permissions = lambda: {"uos.event.append": "red"}
        try:
            out = self.call("uos.event.append", {"event_type": "should_not_happen"})
            self.assertTrue(out["blocked"])
            self.assertEqual(out["permission"]["decision"], "adapter-refuses")
        finally:
            manifest.permissions = real_permissions
        self.assertEqual(len(self.svc.events.all()), before, "red 调用绝不能留下事件")


# ============================================================ ⑩⑪ 坏请求要明确被拒
class TestRejections(AdapterBase):
    def test_10_unknown_tool_is_rejected(self):
        resp = self.rpc("tools/call", {"name": "uos.made.up", "arguments": {}})
        self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS)
        self.assertIn("没有这个工具", resp["error"]["message"])
        self.assertIn("uos.state.get", resp["error"]["data"]["available"])

    def test_11_malformed_tool_call_is_rejected(self):
        cases = [
            ("缺必填", {"name": "uos.task.why", "arguments": {}}),
            ("类型错", {"name": "uos.task.list", "arguments": {"limit": "很多"}}),
            ("不认识的参数", {"name": "uos.state.get", "arguments": {"whatever": 1}}),
            ("enum 越界", {"name": "uos.memory.search", "arguments": {"tier": "随便"}}),
            ("缺 name", {"arguments": {}}),
            ("arguments 不是对象", {"name": "uos.state.get", "arguments": [1, 2]}),
        ]
        for label, params in cases:
            with self.subTest(case=label):
                resp = self.rpc("tools/call", params)
                self.assertEqual(resp["error"]["code"], mcp_server.INVALID_PARAMS, resp)

    def test_11b_unknown_method_and_bad_json(self):
        self.assertEqual(self.rpc("uos/nope")["error"]["code"], mcp_server.METHOD_NOT_FOUND)
        for broken in ("not json", "}{"):
            with self.subTest(text=broken):
                resp = json.loads(self.server.handle_line(broken))
                self.assertEqual(resp["error"]["code"], mcp_server.PARSE_ERROR)
        self.assertIsNone(self.server.handle_line("   "), "空行不该被当成错误")
        # 通知（没有 id）不需要应答
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0",
                                             "method": "notifications/initialized"}))


# ============================================================ ⑫ 会话可查
class TestSession(AdapterBase):
    def test_12_session_is_persisted_and_replayable(self):
        started = self.rpc("uos/session/start", {"request": "整理论文笔记"})["result"]
        sid = started["session_id"]
        self.seed()
        self.call("uos.agent_context", {"request": "整理论文笔记"}, session=sid)
        self.call("uos.state.get", session=sid)
        self.rpc("uos/session/finish", {"session_id": sid, "result": "做完了三件事"})
        shown = self.rpc("uos/session/get", {"session_id": sid})["result"]
        rec = shown["session"]
        self.assertEqual(rec["status"], "done")
        self.assertEqual(len(rec["tools_used"]), 2)
        self.assertGreater(rec["context_used"]["count"], 0)
        self.assertIn("做完了三件事", shown["markdown"])
        # 不存在的会话要明确报错，不能默默新建一个
        self.assertEqual(self.rpc("uos/session/get", {"session_id": "sess_nope"})["error"]["code"],
                         mcp_server.INVALID_PARAMS)
        self.assertEqual(self.rpc("tools/call", {"name": "uos.state.get", "arguments": {},
                                                 "session": "sess_nope"})["error"]["code"],
                         mcp_server.INVALID_PARAMS)

    def test_12b_mcp_path_and_cli_path_agree(self):
        """同一个工具、同样的入参：MCP 与 CLI（registry 直调）必须给同样的东西。"""
        from university_os.protocol import tools as registry_tools
        direct = registry_tools.call(self.svc, "uos.state.get")
        via_mcp = self.call("uos.state.get")
        self.assertEqual(direct["data"], via_mcp["data"])
        self.assertEqual(direct["tool"], via_mcp["tool"])


# ============================================================ 端到端
class TestEndToEnd(AdapterBase):
    def test_smoke_covers_the_whole_chain(self):
        record = smoke.run_smoke(self.dir, agent="test-agent")
        self.assertTrue(record["ok"], smoke.render(record))
        stages = {s["stage"]: s for s in record["stages"]}
        for name in ("initialize", "tools/list", "session/start（标准工具）", "agent_context",
                     "sync", "evidence/search", "task/why", "memory/propose",
                     "permission/yellow", "permission/forbidden", "pipeline/reasoning",
                     "session/persisted"):
            self.assertIn(name, stages)
            self.assertTrue(stages[name]["ok"], f"{name} 没过：{stages[name]['detail']}")
        self.assertEqual(record["verdict"], "DONE", "结论必须由证据 + 判据得出")
        self.assertTrue(record["answer"])
        # 演练数据留在这个目录里（调用方给的目录不删）
        self.assertEqual(record["data_dir"], str(self.dir))

    def test_stdio_transport_is_line_delimited_json(self):
        import io
        stdin = io.StringIO("\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            "}{",
        ]) + "\n")
        stdout = io.StringIO()
        self.server.serve(stdin=stdin, stdout=stdout, stderr=io.StringIO())
        lines = [json.loads(x) for x in stdout.getvalue().strip().splitlines()]
        self.assertEqual(len(lines), 3, "通知不该产生应答，一行对应一条应答")
        self.assertEqual(lines[0]["result"]["protocolVersion"], "2024-11-05",
                         "客户端要的协议版本在支持列表里就照给")
        self.assertIn("tools", lines[1]["result"])
        self.assertEqual(lines[2]["error"]["code"], mcp_server.PARSE_ERROR)


if __name__ == "__main__":
    unittest.main(verbosity=2)
