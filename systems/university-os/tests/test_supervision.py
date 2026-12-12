"""2.5 / 2.6 —— 专注时段复盘 + 任务监督（参考文档 Prompt 3）。

核心要钉住的不是"算得准"，而是三条纪律：
  * **不因为计时结束就判完成**；
  * **没有完成条件就只能是 UNKNOWN**（并把它变成一条待办）；
  * **延期归因是结构性的，不评价人**。
"""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests.test_phase9_reliability import FakeCairn                          # noqa: E402
from university_os import (config, focus as focus_mod, supervision as sup,   # noqa: E402
                           task_contracts, workflow_runner)
from university_os.orchestrator import build_services                       # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 10, 12, 20, 0, tzinfo=TZ)


class SupBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-sup-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.contracts = task_contracts.TaskContractStore(self.dir)

    def cairn(self, tasks=None, focus=None):
        fake = FakeCairn(tasks if tasks is not None else [
            {"title": "写实验报告", "status": "todo", "priority": 1,
             "due_at": "2026-10-10", "id": "aaaa-1111"},
        ])
        fake.set_focus(focus or [])
        self.svc.cairn = fake
        return fake


# ============================================================ 契约本身
class TestContracts(SupBase):
    def test_only_a_human_can_write_a_contract(self):
        with self.assertRaises(PermissionError):
            self.contracts.set("ext:cairn:task:x", by="agent", objective="偷偷写")

    def test_agent_can_only_draft(self):
        rec = self.contracts.upsert_draft("ext:cairn:task:x", objective="草案",
                                          definition_of_done=["测试通过"])
        self.assertEqual(rec["status"], "draft-only")
        self.assertEqual(len(rec["drafts"]), 1)
        self.assertIsNone(self.contracts.get("ext:cairn:task:x").get("confirmed_at"),
                          "草案不能生效")

    def test_unknown_field_and_bad_policy_are_rejected(self):
        with self.assertRaises(ValueError):
            self.contracts.set("ext:cairn:task:x", by="user", 不存在的字段="x")
        with self.assertRaises(ValueError):
            self.contracts.set("ext:cairn:task:x", by="user",
                               permitted_completion_policy="随便")
        with self.assertRaises(ValueError):
            self.contracts.set("ext:cairn:task:x", by="user",
                               permitted_completion_policy="user_confirmation_only")

    def test_ref_prefers_real_cairn_id(self):
        ref = task_contracts.ref_for({"id": "541ef5a7-81c5-4a4f-8ffe-82cfe3c8661e"})
        self.assertEqual(ref, "ext:cairn:task:541ef5a7-81c5-4a4f-8ffe-82cfe3c8661e")
        self.assertEqual(task_contracts.ref_for({"id": "task_abc123"}), "uos:task:task_abc123")


