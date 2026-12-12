"""Phase B1 —— Workflow Runner 的测试（蓝图 §3/§5/§6）。

这一层要证明的不是"能跑"，而是**跑的每一次都有账、都不会重复、超时真会停**：
  ① 幂等：同一档跑两次 → 第二次 skipped(duplicate)，不重复写证据；
  ② 失败留痕：抛异常 → status=failed + error + 审计；
  ③ 超时是真的：isolate 在子进程里跑，超时被 kill 并记 status=timeout；
  ④ 每次运行至少一条证据 + 一个会话（"它到底跑过没有"在证据层也查得到）；
  ⑤ 记录字段与蓝图 §3 的十七项一一对应。
"""
from __future__ import annotations

import pathlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, workflow_runner, workflow_runs           # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402


class RunnerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-wf-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.store = workflow_runs.WorkflowRunStore(self.dir)

    def run_wf(self, name="morning_review", **kw):
        return workflow_runner.run(self.svc, name, **kw)


# ============================================================ ① 幂等
class TestIdempotency(RunnerBase):
    def test_same_slot_runs_once(self):
        first = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        self.assertEqual(first["status"], "done")
        evidence_before = len(self.svc.evidence.all())
        second = self.run_wf(scheduled_at="2026-10-13T07:02:00+08:00")   # 同一档
        self.assertTrue(second.get("duplicate"), "同一档第二次必须被认成重复")
        self.assertEqual(second["job_id"], first["job_id"], "重复时不该新建一条运行")
        self.assertEqual(len(self.svc.evidence.all()), evidence_before,
                         "重复执行不能多产生证据")
        self.assertEqual(len(self.store.merged()), 1, "只该有一条运行记录")

    def test_different_slots_are_different_runs(self):
        a = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        b = self.run_wf(scheduled_at="2026-10-14T07:00:00+08:00")
        self.assertNotEqual(a["job_id"], b["job_id"])
        self.assertEqual(len(self.store.merged()), 2)

    def test_idempotency_key_is_workflow_scoped(self):
        self.run_wf("morning_review", scheduled_at="2026-10-13T07:00:00+08:00")
        other = self.run_wf("evening_review", scheduled_at="2026-10-13T07:00:00+08:00")
        self.assertFalse(other.get("duplicate"), "不同工作流不该互相顶掉")


# ============================================================ ② 失败留痕
class TestFailure(RunnerBase):
    def test_exception_is_recorded_not_swallowed(self):
        def boom(svc, *, date=""):
            raise RuntimeError("故意炸一下")
        workflow_runner.WORKFLOWS["_boom"] = boom
        try:
            rec = self.run_wf("_boom", scheduled_at="2026-10-13T09:00:00+08:00")
        finally:
            workflow_runner.WORKFLOWS.pop("_boom", None)
        self.assertEqual(rec["status"], "failed")
        self.assertIn("故意炸一下", rec["error"])
        self.assertEqual(rec["evidence_created"], [], "失败不该留下「成功」的证据")
        tail = self.svc.audit.tail(5)
        self.assertTrue(any("workflow-failed" in str(r.get("decision")) for r in tail),
                        "失败必须进审计")

    def test_unknown_workflow_is_rejected_with_hint(self):
        with self.assertRaises(ValueError) as ctx:
            self.run_wf("不存在的名字")
        self.assertIn("可用", str(ctx.exception), "报错要给出可用清单")
        with self.assertRaises(ValueError):
            self.run_wf("evening_opportunity_review_typo")

    def test_implemented_list_matches_reality(self):
        info = workflow_runner.list_workflows()
        self.assertIn("morning_review", info["implemented"])
        self.assertIn("sleep_adaptive_planning", info["implemented"])
        self.assertIn("task_supervision", info["implemented"])
        self.assertIn("focus_session_review", info["implemented"], "2.5 已经做完了")
        self.assertIn("weekly_interest_recommendation", info["implemented"],
                      "Prompt 5 的只读一半（2.7）已经做完了")
        self.assertIn("evening_opportunity_review", info["implemented"],
                      "Prompt 4 的机会收件箱 + 回复草稿已经做完了")
        self.assertEqual(info["not_yet"], {}, "七个契约都落地了，未实现清单应当是空的")


