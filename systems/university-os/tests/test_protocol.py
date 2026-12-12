"""Phase 17 —— Agent ↔ University OS Protocol 的测试（构建指令 §15 的 Test A–J）。

全部离线：不联网、不碰 Cairn/Pigeon、不读真实个人数据（每个测试一个临时数据目录）。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes                                              # noqa: E402
from university_os import config                                     # noqa: E402
from university_os.context import ContextItem                        # noqa: E402
from university_os.orchestrator import build_services                # noqa: E402
from university_os.protocol import boundary, context_packet          # noqa: E402
from university_os.protocol import freshness as fr                   # noqa: E402
from university_os.protocol import pipeline, tools                   # noqa: E402


class ProtoBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-proto-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)

    def add_ctx(self, ctype, content, *, domain="general", key="", source="user"):
        return self.svc.ctx.add(ContextItem(type=ctype, content=content, domain=domain,
                                            key=key, source=source))

    def synthetic_source(self, source_id, facts, *, source_type="GIT", task_id=""):
        fixture = fakes.write_fixture(self.dir / "fixtures" / f"{source_id}.json", facts)
        fakes.register_synthetic(self.svc, source_id, source_type, fixture, task=task_id)
        return fixture

    def task_with_criteria(self, title="整理 README"):
        task_id = self.svc.plan.add_task(title)["id"]
        self.svc.criteria.set(task_id, [{"kind": "commit_exists"}])
        return task_id


# ============================================================ Test A / B：上下文选择
class TestContextSelection(ProtoBase):
    def test_A_agent_asking_about_course_gets_academic_context(self):
        self.add_ctx("FACT", "在修三门课：算法、概率论、数字电路", domain="academics", key="courses")
        self.add_ctx("CONSTRAINT", "周四下午有实验课", domain="life", key="thu-lab")
        self.add_ctx("FACT", "目标是在 CS/AI 方向做研究", domain="research", key="direction")
        packet = context_packet.build(self.svc, "我这学期的课业要注意什么",
                                      domains=["academics"], allow_sync=False)
        domains = {c["domain"] for c in packet["context"]}
        self.assertEqual(domains, {"academics"})
        self.assertLessEqual(len(packet["context"]), 12)

    def test_B_complex_request_gets_research_academic_and_project(self):
        self.add_ctx("GOAL", "本学期把算法基础打扎实", domain="academics", key="goal.algo")
        self.add_ctx("GOAL", "找到愿意带我的科研导师", domain="research", key="goal.research")
        self.svc.plan.add_project("个人网站", domain="projects")
        self.add_ctx("FACT", "在修数字电路", domain="life", key="dcircuit")
        packet = context_packet.build(self.svc, "科研、学业和项目该怎么排优先级",
                                      domains=["research", "academics", "projects"],
                                      allow_sync=False)
        domains = {c["domain"] for c in packet["context"]}
        self.assertTrue(domains <= {"research", "academics", "projects"})
        self.assertIn("research", domains)
        self.assertIn("academics", domains)

    def test_context_query_tool_respects_filters_and_limit(self):
        for i in range(20):
            self.add_ctx("OBSERVATION", f"观察 {i}", domain="life")
        res = tools.call(self.svc, "uos.context.query", {"domains": ["life"], "limit": 5})
        self.assertTrue(res["ok"])
        self.assertLessEqual(res["data"]["count"], 5)

    def test_types_filter(self):
        self.add_ctx("GOAL", "目标 A", domain="academics")
        self.add_ctx("FACT", "事实 B", domain="academics")
        res = tools.call(self.svc, "uos.context.query", {"types": ["GOAL"]})
        self.assertTrue(all(i["type"] == "GOAL" for i in res["data"]["items"]))


# ============================================================ Test C / D：新鲜度与同步策略
class TestFreshnessAndSyncPolicy(ProtoBase):
    def test_C_stale_state_leads_to_sync(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "first commit")])
        before = fr.source_freshness(self.svc)
        self.assertEqual(before["sources"][0]["freshness"], "never")
        decision = fr.decide_sync(self.svc, fr.SYNC_IF_STALE)
        self.assertIn("git1", decision["will_sync"])
        res = pipeline.run(self.svc, "早上好，今天该干什么")
        step5 = next(s for s in res.steps if s["step"] == 5)
        self.assertFalse(step5["skipped"], "stale 时应当真的同步")
        self.assertIn("git1", res.sync["synced"])
        self.assertGreaterEqual(len(self.svc.evidence.all()), 1)

    def test_D_fresh_state_skips_sync(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "first commit")])
        self.svc.sync.sync(["git1"])
        decision = fr.decide_sync(self.svc, fr.SYNC_IF_STALE)
        self.assertEqual(decision["will_sync"], [])
        res = pipeline.run(self.svc, "早上好，今天该干什么")
        step5 = next(s for s in res.steps if s["step"] == 5)
        self.assertTrue(step5["skipped"], "新鲜时应当跳过同步")

    def test_sync_never_never_touches_sources(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "x")])
        res = pipeline.run(self.svc, "解释一下什么是证据层", sync_policy=fr.SYNC_NEVER)
        step5 = next(s for s in res.steps if s["step"] == 5)
        self.assertTrue(step5["skipped"])
        self.assertEqual(self.svc.evidence.all(), [])

    def test_sync_required_forces_sync_even_when_fresh(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "x")])
        self.svc.sync.sync(["git1"])
        decision = fr.decide_sync(self.svc, fr.SYNC_REQUIRED)
        self.assertIn("git1", decision["will_sync"])

    def test_after_action_policy_targets_given_sources(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "x")])
        self.synthetic_source("fs1", [fakes.fake_filesystem("a.md")], source_type="FILESYSTEM")
        decision = fr.decide_sync(self.svc, fr.SYNC_AFTER_ACTION, after_action_sources=["fs1"])
        self.assertEqual(decision["will_sync"], ["fs1"])

    def test_unknown_policy_rejected(self):
        with self.assertRaises(ValueError):
            fr.decide_sync(self.svc, "SYNC_WHENEVER")

    def test_sync_check_tool_reports_all_four_policies(self):
        res = tools.call(self.svc, "uos.sync.check")
        self.assertTrue(res["ok"])
        self.assertEqual(set(res["data"]["plans"]), set(fr.POLICIES))

    def test_freshness_render_is_human_readable(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "x")])
        text = fr.render(fr.state_freshness(self.svc))
        self.assertIn("State:", text)
        self.assertIn("git1", text)


# ============================================================ Test E：动作 → 证据
class TestAgentActionEvidence(ProtoBase):
    def test_E_executed_action_creates_agent_action_evidence(self):
        res = pipeline.run(self.svc, "帮我建一个文件", execute=True,
                           actions=[{"kind": "agent_result", "action": "created_file",
                                     "target": "Pigeon README", "result": "success"}])
        self.assertEqual(len(res.evidence_ids), 1)
        ev = self.svc.evidence.get(res.evidence_ids[0])
        self.assertEqual(ev["source_type"], "AGENT")
        self.assertEqual(ev["event"], "agent_action")
        self.assertEqual(ev["confidence"], "LOW")
        self.assertEqual(ev["data"]["action"], "created_file")
        step12 = next(s for s in res.steps if s["step"] == 12)
        self.assertFalse(step12["skipped"])

    def test_advisory_run_creates_no_evidence(self):
        res = pipeline.run(self.svc, "帮我建一个文件",
                           actions=[{"kind": "agent_result", "action": "created_file",
                                     "target": "x", "result": "success"}])
        self.assertEqual(res.evidence_ids, [])
        self.assertIsNone(res.executed)
        step11 = next(s for s in res.steps if s["step"] == 11)
        self.assertTrue(step11["skipped"])

    def test_task_progress_action_does_not_change_status(self):
        task_id = self.svc.plan.add_task("写文档")["id"]
        pipeline.run(self.svc, "记录一下进展", execute=True,
                     actions=[{"kind": "task_progress", "task_id": task_id, "note": "写了一半"}])
        task = self.svc.plan.col("tasks").get(task_id)
        self.assertEqual(task["status"], "open")
        self.assertEqual(len(task.get("progress") or []), 1)


# ============================================================ Test F / G / H：边界与权限
class TestBoundaries(ProtoBase):
    def test_F_agent_cannot_set_task_status_directly(self):
        task_id = self.task_with_criteria()
        res = tools.call(self.svc, "uos.task.update",
                         {"task_id": task_id, "fields": {"status": "done"}})
        self.assertFalse(res["ok"])
        self.assertIn("§9", res["error"])
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "open")
        self.synthetic_source("git1", [fakes.fake_git("c9", "docs", task=task_id)],
                              task_id=task_id)
        self.svc.sync.sync()
        evaluation = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(evaluation["verdict"], "DONE")
        self.svc.evaluator.apply(task_id)
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "done")

    def test_F_task_without_criteria_is_unknown_even_with_evidence(self):
        task_id = self.svc.plan.add_task("没有判据的任务")["id"]
        self.synthetic_source("git1", [fakes.fake_git("c1", "commit", task=task_id)],
                              task_id=task_id)
        self.svc.sync.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], "UNKNOWN")
        self.assertIn("判据", res["why"])

    def test_G_agent_cannot_write_confirmed_fact_without_user(self):
        b = boundary.WriteBoundary(self.svc)
        out = b.request_confirmation("fact", {"content": "我决定主攻 AI 系统方向",
                                             "key": "decision.direction"})
        self.assertTrue(out["needs_user_confirmation"])
        self.assertEqual(self.svc.ctx.by_type("FACT"), [])
        self.assertEqual(len(b.proposals.pending()), 1)
        applied = b.confirm(out["proposal"]["id"])
        fact = [c for c in self.svc.ctx.by_type("FACT") if c["key"] == "decision.direction"][0]
        self.assertEqual(fact["status"], "CONFIRMED")
        self.assertEqual(fact["source"], "user")
        self.assertEqual(applied["proposal"]["status"], "confirmed")

    def test_G_observation_is_allowed_but_stays_inferred(self):
        out = boundary.WriteBoundary(self.svc).propose_observation("他可能更偏工程方向")
        self.assertEqual(out["written"]["status"], "INFERRED")
        self.assertEqual(out["written"]["source"], "agent-inference")
        self.assertNotEqual(out["written"]["status"], "CONFIRMED")

    def test_G_rejecting_a_proposal_writes_nothing(self):
        b = boundary.WriteBoundary(self.svc)
        out = b.request_confirmation("goal", {"content": "读完十本书", "key": "goal.books"})
        b.reject(out["proposal"]["id"], reason="不是这个学期的重点")
        self.assertEqual(self.svc.ctx.by_type("GOAL"), [])
        self.assertEqual(b.proposals.get(out["proposal"]["id"])["status"], "rejected")

    def test_H_yellow_tool_is_blocked_until_approved(self):
        task_id = self.svc.plan.add_task("原标题")["id"]
        res = tools.call(self.svc, "uos.task.update",
                         {"task_id": task_id, "fields": {"title": "新标题"}})
        self.assertTrue(res["blocked"], "YELLOW 工具应先被权限层拦下")
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["title"], "原标题")
        rid = res["permission"]["request_id"]
        self.svc.gate.approve(rid)
        ok = tools.call(self.svc, "uos.task.update",
                        {"task_id": task_id, "fields": {"title": "新标题"},
                         "approval_id": rid})
        self.assertTrue(ok["ok"])
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["title"], "新标题")
        again = tools.call(self.svc, "uos.task.update",
                           {"task_id": task_id, "fields": {"title": "第三次"}})
        self.assertTrue(again["blocked"], "一次授权只能用一次")

    def test_H_editable_fields_are_whitelisted(self):
        task_id = self.svc.plan.add_task("任务")["id"]
        res = tools.call(self.svc, "uos.task.update",
                         {"task_id": task_id, "fields": {"completion_criteria": []}})
        self.assertFalse(res["ok"])
        self.assertIn("§9", res["error"])

    def test_memory_is_proposed_never_written_directly(self):
        out = tools.call(self.svc, "uos.memory.propose",
                         {"content": "以后每周日晚上复盘一次，这是个习惯"})
        self.assertTrue(out["ok"])
        self.assertEqual(self.svc.mem.all(), [], "候选不能直接写进记忆")
        cid = out["data"]["candidate"]["id"]
        checks = {c["name"] for c in out["data"]["candidate"]["checks"]}
        self.assertEqual(checks, {"importance", "future_relevance", "conflict"})
        boundary.WriteBoundary(self.svc).confirm(cid)
        self.assertEqual(len(self.svc.mem.all()), 1)
        self.assertEqual(self.svc.mem.all()[0]["status"], "CONFIRMED")

    def test_memory_candidate_conflict_needs_human(self):
        self.svc.mem.create("semantic", "版本 A", key="same", source="user")
        out = boundary.WriteBoundary(self.svc).propose_memory("版本 B", key="same")
        self.assertEqual(out["candidate"]["decision"], "needs_confirmation")
        self.assertEqual(len(self.svc.mem.all()), 1, "冲突时不能直接写入")


# ============================================================ Test I / J：会话与缺口
class TestSessionAndUnknowns(ProtoBase):
    def test_I_session_answers_what_the_agent_just_did(self):
        self.synthetic_source("git1", [fakes.fake_git("c1", "commit")])
        res = pipeline.run(self.svc, "早上好，看一眼今天该做什么", execute=True,
                           actions=[{"kind": "agent_result", "action": "created_file",
                                     "target": "note.md", "result": "success"}])
        sess = self.svc.sessions.get(res.session_id)
        self.assertEqual(sess["status"], "done")
        self.assertIn("git1", sess["sources_synced"])
        self.assertEqual(len(sess["evidence_created"]), 1)
        self.assertTrue(sess["decisions"])
        text = self.svc.sessions.render(res.session_id)
        for token in ("Agent Session", "同步过的来源", "产生的证据", "结果"):
            self.assertIn(token, text)
        tools.call(self.svc, "uos.state.get", session_id=res.session_id)
        self.assertTrue(self.svc.sessions.get(res.session_id)["tools_used"])

    def test_I_session_render_lists_steps(self):
        res = pipeline.run(self.svc, "看看状态")
        text = self.svc.sessions.render(res.session_id)
        self.assertIn("CLASSIFY INTENT", text)
        self.assertEqual(len(res.steps), 14)

    def test_J_no_personal_context_means_unknowns_not_invention(self):
        packet = context_packet.build(self.svc, "我该怎么安排这学期", allow_sync=False)
        self.assertEqual(packet["goals"], [])
        self.assertEqual(packet["constraints"], [])
        self.assertTrue(packet["unknowns"])
        self.assertTrue(any("目标" in u for u in packet["unknowns"]))
        self.assertEqual(self.svc.ctx.all(), [])
        self.assertEqual(self.svc.mem.all(), [])

    def test_unknown_intent_still_returns_a_packet(self):
        packet = context_packet.build(self.svc, "随便聊聊", allow_sync=False)
        self.assertEqual(packet["intent"], "unknown")
        self.assertIn("unknowns", packet)

    def test_conflicts_surface_in_the_packet(self):
        self.add_ctx("FACT", "在修三门课", domain="academics", key="courses")
        self.add_ctx("FACT", "在修四门课", domain="academics", key="courses")
        packet = context_packet.build(self.svc, "我这学期几门课", allow_sync=False)
        self.assertTrue(packet["conflicts"])
        self.assertTrue(any(c["kind"] == "context" for c in packet["conflicts"]))


# ============================================================ 工具面本身
class TestToolSurface(ProtoBase):
    def test_standard_tools_with_metadata(self):
        """Phase 17 规定的那 15 个工具必须一个不少；之后可以加（如 Phase 5 的 uos.timeline）。"""
        required = {
            "uos.context.query", "uos.state.get", "uos.memory.search", "uos.task.list",
            "uos.task.evaluate", "uos.task.why", "uos.project.get", "uos.opportunity.list",
            "uos.evidence.search", "uos.evidence.why", "uos.sync.check", "uos.sync.run",
            "uos.event.append", "uos.memory.propose", "uos.task.update",
        }
        specs = tools.tool_specs()
        names = {s["name"] for s in specs}
        self.assertTrue(required <= names, f"缺少标准工具：{required - names}")
        self.assertEqual(len(specs), len(tools.TOOL_NAMES))
        for s in specs:
            self.assertTrue(s["name"].startswith(("uos.", "cairn.", "pigeon.")),
                            f"工具名必须落在三个 namespace 之一：{s['name']}")
            self.assertIn(s["permission"], ("green", "yellow", "red"))
            self.assertTrue(s["description"])

    def test_unknown_tool_is_an_error(self):
        with self.assertRaises(tools.ToolError):
            tools.call(self.svc, "uos.made.up")

    def test_every_call_is_audited(self):
        before = len(self.svc.audit.tail(1000))
        tools.call(self.svc, "uos.state.get")
        tail = self.svc.audit.tail(1)[0]
        self.assertEqual(tail["tool"], "uos.state.get")
        self.assertTrue(tail["agent"].startswith("protocol:"))
        self.assertGreater(len(self.svc.audit.tail(1000)), before)

    def test_event_append_is_append_only(self):
        before = len(self.svc.events.all())
        res = tools.call(self.svc, "uos.event.append",
                         {"source": "agent", "event_type": "note", "payload": {"x": 1}})
        self.assertTrue(res["ok"])
        self.assertEqual(len(self.svc.events.all()), before + 1)
        self.assertFalse(hasattr(self.svc.events, "delete"))
        self.assertFalse(hasattr(self.svc.events, "update"))

    def test_task_list_reports_missing_criteria(self):
        self.svc.plan.add_task("没有判据")
        res = tools.call(self.svc, "uos.task.list")
        self.assertTrue(res["unknowns"])

    def test_opportunity_list_marks_estimates(self):
        self.svc.opp.add("某个机会", deadline="2026-12-01", basis="听说不错")
        res = tools.call(self.svc, "uos.opportunity.list")
        self.assertIn("估计", " ".join(res["notes"]))

    def test_tool_result_envelope_shape(self):
        res = tools.call(self.svc, "uos.task.list")
        for key in ("ok", "schema", "tool", "as_of", "data", "freshness",
                    "unknowns", "conflicts", "notes"):
            self.assertIn(key, res)
        self.assertEqual(res["schema"], "uos.tool_result.v1")

    def test_batch_protocol_shape(self):
        lines = [json.dumps({"tool": "uos.state.get", "input": {}}),
                 json.dumps({"tool": "uos.task.list", "input": {"status": "open"}})]
        outs = [tools.call(self.svc, json.loads(l)["tool"], json.loads(l)["input"])
                for l in lines]
        self.assertTrue(all(o["ok"] for o in outs))
        self.assertTrue(all(json.dumps(o, ensure_ascii=False) for o in outs))


# ============================================================ 端到端
class TestEndToEnd(ProtoBase):
    def test_request_to_answer_chain(self):
        task_id = self.svc.plan.add_task("把 Pigeon README 整理完")["id"]
        self.svc.criteria.set(task_id, [
            {"kind": "file_exists", "params": {"path__endswith": "README.md"}},
            {"kind": "user_confirmation"},
        ])
        self.synthetic_source("fs1", [fakes.fake_filesystem("README.md", task=task_id)],
                              source_type="FILESYSTEM", task_id=task_id)
        res = pipeline.run(self.svc, "Pigeon README 那个任务完成了吗",
                           actions=[{"kind": "agent_result", "action": "checked_file",
                                     "target": "README.md", "result": "exists",
                                     "related": {"task": task_id}}],
                           execute=True)
        self.assertEqual(res.intent, "evidence")
        self.assertIn("PARTIAL", res.recommendation)
        agent_ev = self.svc.evidence.get(res.evidence_ids[0])
        self.assertEqual(agent_ev["related_task"], task_id)
        self.assertEqual(agent_ev["event"], "agent_action")


if __name__ == "__main__":
    unittest.main(verbosity=2)