# ============================================================ 五档结论
class TestVerdicts(SupBase):
    def test_no_contract_means_unknown(self):
        v = sup.verdict({"title": "写报告"}, contract=None, evidence=[])
        self.assertEqual(v["verdict"], sup.UNKNOWN)
        self.assertIn("完成条件", v["why"])
        self.assertFalse(v["has_contract"])

    def test_contract_without_criteria_is_still_unknown(self):
        v = sup.verdict({"title": "x"},
                        contract={"status": "confirmed", "definition_of_done": []},
                        evidence=[])
        self.assertEqual(v["verdict"], sup.UNKNOWN)
        self.assertIn("怎么算完成", v["why"])

    def test_evidence_alone_never_yields_completed(self):
        ev = [{"id": "ev_1", "event": "file_modified"}, {"id": "ev_2", "event": "commit_created"}]
        v = sup.verdict({"title": "x"},
                        contract={"status": "confirmed", "definition_of_done": ["测试通过"]},
                        evidence=ev)
        self.assertEqual(v["verdict"], sup.PARTIALLY_COMPLETED)
        self.assertIn("不能因此判完成", v["why"])
        self.assertEqual(v["confidence"], "LOW")

    def test_no_evidence_with_contract_is_no_verifiable_progress(self):
        v = sup.verdict({"title": "x"},
                        contract={"status": "confirmed", "definition_of_done": ["测试通过"]},
                        evidence=[])
        self.assertEqual(v["verdict"], sup.NO_VERIFIABLE_PROGRESS)
        self.assertIn("没有可核实的进展", v["why"])

    def test_boolean_done_is_rejected_instead_of_awarding_high_confidence(self):
        """Goal 2026-10-17：`is_done=True` 是已废弃的零证据旁路，必须显式失败。"""
        with self.assertRaisesRegex(ValueError, "is_done"):
            sup.verdict({"title": "x"}, contract=None, evidence=[], is_done=True)
        # 即使调用方手里有契约，也不能用一个布尔值绕过判据。
        with self.assertRaisesRegex(ValueError, "is_done"):
            sup.verdict({"title": "x"},
                        contract={"status": "confirmed", "definition_of_done": ["测试通过"]},
                        evidence=[], is_done=True)

    def test_task_status_done_is_not_implicit_completion(self):
        """任务记录里写着 done ≠ 完成证据；Cairn 状态也不是这里的通用权威。"""
        v = sup.verdict({"title": "x", "status": "done"}, contract=None, evidence=[])
        self.assertEqual(v["verdict"], sup.UNKNOWN)
        self.assertIsNone(v["completion_authority"])

    def test_legacy_free_text_checkins_cannot_enter_the_task_verdict(self):
        """自由文本必须先落成任务关联证据，不能再直接送进 verdict()。"""
        with self.assertRaises(TypeError):
            sup.verdict({"title": "x"}, contract=None, evidence=[],
                        checkins=["做完了"])


# ============================================================ 归因（不评价人）
class TestCauses(SupBase):
    def test_postponed_task_blames_structure_not_the_person(self):
        causes = sup.postponement_causes(
            {"title": "写报告", "due_at": "2026-10-05", "created_at": "2026-09-01"},
            {"due_changes": 2, "due_timeline": ["2026-09-28", "2026-10-02", "2026-10-05"],
             "observed_days": 3})
        kinds = [c["cause"] for c in causes]
        self.assertIn("时间估计不准", kinds)
        self.assertTrue(any("不是对自律" in c["evidence"] for c in causes),
                        "必须写明这是结构性推断，不是人格评价")

    def test_clean_task_says_nothing_alarming(self):
        causes = sup.postponement_causes({"title": "x", "due_at": "2099-01-01"}, {})
        self.assertEqual(causes[0]["cause"], "没有明显异常")


# ============================================================ 监督（真数据）
class TestSupervise(SupBase):
    def test_supervise_reports_unknown_and_asks_for_contracts(self):
        self.cairn()
        result = sup.supervise(self.svc, limit=5, now=NOW, contracts=self.contracts)
        self.assertEqual(result["data"]["checked"], 1)
        self.assertEqual(result["data"]["by_verdict"], {"UNKNOWN": 1})
        self.assertEqual(result["data"]["needs_contract"], 1)
        self.assertTrue(result["data"]["contract_drafts"])
        self.assertTrue(any("没有完成条件" in u for u in result["unknowns"]))
        text = sup.render(result)
        self.assertIn("任务监督", text)
        self.assertIn("不评价自律", text)

    def test_supervise_uses_snapshot_history_for_causes(self):
        self.cairn()
        ref = "ext:cairn:task:aaaa-1111"
        stats = {ref: {"due_changes": 3, "due_timeline": ["2026-09-20", "2026-10-10"],
                       "observed_days": 2}}
        result = sup.supervise(self.svc, limit=5, now=NOW, contracts=self.contracts,
                               snapshot_stats=stats)
        row = result["data"]["rows"][0]
        self.assertEqual(row["due_changes"], 3)
        self.assertTrue(any(c["cause"] == "时间估计不准" for c in row["causes"]))

    def test_supervision_never_writes_to_cairn(self):
        fake = self.cairn()
        sup.supervise(self.svc, limit=5, now=NOW, contracts=self.contracts)
        public = {m for m in dir(fake) if not m.startswith("_")}
        self.assertLessEqual(public, {"calls", "error", "tasks", "tasks_full",
                                      "focus_sessions", "set_focus"})


