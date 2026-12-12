"""Phase 9 —— Reliability & Integration Gate 的回归测试。

覆盖规格里点名的五组新测试：
  A 审批绑定与一次性授权（§三）
  B 事件来源真实性（§四）
  C 标准 MCP 会话工作流（§五）
  D Cairn 任务可用性与离线（§六）
  E 三种成本闸门状态（§七）

全部离线：临时数据目录 + 合成数据；不碰真实 personal/，不连真实 Cairn（除了明确标注的离线桩）。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, permissions                                 # noqa: E402
from university_os.adapters.agent import mcp_server                           # noqa: E402
from university_os.orchestrator import build_services                         # noqa: E402
from university_os.protocol import tools                                      # noqa: E402
from university_os.registry import ToolDescriptor                             # noqa: E402


class Phase9Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-p9-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.server = mcp_server.MCPServer(self.svc, agent="p9-test")

    # ---- 三条入口（统一工具入口 / 协议工具面 / MCP）----
    def register_write_tool(self, name: str = "test.write", level: str = "YELLOW"):
        calls: list[dict] = []
        self.svc.registry.register(
            ToolDescriptor(name=name, purpose="测试用写工具", risk_level=level,
                           permission_required=True, reversible=True, source="local"),
            lambda **kw: calls.append(kw) or {"ok": True, "echo": kw})
        return calls

    def via_registry(self, tool: str, payload: dict, approval: str | None = None) -> dict:
        out = self.svc.registry.invoke(tool, payload, agent="p9", approval_id=approval)
        return {"ok": bool(out.get("ok")), "blocked": bool(out.get("blocked")),
                "reason": out.get("reason") or "",
                "request_id": (out.get("permission") or {}).get("request_id")}

    def via_protocol(self, tool: str, payload: dict, approval: str | None = None) -> dict:
        args = dict(payload)
        if approval:
            args["approval_id"] = approval
        out = tools.call(self.svc, tool, args, agent="p9")
        return {"ok": bool(out.get("ok")), "blocked": bool(out.get("blocked")),
                "reason": out.get("reason") or "", "envelope": out,
                "request_id": (out.get("permission") or {}).get("request_id")}

    def via_mcp(self, tool: str, payload: dict, approval: str | None = None) -> dict:
        params = {"name": tool, "arguments": payload}
        if approval:
            params["approval_id"] = approval
        resp = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": params})
        env = resp["result"]["structuredContent"]
        return {"ok": bool(env.get("ok")), "blocked": bool(env.get("blocked")),
                "reason": env.get("reason") or "", "envelope": env,
                "request_id": (env.get("permission") or {}).get("request_id")}

    # ---- 通用流程：申请 → 批准 → 执行 ----
    def request_then_approve(self, path, tool: str, payload: dict) -> tuple[str, dict]:
        first = path(tool, payload)
        self.assertTrue(first["blocked"], f"未经批准就该被拦：{first}")
        rid = first["request_id"]
        self.assertTrue(rid, "被拦下时必须给出待批准记录 id")
        self.assertIsNotNone(self.svc.gate.approve(rid))
        return rid, first


# ============================================================ A · 审批绑定与一次性授权
class TestApprovalBinding(Phase9Base):
    def test_A1_same_action_only_once(self):
        calls = self.register_write_tool()
        rid, _ = self.request_then_approve(self.via_registry, "test.write", {"x": 1})
        ok = self.via_registry("test.write", {"x": 1}, approval=rid)
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(len(calls), 1)
        again = self.via_registry("test.write", {"x": 1}, approval=rid)
        self.assertTrue(again["blocked"], "同一个批准不能执行第二次")
        self.assertIn("用过", again["reason"])
        self.assertEqual(len(calls), 1, "第二次不能再碰到工具")

    def test_A2_changed_parameters_are_rejected(self):
        calls = self.register_write_tool()
        rid, _ = self.request_then_approve(self.via_registry, "test.write", {"x": 1})
        out = self.via_registry("test.write", {"x": 2}, approval=rid)
        self.assertTrue(out["blocked"], "换了参数就不是同一个动作")
        self.assertIn("另一个动作", out["reason"])
        self.assertEqual(calls, [])
        # 原动作仍然可以被执行（批准没有被这次拒绝消费掉）
        ok = self.via_registry("test.write", {"x": 1}, approval=rid)
        self.assertTrue(ok["ok"])

    def test_A3_changed_target_is_rejected(self):
        t1 = self.svc.plan.add_task("任务一")["id"]
        t2 = self.svc.plan.add_task("任务二")["id"]
        payload = {"task_id": t1, "fields": {"title": "改过的标题"}}
        rid, _ = self.request_then_approve(self.via_protocol, "uos.task.update", payload)
        other_target = self.via_protocol("uos.task.update",
                                        {"task_id": t2, "fields": {"title": "改过的标题"},
                                         "approval_id": rid})
        self.assertFalse(other_target["ok"], "换任务必须拒绝")
        self.assertEqual(self.svc.plan.col("tasks").get(t2)["title"], "任务二")
        other_value = self.via_protocol("uos.task.update",
                                       {"task_id": t1, "fields": {"title": "另一个标题"}})
        self.assertTrue(other_value["blocked"])
        self.assertEqual(self.svc.plan.col("tasks").get(t1)["title"], "任务一")
        ok = self.via_protocol("uos.task.update", {**payload, "approval_id": rid})
        self.assertTrue(ok["ok"])
        self.assertEqual(self.svc.plan.col("tasks").get(t1)["title"], "改过的标题")

    def test_A4_successful_run_leaves_no_orphan_pending(self):
        self.register_write_tool()
        self.assertEqual(self.svc.gate.pending(), [])
        first = self.via_registry("test.write", {"x": 1})
        self.assertEqual(len(self.svc.gate.pending()), 1)
        rid = first["request_id"]
        self.svc.gate.approve(rid)
        self.assertEqual(self.svc.gate.pending(), [], "批准后就不该再是 pending")
        ok = self.via_registry("test.write", {"x": 1}, approval=rid)
        self.assertTrue(ok["ok"])
        self.assertEqual(self.svc.gate.pending(), [],
                         "成功执行获批动作后不能再产生孤立 pending")

    def test_A5_reusing_used_approval_is_rejected(self):
        self.register_write_tool()
        rid, _ = self.request_then_approve(self.via_registry, "test.write", {"x": 1})
        self.assertTrue(self.via_registry("test.write", {"x": 1}, approval=rid)["ok"])
        for _ in range(3):
            out = self.via_registry("test.write", {"x": 1}, approval=rid)
            self.assertTrue(out["blocked"])
            self.assertEqual(self.svc.gate.col.get(rid)["status"], "used")

    def test_A6_re_approving_used_or_denied_record_is_refused(self):
        self.register_write_tool()
        rid, _ = self.request_then_approve(self.via_registry, "test.write", {"x": 1})
        self.assertTrue(self.via_registry("test.write", {"x": 1}, approval=rid)["ok"])
        self.assertIsNone(self.svc.gate.approve(rid), "已用掉的批准不能被重新批准（不复活）")
        self.assertEqual(self.svc.gate.col.get(rid)["status"], "used")
        # 被拒绝的批准同样不能复活
        second = self.via_registry("test.write", {"y": 1})
        rid2 = second["request_id"]
        self.assertIsNotNone(self.svc.gate.deny(rid2, reason="不同意"))
        self.assertIsNone(self.svc.gate.approve(rid2))
        self.assertEqual(self.svc.gate.col.get(rid2)["status"], "denied")
        self.assertTrue(self.via_registry("test.write", {"y": 1}, approval=rid2)["blocked"])

    def test_A6b_invalid_transition_is_audited(self):
        self.register_write_tool()
        rid, _ = self.request_then_approve(self.via_registry, "test.write", {"x": 1})
        self.assertTrue(self.via_registry("test.write", {"x": 1}, approval=rid)["ok"])
        self.svc.gate.approve(rid)                      # 想复活 → 应被拒且留痕
        decisions = [r["decision"] for r in self.svc.audit.tail(20)]
        self.assertIn("permission-invalid-transition", decisions)

    def test_A7_cross_tool_isolation_still_holds(self):
        self.register_write_tool("test.write.a")
        self.register_write_tool("test.write.b")
        rid, _ = self.request_then_approve(self.via_registry, "test.write.a", {})
        out = self.via_registry("test.write.b", {}, approval=rid)
        self.assertTrue(out["blocked"], "A 工具的批准不能放行 B 工具")
        self.assertTrue(self.via_registry("test.write.a", {}, approval=rid)["ok"])

    def test_A8_legacy_record_without_fingerprint_is_refused(self):
        """旧记录（没绑定动作）必须保守拒绝，而不是当作"万能批准"。"""
        rec = self.svc.gate.col.put({"id": "perm_legacy", "action": "update task fields",
                                     "tool": "uos.task.update", "level": "YELLOW",
                                     "status": "approved", "created_at": "2026-01-01T00:00:00+00:00"})
        check = self.svc.gate.check(rec["id"], permissions.action_fingerprint(
            tool="uos.task.update", target="t", params={"task_id": "t"}))
        self.assertFalse(check["ok"])
        self.assertIn("没有绑定", check["reason"])

    def test_A9_protocol_path_enforces_the_same_rules(self):
        t1 = self.svc.plan.add_task("P1")["id"]
        payload = {"task_id": t1, "fields": {"priority": "high"}}
        rid, _ = self.request_then_approve(self.via_protocol, "uos.task.update", payload)
        self.assertTrue(self.via_protocol("uos.task.update", payload, approval=rid)["ok"])
        replay = self.via_protocol("uos.task.update", payload, approval=rid)
        self.assertTrue(replay["blocked"], "协议工具面同样一次一用")
        self.assertEqual(self.svc.gate.pending(), [], "成功路径不留孤立 pending")

    def test_A9b_mcp_path_enforces_the_same_rules(self):
        t1 = self.svc.plan.add_task("M1")["id"]
        before = self.svc.plan.col("tasks").get(t1)["priority"]
        payload = {"task_id": t1, "fields": {"priority": "high"}}
        rid, _ = self.request_then_approve(self.via_mcp, "uos.task.update", payload)
        wrong = self.via_mcp("uos.task.update", {"task_id": t1, "fields": {"priority": "low"}},
                             approval=rid)
        self.assertTrue(wrong["blocked"], "MCP 路径同样按指纹校验")
        self.assertEqual(self.svc.plan.col("tasks").get(t1)["priority"], before,
                         "被拒的 MCP 调用不能改动任务")
        self.assertTrue(self.via_mcp("uos.task.update", payload, approval=rid)["ok"])
        self.assertTrue(self.via_mcp("uos.task.update", payload, approval=rid)["blocked"])
        self.assertEqual(self.svc.gate.pending(), [])


# ============================================================ B · 事件来源真实性
class TestEventSourceIntegrity(Phase9Base):
    def append(self, **payload) -> dict:
        return tools.call(self.svc, "uos.event.append", payload, agent="rogue-agent")

    def test_B1_agent_cannot_claim_to_be_the_user(self):
        before = len(self.svc.events.all())
        out = self.append(source="user", event_type="note", payload={"x": 1})
        self.assertFalse(out.get("ok"))
        self.assertIn("不能把事件记在", out.get("error") or "")
        self.assertEqual(len(self.svc.events.all()), before, "被拒的事件不能落盘")

    def test_B1b_agent_cannot_claim_git_or_email_or_device(self):
        for source in ("git:cairn", "email:export", "device:tablet", "cairn", "filesystem"):
            with self.subTest(source=source):
                out = self.append(source=source, event_type="something_happened")
                self.assertFalse(out.get("ok"), f"{source} 是保留来源，不能由 Agent 写")

    def test_B2_agent_cannot_assert_user_confirmed_done(self):
        task = self.svc.plan.add_task("需要用户确认的任务")["id"]
        self.svc.criteria.set(task, [{"kind": "user_confirmation"}])
        out = self.append(event_type="user_confirmed_done",
                          payload={"task": task, "note": "我确认完成了"})
        self.assertFalse(out.get("ok"))
        self.assertIn("事实类", out.get("error") or "")
        verdict = self.svc.evaluator.evaluate(task)
        self.assertNotEqual(verdict["verdict"], "DONE",
                            "不能靠写一条事件把任务判成完成")

    def test_B2b_agent_cannot_assert_commit_or_tests_events(self):
        for etype in ("commit_created", "tests_passed", "file_exists", "release_published"):
            with self.subTest(event_type=etype):
                out = self.append(event_type=etype)
                self.assertFalse(out.get("ok"))

    def test_B3_normal_agent_event_is_recorded_under_agent_source(self):
        out = self.append(source="my-own-note", event_type="tried_something",
                          payload={"detail": "试了 A 方案"})
        self.assertTrue(out.get("ok"), out)
        rec = out["data"]
        self.assertEqual(rec["source"], "agent:rogue-agent", "来源必须来自调用上下文")
        self.assertEqual(rec["actor"], "agent")
        self.assertEqual(rec["agent"], "rogue-agent")
        self.assertEqual(rec["payload"].get("claimed_label"), "my-own-note",
                         "自报标签保留，但不是权威来源")

    def test_B4_adapter_sources_are_not_rewritten(self):
        """真实同步路径写的事件，来源不能被这一层改写。"""
        from tests import fakes
        fixture = fakes.write_fixture(self.dir / "fixtures" / "git.json",
                                     [fakes.fake_git("abc123", "docs: 更新 README")])
        fakes.register_synthetic(self.svc, "git:test", "GIT", fixture)
        self.svc.sync.sync(["git:test"])
        adapter_events = [e for e in self.svc.events.all() if e.get("source") == "git:test"]
        self.assertTrue(adapter_events, "同步应该留下适配器来源的事件")
        self.assertTrue(all(e.get("actor") == "adapter" for e in adapter_events))
        evidence = self.svc.evidence.query(source_type="GIT")
        self.assertTrue(evidence)
        self.assertEqual(evidence[0]["source_type"], "GIT", "证据来源不被改写")

    def test_B5_timeline_and_replay_keep_agent_self_reports_separate(self):
        from university_os.protocol import timeline
        self.append(event_type="tried_something", payload={"detail": "agent 自述"})
        res = timeline.build(self.svc, "tried_something", days=1)
        agent_items = [i for i in res["items"] if str(i.get("source") or "").startswith("agent:")]
        self.assertTrue(all(i["source_type"] == "AGENT" for i in agent_items))
        # 时间线里不允许出现"agent 自述但被当成 GIT/EMAIL 等外部事实"的条目
        for item in res["items"]:
            if str(item.get("source") or "").startswith("agent:"):
                self.assertEqual(item["source_type"], "AGENT")
        replayed = self.svc.events.replay()
        self.assertIn("agent:rogue-agent", replayed["by_source"])
        stats = self.svc.events.stats()
        self.assertIn("agent", stats["by_actor"])

    def test_B6_agent_self_report_cannot_satisfy_evidence_criteria(self):
        """Agent 自述事件不产生证据 → 不能把需要证据的判据判成满足。"""
        task = self.svc.plan.add_task("需要证据的任务")["id"]
        self.svc.criteria.set(task, [{"kind": "commit_exists"}])
        self.assertTrue(self.append(event_type="agent_checked_repo")["ok"])
        verdict = self.svc.evaluator.evaluate(task)
        self.assertNotEqual(verdict["verdict"], "DONE")
        self.assertEqual(self.svc.evidence.query(task=task) or [], [])


# ============================================================ C · 标准 MCP 会话工作流
class TestStandardMcpSession(Phase9Base):
    """只用标准 MCP 生命周期（initialize / tools/list / tools/call）走一遍会话流程。"""

    def rpc(self, mid: int, method: str, params: dict | None = None) -> dict:
        return self.server.handle({"jsonrpc": "2.0", "id": mid, "method": method,
                                   "params": params or {}})

    def call_env(self, mid: int, name: str, args: dict | None = None) -> tuple[dict, dict]:
        """返回 (envelope, _meta)。"""
        resp = self.rpc(mid, "tools/call", {"name": name, "arguments": args or {}})
        self.assertNotIn("error", resp, f"{name} 不该报协议错：{resp.get('error')}")
        result = resp["result"]
        return result["structuredContent"], result["_meta"]

    def test_C1_session_tools_are_discoverable_via_tools_list(self):
        listed = self.rpc(1, "tools/list")["result"]["tools"]
        names = {t["name"] for t in listed}
        for want in ("uos.session.start", "uos.session.finish", "uos.session.get"):
            self.assertIn(want, names, f"{want} 必须出现在 tools/list 里")
        start = next(t for t in listed if t["name"] == "uos.session.start")
        self.assertEqual(start["inputSchema"]["type"], "object")
        self.assertIn("properties", start["inputSchema"])
        finish = next(t for t in listed if t["name"] == "uos.session.finish")
        self.assertIn("session_id", finish["inputSchema"]["required"])

    def test_C2_full_lifecycle_with_only_standard_calls(self):
        self.rpc(1, "initialize", {"protocolVersion": "2025-06-18",
                                   "clientInfo": {"name": "plain-client", "version": "1"}})
        listed = self.rpc(2, "tools/list")["result"]["tools"]
        self.assertTrue(any(t["name"] == "uos.session.start" for t in listed))

        task_id = self.svc.plan.add_task("标准客户端关心的任务")["id"]
        from university_os.context import ContextItem
        self.svc.ctx.add(ContextItem(type="GOAL", domain="projects", key="p9.goal",
                                     content="把今天该做的事做完，别拖到明天"))

        # 1) 开始会话（标准工具）
        env, meta = self.call_env(3, "uos.session.start", {"request": "看看今天该干什么"})
        self.assertTrue(env["ok"])
        sid = env["data"]["session_id"]
        self.assertEqual(meta["uos.session"], sid)

        # 2) 查询 Context Packet —— 不带 session 参数，应自动关联到活动会话
        packet, meta = self.call_env(4, "uos.agent_context", {"request": "看看今天该干什么"})
        self.assertTrue(packet["ok"])
        self.assertEqual(meta["uos.session"], sid)
        self.assertEqual(meta["uos.session_source"], "active")

        # 3) 查询任务
        tasks, _ = self.call_env(5, "uos.task.list", {"status": "open"})
        self.assertIn(task_id, [t["id"] for t in tasks["data"]["items"]])

        # 4) 查询 Evidence
        ev, _ = self.call_env(6, "uos.evidence.search", {"include_inactive": True})
        self.assertTrue(ev["ok"])
        self.assertIn("count", ev["data"])

        # 5) 执行一项安全的本地动作（只写自己的数据）
        proposed, _ = self.call_env(7, "uos.memory.propose",
                                    {"content": "标准客户端也会记账", "tags": ["meta"]})
        self.assertTrue(proposed["ok"])

        # 6) 保存结果（记一条决定）
        self.svc.sessions.record_decision(sid, "今天先做任务清单里第一件事")

        # 7) 查询会话
        shown, _ = self.call_env(8, "uos.session.get", {"session_id": sid})
        self.assertTrue(shown["ok"])
        summary = shown["data"]["summary"]
        self.assertGreaterEqual(summary["tools_used"], 5, "工具调用都该归到这次会话")
        self.assertGreater(summary["context_used"], 0, "上下文选择也要记进会话")
        self.assertGreaterEqual(summary["decisions"], 1)
        self.assertGreaterEqual(summary["memory_candidates"], 1, "记忆候选也要归到会话")
        self.assertIn("看看今天该干什么", shown["data"]["markdown"])
        self.assertIn("今天先做任务清单里第一件事", shown["data"]["markdown"])

        # 8) 结束会话
        fin, _ = self.call_env(9, "uos.session.finish",
                               {"session_id": sid, "result": "给出一条建议"})
        self.assertTrue(fin["ok"])
        self.assertEqual(fin["data"]["status"], "done")
        self.assertGreaterEqual(fin["data"]["tools_used"], summary["tools_used"],
                                "结束调用自己也记进这次会话")

        # 9) 没有会话信息时必须如实说明，而不是假装记好了
        after, meta = self.call_env(10, "uos.state.get")
        self.assertEqual(meta["uos.session"], "")
        self.assertEqual(meta["uos.session_source"], "none")
        self.assertTrue(any("没有关联任何会话" in n for n in after["notes"]),
                        "没有会话时要明确说明这条记录不在任何会话里")

    def test_C3_session_states_are_explicit(self):
        env, _ = self.call_env(1, "uos.session.start", {"request": "中途会断的会话"})
        sid = env["data"]["session_id"]
        # 未结束的会话要看得出来
        shown, _ = self.call_env(2, "uos.session.get", {"session_id": sid})
        self.assertEqual(shown["data"]["session"]["status"], "open")
        self.assertTrue(any("还没结束" in n for n in shown["notes"]))
        # 明确以 aborted 结束
        fin, _ = self.call_env(3, "uos.session.finish",
                               {"session_id": sid, "status": "aborted", "result": "被打断了"})
        self.assertEqual(fin["data"]["status"], "aborted")
        # 非法状态必须被拒
        bad = self.rpc(4, "tools/call", {"name": "uos.session.finish",
                                         "arguments": {"session_id": sid, "status": "whatever"}})
        self.assertEqual(bad["error"]["code"], -32602)
        # 不存在的会话要明确报错
        missing = self.rpc(5, "tools/call", {"name": "uos.session.get",
                                             "arguments": {"session_id": "sess_nope"}})
        self.assertTrue(missing["result"]["structuredContent"]["ok"] is False)

    def test_C4_extension_methods_are_not_the_only_path(self):
        started = self.rpc(1, "uos/session/start", {"request": "旧客户端"})["result"]
        sid = started["session_id"]
        self.assertIn("note", started, "扩展方法要自己说明它不是标准路径")
        shown, _ = self.call_env(2, "uos.session.get", {"session_id": sid})
        self.assertEqual(shown["data"]["session_id"], sid)
        self.assertEqual(len(self.svc.sessions.all()), 1, "两套入口共用同一个 Session Store")

    def test_C5_sessions_reuse_the_existing_store(self):
        self.call_env(1, "uos.session.start", {"request": "甲"})
        self.call_env(2, "uos.session.finish", {"session_id": self.server.active_session,
                                                "result": "完"})
        self.call_env(3, "uos.session.start", {"request": "乙"})
        self.assertEqual(len(self.svc.sessions.all()), 2)
        self.assertEqual(self.server.active_session,
                         self.svc.sessions.all()[-1]["id"])


# ============================================================ D · Cairn 任务
class FakeCairn:
    """只读桩：替代真实 Cairn（测试里绝不打真实网络）。"""

    def tasks_full(self, limit: int = 300) -> dict:
        """模拟 `/api/state`：带真 id 的那条路（真 Cairn 上 198/198 条都有 id）。"""
        if self.error:
            return {"ok": False, "error": self.error}
        items = []
        for i, t in enumerate(self._tasks[:limit]):
            row = dict(t)
            row.setdefault("id", f"id-{i + 1}")
            row.setdefault("tags", "")
            row.setdefault("notes", None)
            items.append(row)
        return {"ok": True, "data": {"count": len(items), "tasks": items}}

    def focus_sessions(self, limit: int = 100) -> dict:
        """模拟 `/api/state` 的 focus 列表（真实 Cairn 上这张表目前是空的）。"""
        if self.error:
            return {"ok": False, "error": self.error}
        rows = [dict(r) for r in (self._focus or [])][:limit]
        for i, r in enumerate(rows):
            r.setdefault("id", f"focus-{i + 1}")
        return {"ok": True, "data": {"count": len(rows), "sessions": rows}}

    def __init__(self, tasks=None, error: str = ""):
        self._tasks = tasks if tasks is not None else [
            {"title": "交一份作业", "status": "todo", "priority": 1,
             "due_at": "2026-10-20", "countdown": "还有 8 天", "level": "soon", "note": None},
            {"title": "给老师回信", "status": "todo", "priority": 2,
             "due_at": "2026-10-19", "countdown": "还有 7 天", "level": "soon", "note": "简短"},
        ]
        self.error = error
        self.calls: list[dict] = []
        self._focus: list[dict] = []

    def set_focus(self, rows: list[dict]) -> None:
        self._focus = list(rows)

    def tasks(self, status: str = "open", q: str = "", limit: int = 30) -> dict:
        self.calls.append({"status": status, "q": q, "limit": limit})
        if self.error:
            return {"ok": False, "error": self.error}
        return {"ok": True, "data": {"schema": "mcp.tasks.v1",
                                     "at": "2026-10-12T11:00:00Z",
                                     "count": len(self._tasks),
                                     "tasks": self._tasks[:limit]}}


class TestCairnTasks(Phase9Base):
    def test_D1_tool_is_discoverable(self):
        listed = self.server.handle({"jsonrpc": "2.0", "id": 1,
                                     "method": "tools/list"})["result"]["tools"]
        spec = next((t for t in listed if t["name"] == "uos.cairn.tasks"), None)
        self.assertIsNotNone(spec, "uos.cairn.tasks 必须在标准工具清单里")
        self.assertEqual(spec["_meta"]["uos.permission"], "green")
        self.assertIn("status", spec["inputSchema"]["properties"])
        self.assertFalse(spec["annotations"]["readOnlyHint"] is False)

    def test_D2_online_returns_external_tasks_with_provenance(self):
        self.svc.cairn = FakeCairn()
        out = tools.call(self.svc, "uos.cairn.tasks", {"status": "open", "limit": 5})
        self.assertTrue(out["ok"])
        data = out["data"]
        self.assertTrue(data["available"])
        self.assertEqual(data["source"], "Cairn")
        self.assertEqual(data["count"], 2)
        self.assertTrue(data["queried_at"])
        self.assertEqual(data["freshness"], "live")
        first = data["items"][0]
        self.assertTrue(first["external"])
        self.assertEqual(first["source"], "Cairn")
        self.assertTrue(first["id"].startswith("cairn:"))
        self.assertEqual(first["title"], "交一份作业")
        self.assertIn("id_basis", data)

    def test_D3_offline_is_explicit_not_empty(self):
        self.svc.cairn = FakeCairn(error="connection refused")
        out = tools.call(self.svc, "uos.cairn.tasks", {})
        self.assertTrue(out["ok"], "工具本身不该崩，要返回明确状态")
        self.assertFalse(out["data"]["available"])
        self.assertIn("connection refused", out["data"]["reason"])
        self.assertTrue(out["unknowns"], "必须带上'情况未知'的说明")
        self.assertIn("不等于", " ".join(out["unknowns"]))

    def test_D4_no_adapter_is_explicit(self):
        out = tools.call(self.svc, "uos.cairn.tasks", {})
        self.assertFalse(out["data"]["available"])
        self.assertIn("没有接 Cairn", out["data"]["reason"])
        self.assertIn("不等于", " ".join(out["unknowns"]))

    def test_D5_external_tasks_are_never_copied_locally(self):
        self.svc.cairn = FakeCairn()
        before = len(self.svc.plan.col("tasks").all())
        tools.call(self.svc, "uos.cairn.tasks", {"limit": 10})
        self.assertEqual(len(self.svc.plan.col("tasks").all()), before,
                         "外部任务不能被静默写成本地任务")
        listed = tools.call(self.svc, "uos.task.list", {"status": "all"})
        self.assertEqual(listed["data"]["count"], before)
        self.assertEqual(self.svc.evidence.query() or [], [], "只读快照不该产生证据")

    def test_D6_context_packet_separates_local_external_and_unknown(self):
        from university_os.protocol import context_packet
        self.svc.cairn = FakeCairn()
        self.svc.plan.add_task("本地任务（系统自己管）")
        packet = context_packet.build(self.svc, "今天该干什么", intent="morning",
                                     allow_sync=False)
        sources = packet["task_sources"]
        self.assertEqual(sources["local"]["count"], 1)
        self.assertEqual(sources["external"]["count"], 2)
        self.assertTrue(sources["external"]["available"])
        self.assertEqual(packet["external_tasks"]["source"], "Cairn")
        self.assertTrue(all(i["external"] for i in packet["external_tasks"]["items"]))
        self.assertEqual({t["title"] for t in packet["tasks"]}, {"本地任务（系统自己管）"},
                         "本地任务列表里不能混入外部任务")
        # 离线时：进入 unknowns，而不是"没有任务"
        self.svc.cairn = FakeCairn(error="offline")
        offline = context_packet.build(self.svc, "今天该干什么", intent="morning",
                                       allow_sync=False)
        self.assertFalse(offline["external_tasks"]["available"])
        self.assertTrue(any("不等于" in u for u in offline["unknowns"]))
        self.assertIn("不可用", context_packet.render(offline))

    def test_D7_irrelevant_request_does_not_call_cairn(self):
        fake = FakeCairn()
        self.svc.cairn = fake
        from university_os.protocol import context_packet
        context_packet.build(self.svc, "解释一下什么是哈希表", intent="unknown",
                             allow_sync=False)
        self.assertEqual(fake.calls, [], "不相干的请求不该去翻外部任务")

    def test_D8_local_evidence_and_evaluator_still_work(self):
        from tests import fakes
        task = self.svc.plan.add_task("本地证据任务")["id"]
        self.svc.criteria.set(task, [{"kind": "commit_exists"}])
        fixture = fakes.write_fixture(self.dir / "fixtures" / "git2.json",
                                     [fakes.fake_git("deadbeef", "feat: x", task=task)])
        fakes.register_synthetic(self.svc, "git:local", "GIT", fixture, task=task)
        self.svc.cairn = FakeCairn()
        self.svc.sync.sync(["git:local"])
        tools.call(self.svc, "uos.cairn.tasks", {})
        verdict = tools.call(self.svc, "uos.task.evaluate", {"task_id": task})
        self.assertEqual(verdict["data"]["verdict"], "DONE")


# ============================================================ E · 成本闸门（三态 + 隔离）
class TestCostGate(Phase9Base):
    def run_pipeline(self, *, execute: bool, actions=None):
        from university_os.protocol import pipeline
        return pipeline.run(self.svc, "把这周该做的事收一收", agent="p9",
                            execute=execute, actions=actions or
                            [{"action": "touched_file", "target": "notes.md",
                              "result": "success"}])

    def test_E1_verifiable_and_under_limit_allows_execution(self):
        from tests.fakes import FakeCostProvider
        provider = FakeCostProvider(cost_cny=1.0)
        self.svc.cost_provider = provider
        res = self.run_pipeline(execute=True)
        self.assertEqual(res.cost["status"], "ok")
        self.assertTrue(res.cost["allow_execute"])
        self.assertTrue(res.evidence_ids, "预算可核验且未超限时，动作应该真的执行")
        self.assertTrue(provider.calls, "闸门必须用注入的提供者")

    def test_E2_over_limit_blocks_execution(self):
        from tests.fakes import FakeCostProvider
        self.svc.cost_provider = FakeCostProvider(cost_cny=999.0)
        res = self.run_pipeline(execute=True)
        self.assertEqual(res.cost["status"], "over_limit")
        self.assertFalse(res.cost["allow_execute"])
        self.assertEqual(res.evidence_ids, [], "超限时不能留下任何执行证据")
        self.assertEqual(res.permission["decision"], "halted-cost-gate")
        step10 = next(s for s in res.steps if s["step"] == 10)
        self.assertIn("成本闸门拦下", step10["detail"])

    def test_E3_unverifiable_blocks_execution_but_not_advice(self):
        from tests.fakes import FakeCostProvider
        self.svc.cost_provider = FakeCostProvider(available=False,
                                                  reason="读不到用量记录")
        blocked = self.run_pipeline(execute=True)
        self.assertEqual(blocked.cost["status"], "unavailable")
        self.assertFalse(blocked.cost["allow_execute"])
        self.assertEqual(blocked.evidence_ids, [], "核验不了预算时保守拒绝执行")
        self.assertIn("成本无法核验", blocked.permission["reason"])
        # 纯建议模式：照常给建议，但要说清成本没核验
        advisory = self.run_pipeline(execute=False)
        self.assertTrue(advisory.recommendation)
        self.assertEqual(advisory.cost["status"], "unavailable")
        self.assertTrue(advisory.cost["allow_advisory"])
        self.assertIn("成本无法核验", advisory.cost["reason"])

    def test_E4_orchestrator_honours_all_three_states(self):
        from tests.fakes import FakeCostProvider
        # morning 意图会去要 cairn.today 这个工具；注册一个 GREEN 的替身让它"有动作可执行"
        self.svc.registry.register(ToolDescriptor(name="cairn.today", purpose="假今日视图",
                                                 risk_level="GREEN",
                                                 permission_required=False, source="cairn"),
                                   lambda **k: {"ok": True})
        from university_os.orchestrator import Orchestrator
        orc = Orchestrator(self.svc)

        self.svc.cost_provider = FakeCostProvider(cost_cny=0.5)
        ok = orc.handle("晨间简报", execute=True)
        self.assertIsNotNone(ok.executed, "预算可核验且未超限 → 正常执行")

        self.svc.cost_provider = FakeCostProvider(cost_cny=999.0)
        over = orc.handle("晨间简报", execute=True)
        self.assertEqual(over.permission["decision"], "halt")
        self.assertIsNone(over.executed)

        self.svc.cost_provider = FakeCostProvider(available=False, reason="没有用量记录")
        unknown = orc.handle("晨间简报", execute=True)
        self.assertEqual(unknown.permission["decision"], "blocked-cost-unverified")
        self.assertIsNone(unknown.executed, "核验不了预算 → 不执行")
        advisory = orc.handle("本周回顾一下")
        self.assertTrue(advisory.recommendation, "纯建议模式不受影响")

    def test_E5_gate_never_reads_the_local_session_dir_when_injected(self):
        """注入提供者后，默认的"本机会话日志"路径必须完全不被碰。"""
        from university_os import cost as cost_mod
        from tests.fakes import FakeCostProvider
        real = cost_mod.latest_session_file

        def boom(*a, **k):
            raise AssertionError("注入提供者时不该去读本机的 ~/.codex/sessions")

        cost_mod.latest_session_file = boom
        try:
            decision = cost_mod.gate(FakeCostProvider(cost_cny=1.0), limit_cny=35.0)
            self.assertEqual(decision["status"], "ok")
            decision2 = cost_mod.gate(FakeCostProvider(available=False), limit_cny=35.0)
            self.assertEqual(decision2["status"], "unavailable")
        finally:
            cost_mod.latest_session_file = real

    def test_E6_report_status_is_always_explicit(self):
        from university_os import cost as cost_mod
        from tests.fakes import FakeCostProvider
        cases = {
            "ok": FakeCostProvider(cost_cny=1.0),
            "over_limit": FakeCostProvider(cost_cny=100.0),
            "unavailable": FakeCostProvider(available=False, reason="没有用量记录"),
        }
        for want, provider in cases.items():
            with self.subTest(status=want):
                r = cost_mod.report(provider=provider, limit_cny=35.0)
                self.assertEqual(r["status"], want)
        # 无法核验时，渲染要明说，并且说清闸门管不到外部模型调用
        text = cost_mod.render(cost_mod.report(provider=cases["unavailable"], limit_cny=35.0))
        self.assertIn("无法核验", text)
        self.assertIn("无法中断", cost_mod.GATE_NOTE)
        self.assertIn("无法中断", cost_mod.gate(cases["unavailable"])["note"])

    def test_cost_gate_can_be_pinned_for_tests(self):
        """**测试可复现性**：设了 `UNIVERSITY_OS_COST_TEST_CNY` 就用固定用量。

        为什么需要（2026-10-13 审阅环境实测）：默认来源要读**本机** Codex 会话日志；
        没有日志的机器上闸门按设计返回 `unavailable` → 保守拒绝执行 →
        "本该成功"的用例失败。钉住之后，测试结果与"这台机器恰好有什么"无关。
        """
        from unittest import mock
        from university_os import cost as cost_mod

        with mock.patch.dict("os.environ", {"UNIVERSITY_OS_COST_TEST_CNY": "1.0"}):
            decision = cost_mod.gate(limit_cny=50.0)
        self.assertEqual(decision["status"], "ok")
        self.assertTrue(decision["allow_execute"])
        with mock.patch.dict("os.environ", {"UNIVERSITY_OS_COST_TEST_CNY": "999"}):
            over = cost_mod.gate(limit_cny=50.0)
        self.assertEqual(over["status"], "over_limit")
        self.assertFalse(over["allow_execute"])

    def test_without_the_pin_a_missing_session_log_is_unavailable_not_ok(self):
        """没有固定值、也读不到日志时，**必须**是 unavailable（保守拒绝），不是假装 ok。"""
        from unittest import mock
        from university_os import cost as cost_mod

        with mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("UNIVERSITY_OS_COST_TEST_CNY", None)
            report = cost_mod.report(session_file="C:/media/not-here.jsonl")
            gate = cost_mod.gate(session_file="C:/media/not-here.jsonl")
        self.assertEqual(report["status"], "unavailable")
        self.assertFalse(gate["allow_execute"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