# ============================================================ ③ 超时（真杀子进程）
class TestTimeout(RunnerBase):
    def test_isolated_child_uses_no_window_flag_on_windows(self):
        import subprocess

        calls = []
        real = subprocess.run

        def fake_run(argv, **kw):
            calls.append(kw)
            return subprocess.CompletedProcess(
                argv, 0, stdout='{"ok": true, "report_path": "", "markdown": "", "data": {}}',
                stderr="")

        subprocess.run = fake_run
        try:
            rec = self.run_wf(scheduled_at="2026-10-13T07:30:00+08:00",
                              isolate=True, timeout_sec=30)
        finally:
            subprocess.run = real
        self.assertEqual(rec["status"], "done")
        if os.name == "nt":
            kwargs = calls[0]
            self.assertTrue(kwargs.get("creationflags") & subprocess.CREATE_NEW_CONSOLE)
            self.assertFalse(kwargs.get("creationflags") & subprocess.CREATE_NO_WINDOW)
            self.assertTrue(kwargs.get("startupinfo"))
            self.assertEqual(kwargs["startupinfo"].wShowWindow, subprocess.SW_HIDE)

    def test_isolate_run_works(self):
        rec = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00", isolate=True,
                          timeout_sec=120)
        self.assertEqual(rec["status"], "done")
        self.assertTrue(rec["report_path"], "子进程路径也要把报告路径带回来")

    def test_timeout_is_killed_and_recorded(self):
        import subprocess

        def slow(svc, *, date=""):
            return {"report_path": "", "markdown": "", "data": {}}
        workflow_runner.WORKFLOWS["_slow"] = slow
        real = subprocess.run

        def fake_run(argv, **kw):
            raise subprocess.TimeoutExpired(cmd=argv, timeout=kw.get("timeout"))
        subprocess.run = fake_run
        try:
            rec = self.run_wf("_slow", scheduled_at="2026-10-13T10:00:00+08:00",
                              isolate=True, timeout_sec=1)
        finally:
            subprocess.run = real
            workflow_runner.WORKFLOWS.pop("_slow", None)
        self.assertEqual(rec["status"], "timeout")
        self.assertIn("1s", rec["error"], "错误里要写清超时值")
        self.assertEqual(rec["evidence_created"], [], "超时不该算成功")


# ============================================================ ④⑤ 落账 / 证据 / 会话 / 字段
class TestLedger(RunnerBase):
    def test_every_run_creates_evidence_and_session(self):
        rec = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        self.assertEqual(len(rec["evidence_created"]), 1)
        ev = self.svc.evidence.col.get(rec["evidence_created"][0])
        self.assertEqual(ev["source_type"], "AGENT")
        self.assertIn("morning_review",
                      str(ev.get("subject")) + str(ev.get("event")) + str(ev.get("data")))
        sess = self.svc.sessions.get(rec["session_id"])
        self.assertIsNotNone(sess)
        self.assertEqual(sess["intent"], "morning_review")
        self.assertTrue(sess["tools_used"], "会话里要记到用过的工具")

    def test_record_matches_blueprint_fields(self):
        rec = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        for field in workflow_runs.RUN_FIELDS:
            self.assertIn(field, rec, f"蓝图 §3 要求字段缺失：{field}")
        self.assertEqual(rec["status"], "done")
        self.assertIsInstance(rec["sources_checked"], list,
                              "必须记下查过哪些来源（空系统里可以是空列表）")
        self.assertIn("state", rec["data_freshness"])
        self.assertEqual(rec["agent_runtime"]["kind"], "deterministic")
        self.assertTrue(pathlib.Path(rec["report_path"]).exists(), "报告必须真的存在")

    def test_runs_are_append_only_with_history(self):
        a = self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        raw = self.store.log.tail(100)
        kinds = [r.get("kind") for r in raw]
        self.assertEqual(kinds.count("start"), 1)
        self.assertEqual(kinds.count("finish"), 1)
        self.assertEqual(a["attempts"], 1)
        self.store.finish(a["job_id"], status="partial", note="人工标记")
        self.assertGreaterEqual(len(self.store.log.tail(100)), 3, "历史只追加、不覆盖")
        self.assertEqual(self.store.tail(1)[0]["status"], "partial")

    def test_stats_and_render(self):
        self.run_wf(scheduled_at="2026-10-13T07:00:00+08:00")
        stats = self.store.stats()
        self.assertEqual(stats["count"], 1)
        self.assertEqual(stats["by_status"].get("done"), 1)
        text = self.store.render(self.store.tail(1)[0])
        self.assertIn("morning_review", text)
        self.assertIn("done", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