# ============================================================ 专注时段复盘
class TestFocus(SupBase):
    def open_row(self, sid="f1", started="2026-10-12T19:00:00+08:00", ended=None):
        return {"id": sid, "label": "线性代数", "started_at": started, "ended_at": ended,
                "minutes": 60, "created_at": started}

    def test_open_session_gets_a_pre_snapshot_once(self):
        self.cairn(focus=[self.open_row()])
        store = focus_mod.FocusStore(self.dir)
        first = focus_mod.capture(self.svc, store=store, now=NOW)
        self.assertEqual(first["opened"], 1)
        again = focus_mod.capture(self.svc, store=store, now=NOW)
        self.assertEqual(again["opened"], 0, "同一个时段不能重复开")
        rec = store.all()[0]
        self.assertEqual(rec["status"], "open")
        self.assertIn("evidence_total", rec["pre_snapshot"])

    def test_finished_session_without_evidence_asks_one_question(self):
        self.cairn(focus=[self.open_row(ended="2026-10-12T20:00:00+08:00")])
        store = focus_mod.FocusStore(self.dir)
        res = focus_mod.capture(self.svc, store=store, now=NOW)
        self.assertEqual(res["needs_checkin"], 1)
        rec = store.all()[0]
        self.assertIsNone(rec["evaluation"]["verdict"])
        self.assertIn("我不猜", rec["evaluation"]["why"])
        self.assertIn("checkin", focus_mod.render_session(rec))

    def test_finished_session_with_evidence_is_reviewed_not_completed(self):
        from tests import fakes
        from university_os.evidence.model import Evidence
        self.cairn(focus=[self.open_row(ended="2026-10-12T20:00:00+08:00")])
        self.svc.evidence.add(Evidence(source="git:test", source_type="GIT",
                                       subject="linear-algebra/hw3.md",
                                       event="file_modified",
                                       timestamp="2026-10-12T19:20:00+08:00",
                                       confidence="MEDIUM", provenance={"token": "t1"}))
        store = focus_mod.FocusStore(self.dir)
        res = focus_mod.capture(self.svc, store=store, now=NOW)
        self.assertEqual(res["reviewed"], 1)
        rec = store.all()[0]
        self.assertEqual(rec["evidence_count"], 1)
        self.assertEqual(rec["evaluation"]["verdict"], "PARTIALLY_COMPLETED")
        self.assertIn("不能说「做完了」", rec["evaluation"]["why"])

    def test_checkin_records_user_words_as_evidence(self):
        self.cairn(focus=[self.open_row(ended="2026-10-12T20:00:00+08:00")])
        store = focus_mod.FocusStore(self.dir)
        focus_mod.capture(self.svc, store=store, now=NOW)
        ref = store.all()[0]["ref"]
        before = len(self.svc.evidence.all())
        res = focus_mod.check_in(self.svc, ref, "做了一半，被环境问题卡住", store=store)
        self.assertEqual(res["verdict"], "BLOCKED")
        self.assertEqual(len(self.svc.evidence.all()), before + 1, "确认要落成证据")
        ev = self.svc.evidence.col.get(res["evidence_id"])
        self.assertEqual(ev["source_type"], "USER")
        self.assertEqual(ev["event"], "user_checkin")
        self.assertEqual(ev["related_task"], "", "没有任务身份时不能猜一个任务")
        self.assertIsNone(store.get(ref)["evaluation"].get("completion_authority"))
        self.assertEqual(store.get(ref)["status"], "reviewed")

    def test_cairn_without_focus_is_reported_not_invented(self):
        self.cairn(focus=[])
        res = focus_mod.capture(self.svc, store=focus_mod.FocusStore(self.dir), now=NOW)
        self.assertTrue(res["ok"])
        self.assertEqual((res["opened"], res["reviewed"], res["needs_checkin"]), (0, 0, 0))


