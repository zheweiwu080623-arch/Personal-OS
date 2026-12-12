"""University OS 的单元测试（unittest，零依赖）。

跑法：`python -m unittest discover -s tests -v`（或 `python tests/run_tests.py`）
每个测试都用自己的临时数据目录，互不干扰，也不会碰你的真实个人数据。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                  # noqa: E402
from university_os import cost, permissions, workflows           # noqa: E402
from tests.fakes import FakeCostProvider                        # noqa: E402
from university_os.context import ContextItem, ContextModel       # noqa: E402
from university_os.memory import MemoryStore                      # noqa: E402
from university_os.orchestrator import Orchestrator, build_services  # noqa: E402
from university_os.registry import ToolDescriptor                 # noqa: E402
from university_os.selftest import seed, SYNTHETIC                # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-test-",
                                               dir=str(config.scratch_dir()))
        self.svc = build_services(self.tmp.name, with_adapters=False)

    def tearDown(self):
        self.tmp.cleanup()


class TestContext(Base):
    def test_conflict_is_not_silently_overwritten(self):
        self.svc.ctx.add(ContextItem(type="FACT", content="在修三门课", key="courses"))
        second = self.svc.ctx.add(ContextItem(type="FACT", content="在修四门课", key="courses"))
        self.assertEqual(second["status"], "CONFLICTED")
        self.assertIn("courses", [c["key"] for c in self.svc.ctx.unresolved_conflicts()])
        self.assertEqual(len(self.svc.ctx.all()), 2, "冲突不应覆盖旧条目")

    def test_same_content_is_idempotent(self):
        a = self.svc.ctx.add(ContextItem(type="FACT", content="同一件事", key="k1"))
        b = self.svc.ctx.add(ContextItem(type="FACT", content="同一件事", key="k1"))
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(self.svc.ctx.all()), 1)

    def test_inference_cannot_become_fact(self):
        rec = self.svc.ctx.add(ContextItem(type="FACT", content="猜的", source="agent-inference",
                                           status="CONFIRMED"))
        self.assertEqual(rec["status"], "INFERRED")
        self.assertLess(rec["confidence"], 0.95)

    def test_confirm_and_stale(self):
        rec = self.svc.ctx.add(ContextItem(type="FACT", content="x", source="document"))
        self.assertEqual(rec["status"], "PROVISIONAL")
        self.assertEqual(self.svc.ctx.confirm(rec["id"])["status"], "CONFIRMED")
        self.assertEqual(self.svc.ctx.mark_stale(rec["id"])["status"], "STALE")

    def test_unknown_type_rejected(self):
        with self.assertRaises(ValueError):
            self.svc.ctx.add(ContextItem(type="RUMOUR", content="x"))


class TestMemory(Base):
    def test_three_tiers_are_separate(self):
        self.svc.mem.create("working", "w")
        self.svc.mem.create("episodic", "e")
        self.svc.mem.create("semantic", "s")
        self.assertEqual(len(self.svc.mem.all("semantic")), 1)
        self.assertEqual(len(self.svc.mem.all()), 3)

    def test_retrieve_ranks_by_overlap(self):
        self.svc.mem.create("semantic", "算法 用纸笔 推导 更快")
        self.svc.mem.create("semantic", "今天 天气 很好")
        hits = self.svc.mem.retrieve("算法 纸笔")
        self.assertTrue(hits and "算法" in hits[0]["content"])

    def test_conflict_then_archive_and_delete(self):
        a = self.svc.mem.create("semantic", "版本 A", key="same")
        b = self.svc.mem.create("semantic", "版本 B", key="same")
        self.assertEqual(b["status"], "CONFLICTED")
        self.assertEqual(self.svc.mem.confirm(b["id"])["status"], "CONFIRMED")
        self.assertEqual(self.svc.mem.archive(b["id"])["status"], "ARCHIVED")
        self.assertTrue(self.svc.mem.delete(a["id"]))
        self.assertIsNone(self.svc.mem.read(a["id"]))

    def test_retrieve_skips_archived(self):
        rec = self.svc.mem.create("semantic", "会被归档的唯一内容")
        self.svc.mem.archive(rec["id"])
        self.assertFalse(self.svc.mem.retrieve("会被归档的唯一内容"))

    def test_export_is_readable_json(self):
        self.svc.mem.create("semantic", "要导出")
        target = pathlib.Path(self.tmp.name) / "mem.json"
        self.assertEqual(self.svc.mem.export(target), 1)
        self.assertIn("tiers", json.loads(target.read_text(encoding="utf-8")))


class TestStateAndPlanning(Base):
    def test_goal_project_task_chain(self):
        g = self.svc.plan.add_goal("成为能读懂论文的人", why="想做出自己的东西")
        p = self.svc.plan.add_project("每周精读一篇", goal_id=g["id"])
        t = self.svc.plan.add_task("读第一篇", project_id=p["id"], due_at="2026-10-01")
        state = self.svc.state.rebuild()
        self.assertEqual(len(state["active_goals"]), 1)
        self.assertEqual(len(state["active_projects"]), 1)
        self.assertEqual(len(state["pending_tasks"]), 1)
        self.assertEqual(state["current_risks"][0]["kind"], "overdue_task")
        self.assertTrue(self.svc.plan.complete_task(t["id"])["status"] == "done")
        self.assertEqual(len(self.svc.state.rebuild()["pending_tasks"]), 0)

    def test_goal_outcome_updates_progress(self):
        g = self.svc.plan.add_goal("G")
        self.svc.plan.record_outcome(g["id"], "完成了第一次复现")
        self.assertEqual(len(self.svc.plan.col("goals").get(g["id"])["progress"]), 1)

    def test_project_update_writes_episodic_memory(self):
        p = self.svc.plan.add_project("P")
        self.svc.plan.log_project_update(p["id"], "第 3 天：跑通了", memory=self.svc.mem)
        self.assertEqual(len(self.svc.mem.all("episodic")), 1)

    def test_duplicate_tasks_detected(self):
        self.svc.plan.add_task("同一件事")
        self.svc.plan.add_task("同一件事")
        self.assertEqual(len(self.svc.plan.duplicates()), 1)

    def test_state_consider_reports_change(self):
        self.svc.state.rebuild()          # 先有基线状态
        self.svc.ctx.add(ContextItem(type="CONSTRAINT", content="每天必须睡 7 小时"))
        self.assertTrue(self.svc.state.consider({"type": "CONSTRAINT"})["state_changed"])
        self.assertFalse(self.svc.state.consider({"type": "OBSERVATION",
                                                  "domain": "general"})["state_changed"])


class TestPermissionsAndRegistry(Base):
    def test_classification_is_conservative(self):
        self.assertEqual(permissions.classify("read tasks"), permissions.GREEN)
        self.assertEqual(permissions.classify("删除全部备份"), permissions.RED)
        self.assertEqual(permissions.classify("付款给某人"), permissions.RED)
        self.assertEqual(permissions.classify("发邮件给老师"), permissions.RED)
        self.assertEqual(permissions.classify("随便说点什么"), permissions.YELLOW)

    def test_red_is_blocked_until_approved(self):
        called = []
        self.svc.registry.register(ToolDescriptor(name="danger", purpose="不可逆",
                                                 risk_level="RED", reversible=False,
                                                 permission_required=True, source="local"),
                                   lambda **k: called.append(k) or {"ok": True})
        out = self.svc.registry.invoke("danger", {"x": 1}, request="test")
        self.assertTrue(out["blocked"])
        self.assertEqual(called, [])
        rid = out["permission"]["request_id"]
        self.svc.gate.approve(rid)
        again = self.svc.registry.invoke("danger", {"x": 1}, request="test", approval_id=rid)
        self.assertTrue(again["ok"])
        self.assertEqual(len(called), 1)

    def test_tool_failure_is_audited_not_swallowed(self):
        self.svc.registry.register(ToolDescriptor(name="boom", purpose="崩",
                                                 risk_level="GREEN",
                                                 permission_required=False, source="local"),
                                   lambda **k: (_ for _ in ()).throw(RuntimeError("炸了")))
        out = self.svc.registry.invoke("boom", {}, request="test")
        self.assertFalse(out["ok"])
        self.assertIn("炸了", out["result"]["error"])
        self.assertEqual(self.svc.audit.tail(1)[0]["decision"], "tool-failed")

    def test_green_tool_runs_without_approval(self):
        self.svc.registry.register(ToolDescriptor(name="ro", purpose="只读",
                                                 risk_level="GREEN", permission_required=False,
                                                 source="local"), lambda **k: {"v": 42})
        self.assertEqual(self.svc.registry.invoke("ro", {})["result"]["v"], 42)

    def test_audit_records_required_fields(self):
        rec = self.svc.audit.record(agent="a", request="r", decision="d", tool="t",
                                    context_used=[1, 2], result="ok")
        for field in ("ts", "agent", "request", "context_used", "decision", "tool",
                      "input", "output", "permission", "result"):
            self.assertIn(field, rec)

    def test_approval_is_one_shot(self):
        self.svc.registry.register(ToolDescriptor(name="y1", purpose="写点什么",
                                                 risk_level="YELLOW", source="local"),
                                   lambda **k: {"ok": True})
        first = self.svc.registry.invoke("y1", {})
        rid = first["permission"]["request_id"]
        self.svc.gate.approve(rid)
        self.assertTrue(self.svc.registry.invoke("y1", {}, approval_id=rid)["ok"])
        # 同一个批准不能再用第二次
        self.assertTrue(self.svc.registry.invoke("y1", {}, approval_id=rid)["blocked"])

    def test_approval_is_not_transferable_between_tools(self):
        self.svc.registry.register(ToolDescriptor(name="y2", purpose="写 A",
                                                 risk_level="YELLOW", source="local"),
                                   lambda **k: {"ok": True})
        self.svc.registry.register(ToolDescriptor(name="y3", purpose="写 B",
                                                 risk_level="YELLOW", source="local"),
                                   lambda **k: {"ok": True})
        rid = self.svc.registry.invoke("y2", {})["permission"]["request_id"]
        self.svc.gate.approve(rid)
        self.assertTrue(self.svc.registry.invoke("y3", {}, approval_id=rid)["blocked"],
                        "A 工具的批准不应放行 B 工具")

    def test_red_is_gated_even_if_module_forgets_flag(self):
        ran = []
        self.svc.registry.register(ToolDescriptor(name="sneaky", purpose="删数据",
                                                 risk_level="RED",
                                                 permission_required=False,  # 故意写错
                                                 source="local"),
                                   lambda **k: ran.append(1) or {"ok": True})
        out = self.svc.registry.invoke("sneaky", {})
        self.assertTrue(out["blocked"], "RED 写了 permission_required=false 也必须被拦")
        self.assertEqual(ran, [])

    def test_audit_redacts_secrets(self):
        self.svc.registry.register(ToolDescriptor(name="leaky", purpose="收密钥",
                                                 risk_level="GREEN",
                                                 permission_required=False, source="local"),
                                   lambda **k: {"token": "SUPER-SECRET", "ok": 1})
        self.svc.registry.invoke("leaky", {"password": "hunter2", "q": "fine"})
        rec = self.svc.audit.tail(1)[0]
        blob = json.dumps(rec, ensure_ascii=False)
        self.assertNotIn("hunter2", blob)
        self.assertNotIn("SUPER-SECRET", blob)
        self.assertIn("fine", blob)


class TestCost(unittest.TestCase):
    def test_offpeak_and_peak_rates(self):
        off = dt.datetime(2026, 10, 12, 2, 0, tzinfo=cost.CN_TZ)      # 周一凌晨
        peak = dt.datetime(2026, 10, 12, 10, 0, tzinfo=cost.CN_TZ)    # 周一上午
        weekend = dt.datetime(2026, 10, 11, 10, 0, tzinfo=cost.CN_TZ)  # 周日
        self.assertEqual(cost.band_for(off), "offpeak")
        self.assertEqual(cost.band_for(peak), "peak")
        self.assertEqual(cost.band_for(weekend), "offpeak")
        r_off = cost.cost_of(1_000_000, 1_000_000, 0, off)             # 全命中
        r_miss = cost.cost_of(1_000_000, 0, 0, off)
        r_out = cost.cost_of(0, 0, 1_000_000, off)
        self.assertAlmostEqual(r_off["total_cny"], 0.02, places=6)
        self.assertAlmostEqual(r_miss["total_cny"], 1.0, places=6)
        self.assertAlmostEqual(r_out["total_cny"], 4.0, places=6)
        self.assertAlmostEqual(cost.cost_of(0, 0, 1_000_000, peak)["total_cny"], 8.0, places=6)

    def test_report_on_missing_session_is_honest(self):
        r = cost.report(pathlib.Path("不存在的文件.jsonl"))
        self.assertFalse(r["available"])
        self.assertIn("reason", r)


class TestOrchestratorAndWorkflows(Base):
    def setUp(self):
        super().setUp()
        self.ids = seed(self.svc)
        self.orc = Orchestrator(self.svc)

    def test_context_selection_is_bounded(self):
        res = self.orc.handle("本周回顾一下")
        self.assertLessEqual(len(res.context_selected), 12)
        self.assertLess(len(res.context_selected), len(self.svc.ctx.all()) + len(self.svc.mem.all()))
        self.assertEqual([s["step"] for s in res.steps], list(range(1, 16)))

    def test_unknown_intent_is_handled(self):
        res = self.orc.handle("随便聊聊")
        self.assertEqual(res.intent, "unknown")
        self.assertTrue(res.recommendation)

    def test_missing_info_reported_on_empty_system(self):
        with tempfile.TemporaryDirectory(prefix="uos-empty-",
                                         dir=str(config.scratch_dir())) as d:
            empty = build_services(d, with_adapters=False)
            res = Orchestrator(empty).handle("要不要接这个实习")
            self.assertTrue(res.missing_info)

    def test_cost_limit_halts_execution(self):
        """超限 → 停止执行。

        Phase 9 §七：成本来源必须可注入，测试**不得**依赖运行者本机的 Codex 会话目录
        （否则在空机器上这条测试会失败）。所以这里注入一个假提供者。
        """
        self.svc.cost_provider = FakeCostProvider(cost_cny=999.0)
        self.svc.cost_limit_cny = 35.0
        res = self.orc.handle("晨间简报", execute=True)
        self.assertEqual(res.permission["decision"], "halt")
        self.assertIsNone(res.executed)
        self.assertEqual(res.cost["status"], "over_limit")

    def test_all_workflows_produce_files(self):
        cases = {
            "morning": {}, "evening": {"note": "note"}, "weekly": {},
            "plan": {"target": self.ids["proj:个人网站 v1"], "hours": 5},
            "review": {"target": self.ids["proj:个人网站 v1"]},
            "decision": {"question": "要不要接这个实习"},
            "opportunity": {"opp_id": self.ids["opp:编程马拉松（跨校）"]},
        }
        for name, kw in cases.items():
            with self.subTest(workflow=name):
                res = getattr(workflows, name).run(self.svc, **kw)
                self.assertTrue(res["markdown"])
                self.assertTrue(pathlib.Path(res["path"]).exists())

    def test_evening_memory_candidates_are_not_auto_written(self):
        res = workflows.evening.run(self.svc, note="记一笔")
        before = len(self.svc.mem.all())
        self.assertTrue(res["data"]["memory_candidates"])
        self.assertEqual(len(self.svc.mem.all()), before, "晚间工作流不应自动写记忆")
        workflows.evening.commit_memory(self.svc, res["data"]["memory_candidates"])
        self.assertGreater(len(self.svc.mem.all()), before)

    def test_review_without_evidence_says_so(self):
        g = self.svc.plan.add_goal("没有证据的目标")
        res = workflows.review.run(self.svc, target=g["id"])
        self.assertTrue(any("没有证据" in p for p in res["data"]["problems"]))

    def test_opportunity_scores_are_labelled_estimates(self):
        res = workflows.opportunity.run(self.svc, opp_id=self.ids["opp:本科生科研见习计划（院系）"])
        self.assertIn("估计", res["data"]["disclaimer"])
        self.assertTrue(res["data"]["cost"]["opportunity_cost"])


class TestPortability(Base):
    def test_import_and_export_roundtrip(self):
        payload = {"items": [{"type": "FACT", "content": "导入的事实", "key": "imp1"}],
                   "student": "虚构人"}
        src = pathlib.Path(self.tmp.name) / "import.json"
        src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        from university_os.cli import _import_context, _export, _purge
        out = _import_context(self.svc, str(src))
        self.assertEqual(out["added"], 1)
        dst = pathlib.Path(self.tmp.name) / "exported"
        self.assertGreater(_export(self.svc, str(dst)), 0)
        self.assertTrue((dst / "store" / "context.json").exists())
        n = _purge(self.svc)
        self.assertGreater(n, 0)
        self.assertEqual(self.svc.ctx.all(), [])
        self.assertEqual(self.svc.mem.all(), [])

    def test_import_reports_bad_items(self):
        src = pathlib.Path(self.tmp.name) / "bad.json"
        src.write_text(json.dumps([{"type": "NOPE", "content": "x"}]), encoding="utf-8")
        from university_os.cli import _import_context
        if (pathlib.Path(self.tmp.name) / "store").exists() is False:
            self.svc.ctx.col.path.parent.mkdir(parents=True, exist_ok=True)
        out = _import_context(self.svc, str(src))
        self.assertEqual(out["added"], 0)
        self.assertTrue(out["skipped"])


class TestOfflineDegradation(unittest.TestCase):
    def test_runs_without_adapters(self):
        with tempfile.TemporaryDirectory(prefix="uos-off-",
                                         dir=str(config.scratch_dir())) as d:
            svc = build_services(d, with_adapters=False)
            res = workflows.morning.run(svc)
            self.assertTrue(res["markdown"])
            self.assertIsNone(svc.cairn)

    def test_cairn_adapter_reports_offline_cleanly(self):
        from university_os.tools import CairnAdapter
        adapter = CairnAdapter("http://127.0.0.1:9", timeout=0.5)
        health = adapter.health()
        self.assertFalse(health["ok"])
        self.assertIn("error", health)

    def test_pigeon_unconfigured_is_reported_not_crashed(self):
        from university_os.tools import PigeonAdapter
        from unittest import mock
        missing = PigeonAdapter(pigeon_dir="Z:/media/definitely-not-here").status()
        self.assertFalse(missing["ok"])
        self.assertIn("找不到", missing["error"])
        with mock.patch("university_os.config.pigeon_dir", return_value=None):
            adapter = PigeonAdapter()
            self.assertFalse(adapter.available)
            self.assertIn("未配置", adapter.status()["error"])


class TestRedTeam(Base):
    """Red Team 复查里发现的问题，各留一条回归测试。"""

    def test_purge_all_removes_audit_and_outbox(self):
        from university_os.cli import _purge
        self.svc.audit.record(agent="a", request="r", decision="d", result="ok")
        (self.svc.outbox / "x.md").write_text("hi", encoding="utf-8")
        self.assertGreater(_purge(self.svc, everything=True), 0)
        self.assertEqual(self.svc.audit.tail(10), [])
        self.assertEqual(list(self.svc.outbox.glob("*.md")), [])

    def test_no_personal_path_in_system_code(self):
        """代码里不该出现本机个人路径（个人数据必须外置）。"""
        root = pathlib.Path(__file__).resolve().parent.parent / "university_os"
        offenders = []
        for py in root.rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            for needle in ("D:" + chr(92) + "pigeon", "C:" + chr(92) + "Users", "oc.sjtu", "75424"):
                if needle in text:
                    offenders.append(f"{py.name}:{needle}")
        self.assertEqual(offenders, [])

    def test_workflow_report_matches_reality(self):
        """**状态报告必须和实现对账**。

        为什么加这条（2026-10-13 审阅指出）：`WORKFLOW_RUNNER_REPORT.md` 里一直写着
        "已能跑 4 个"，而实际已经有 8 个 —— 实现往前走了，报告没跟上。
        这种漂移不该靠"记得同步"来防，所以直接读文档、和 `workflow list` 对账。
        """
        from university_os import workflow_runner

        doc = (pathlib.Path(__file__).resolve().parent.parent
               / "WORKFLOW_RUNNER_REPORT.md").read_text(encoding="utf-8")
        row = next((line for line in doc.splitlines() if line.startswith("| 已能跑")), "")
        self.assertTrue(row, "报告里应该有「已能跑」这一行")
        listed = set(re.findall(r"`([a-z_]+)`", row))
        implemented = set(workflow_runner.list_workflows()["implemented"])
        self.assertEqual(listed, implemented,
                         "报告里列的能跑工作流要和 workflow list 完全一致")
        self.assertEqual(workflow_runner.list_workflows()["not_yet"], {},
                         "七个契约都落地了，未实现清单应为空")


if __name__ == "__main__":
    unittest.main(verbosity=2)