# ============================================================ 两个工作流（走 Runner）
class TestWorkflows(SupBase):
    def test_task_supervision_workflow(self):
        self.cairn()
        rec = workflow_runner.run(self.svc, "task_supervision",
                                  scheduled_at="2026-10-12T20:00:00+08:00")
        self.assertEqual(rec["status"], "done")
        text = pathlib.Path(rec["report_path"]).read_text(encoding="utf-8")
        self.assertIn("任务监督", text)
        self.assertTrue(rec["actions_proposed"], "草案要作为待确认动作报出来")
        self.assertTrue(all(a["executed"] is False for a in rec["actions_proposed"]))

    def test_focus_review_workflow_with_no_sessions(self):
        self.cairn(focus=[])
        rec = workflow_runner.run(self.svc, "focus_session_review",
                                  scheduled_at="2026-10-12T20:30:00+08:00")
        self.assertEqual(rec["status"], "done")
        text = pathlib.Path(rec["report_path"]).read_text(encoding="utf-8")
        self.assertIn("没有专注记录", text)
        self.assertIn("不会为了", text, "要说明它不会编一段专注")


# ============================================================ 起草时的"完成条件起点"
class TestDraftSuggestions(SupBase):
    """2026-10-16：草案不能是空壳 —— 空壳确认了还是 UNKNOWN。"""

    def test_submission_task_gets_receipt_sentence(self):
        shape = task_contracts.suggest_completion({"title": "[学业] 学生登记表：10/16 13:00 提交"})
        self.assertEqual(shape["kind"], "提交")
        self.assertTrue(shape["definition_of_done"] and shape["required_evidence"])
        self.assertIn("回执", " ".join(shape["required_evidence"]))

    def test_practice_task_is_not_classified_as_output(self):
        """`完成 5 题` 的凭据是完成量，不是产物文件 —— 分类顺序错了会给出误导的起点。"""
        self.assertEqual(task_contracts.suggest_completion({"title": "[ACM] OJ 本周 5 题"})["kind"], "练习")
        self.assertEqual(task_contracts.suggest_completion(
            {"title": "完成 TOEFL 完整定位模考，记录四科弱项"})["kind"], "练习")

    def test_output_and_ask_tasks(self):
        self.assertEqual(task_contracts.suggest_completion({"title": "[科研] 确定技术栈 + 搭建最小 skeleton"})["kind"], "产出")
        self.assertEqual(task_contracts.suggest_completion({"title": "问清 MATH1860J 期中形式"})["kind"], "问清")

    def test_unclassified_keeps_placeholder_instead_of_inventing(self):
        shape = task_contracts.suggest_completion({"title": "阿巴阿巴"})
        self.assertEqual(shape["kind"], "未分类")
        self.assertIn("请补", " ".join(shape["definition_of_done"] + shape["required_evidence"]))
        self.assertEqual(task_contracts.suggest_completion({})["kind"], "未分类")

    def test_draft_carries_the_sentence_but_still_needs_a_human(self):
        draft = task_contracts.draft_from_task(
            {"title": "Honors Mathematics II · Assignment 3", "due_at": "2026-10-16", "id": "abc-1234"})
        self.assertTrue(draft["definition_of_done"] and draft["required_evidence"])
        self.assertEqual(draft["ref"], "ext:cairn:task:abc-1234")
        rec = self.contracts.upsert_draft(draft["ref"], **{
            k: draft[k] for k in ("objective", "definition_of_done", "required_evidence")})
        self.assertEqual(rec["status"], "draft-only", "草案不能自己生效")
        self.assertIsNone(self.contracts.get(draft["ref"]).get("confirmed_at"))
        with self.assertRaises(PermissionError):
            self.contracts.set(draft["ref"], by="agent", definition_of_done=["x"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
