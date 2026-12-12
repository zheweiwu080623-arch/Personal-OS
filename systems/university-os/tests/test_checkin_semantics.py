"""Check-in classification and task-link evidence semantics.

These tests pin the boundary between a user's words and task completion:
free text is classified conservatively, session-only observations stay
unlinked, and only an explicit task reference can create user-confirmation
evidence usable by a task contract.
"""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests.test_phase9_reliability import FakeCairn                         # noqa: E402
from university_os import checkin, config, focus as focus_mod, supervision as sup  # noqa: E402
from university_os.evidence.model import HIGH, Evidence                     # noqa: E402
from university_os.orchestrator import build_services                       # noqa: E402
from university_os.tools.cairn import CairnAdapter                           # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 10, 17, 20, 0, tzinfo=TZ)
REF = "ext:cairn:task:aaaa-1111"


class TestCheckInClassifier(unittest.TestCase):
    def test_required_conservative_classifications(self):
        cases = (
            ("做完了", checkin.COMPLETION),
            ("已经完成", checkin.COMPLETION),
            ("没完成了", checkin.NOT_COMPLETED),
            ("还没做完", checkin.NOT_COMPLETED),
            ("尚未完成", checkin.NOT_COMPLETED),
            ("not done yet", checkin.NOT_COMPLETED),
            ("I'm not done", checkin.NOT_COMPLETED),
            ("undone", checkin.NOT_COMPLETED),
            ("只做了一半", checkin.PARTIAL),
            ("卡住了", checkin.BLOCKED),
            ("", checkin.UNKNOWN),
            ("不知道算不算完成", checkin.UNKNOWN),
            ("完成了吗？", checkin.UNKNOWN),
            ("maybe done", checkin.UNKNOWN),
            ("做完发我", checkin.UNKNOWN),
            ("做完了，但是还没提交", checkin.NOT_COMPLETED),
            ("做完了，不过还要检查", checkin.UNKNOWN),
            ("completed but pending review", checkin.UNKNOWN),
        )
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(checkin.classify_checkin(text).intent, want)

    def test_negation_beats_positive_keywords(self):
        for text in ("还没做完，但差不多完成了",
                     "not done yet, almost finished",
                     "尚未完成，I thought I finished"):
            with self.subTest(text=text):
                self.assertEqual(checkin.classify_checkin(text).intent,
                                 checkin.NOT_COMPLETED)

    def test_partial_and_blocked_never_become_completion(self):
        self.assertEqual(checkin.classify_checkin("没做完，只做了一半").intent,
                         checkin.PARTIAL)
        self.assertEqual(checkin.classify_checkin("只做了一半，被环境问题卡住").intent,
                         checkin.BLOCKED)

    # 2026-10-17 对抗矩阵（审计发现的可达误报）：这些说法**都不**构成肯定完成声明。
    # 允许的语义类：疑问 / 不确定 → UNKNOWN；明确否定 → NOT_COMPLETED；
    # 接近完成 / 部分进展 → UNKNOWN 或 PARTIAL。
    # 唯一硬性要求：绝不允许 COMPLETION（affirmative=True）。
    # 期望值不得为了通过测试而放宽 —— 若实现选择别的非完成语义类，失败信息会列出允许集合。
    ADVERSARIAL_CHECKINS = (
        ("做完了吗", {checkin.UNKNOWN}, "疑问（「吗」）不是完成声明"),
        ("是不是做完了", {checkin.UNKNOWN}, "疑问（「是不是」）不是完成声明"),
        ("差不多做完了", {checkin.UNKNOWN, checkin.PARTIAL}, "接近完成不是完成"),
        ("快做完了", {checkin.UNKNOWN, checkin.PARTIAL}, "接近完成不是完成"),
        ("应该做完了", {checkin.UNKNOWN, checkin.PARTIAL}, "不确定（「应该」）不是完成"),
        ("almost done", {checkin.UNKNOWN, checkin.PARTIAL}, "near completion is not completion"),
        ("nearly finished", {checkin.UNKNOWN, checkin.PARTIAL}, "near completion is not completion"),
        ("not quite done", {checkin.NOT_COMPLETED}, "explicit negation"),
        ("never done", {checkin.NOT_COMPLETED}, "explicit negation"),
        ("90% done", {checkin.UNKNOWN, checkin.PARTIAL}, "partial progress is not completion"),
        ("can't say it's done", {checkin.UNKNOWN}, "uncertainty is not completion"),
        ("done for now", {checkin.UNKNOWN}, "ambiguous/temporary is not completion"),
    )

    def test_adversarial_phrasings_never_classify_as_completion(self):
        for text, allowed, why in self.ADVERSARIAL_CHECKINS:
            with self.subTest(text=text):
                got = checkin.classify_checkin(text)
                self.assertFalse(got.affirmative,
                                 f"{text!r} 不能是肯定完成（{why}）：{got.intent}")
                self.assertNotEqual(got.intent, checkin.COMPLETION,
                                    f"{text!r} 不能判 COMPLETION（{why}）")
                self.assertIn(got.intent, allowed,
                              f"{text!r} 的语义类应为 {sorted(allowed)}（{why}），实际 {got.intent}")

    def test_positive_completion_statements_stay_affirmative(self):
        for text in ("做完了", "已经完成", "全部完成", "task complete"):
            with self.subTest(text=text):
                got = checkin.classify_checkin(text)
                self.assertEqual(got.intent, checkin.COMPLETION,
                                 f"{text!r} 应保持肯定完成，实际 {got.intent}")
                self.assertTrue(got.affirmative, f"{text!r} 应 affirmative=True")


class TestCairnFocusIdentity(unittest.TestCase):
    def test_adapter_preserves_only_explicit_task_references(self):
        adapter = CairnAdapter("http://example.invalid")
        adapter._get = lambda path: {"focus": [
            {"id": "f1", "label": "A", "task_ref": REF},
            {"id": "f2", "label": "B", "task_id": "aaaa-1111"},
            {"id": "f3", "label": "C"},
        ]}
        rows = adapter.focus_sessions()["data"]["sessions"]
        self.assertEqual([r["task_ref"] for r in rows], [REF, "aaaa-1111", ""])


class CheckInIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-checkin-",
                                               dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.store = focus_mod.FocusStore(self.dir)

    def review(self, sid: str = "f1", *, task_ref: str = ""):
        fake = FakeCairn([{"title": "写实验报告", "status": "todo", "priority": 1,
                           "due_at": "2026-10-18", "id": "aaaa-1111"}])
        fake.set_focus([{
            "id": sid, "label": "线性代数",
            "started_at": "2026-10-17T19:00:00+08:00",
            "ended_at": "2026-10-17T20:00:00+08:00",
            "minutes": 60, "created_at": "2026-10-17T19:00:00+08:00",
            "task_ref": task_ref,
        }])
        self.svc.cairn = fake
        focus_mod.capture(self.svc, store=self.store, now=NOW)
        return fake, self.store.get(f"cairn:focus:{sid}")

    def test_explicit_affirmative_creates_traceable_task_confirmation(self):
        fake, rec = self.review()
        status_before = fake._tasks[0]["status"]
        res = focus_mod.check_in(self.svc, rec["ref"], "做完了",
                                 task_ref=REF, store=self.store)
        ev = self.svc.evidence.get(res["evidence_id"])

        self.assertEqual(ev["source_type"], "USER")
        self.assertEqual(ev["event"], "user_confirmed_done")
        self.assertEqual(ev["related_task"], REF)
        self.assertEqual(ev["confidence"], "CONFIRMED")
        self.assertEqual(ev["data"]["note"], "做完了")
        self.assertEqual(ev["provenance"]["adapter"], "focus-checkin")
        self.assertEqual(ev["provenance"]["session"], rec["ref"])
        self.assertEqual(res["completion_authority"], "user_declared")
        self.assertFalse(res["machine_checked"])
        self.assertFalse(res["task_state_changed"])
        self.assertEqual(fake._tasks[0]["status"], status_before)
        self.assertEqual(self.svc.plan.col("tasks").all(), [])

    def test_duplicate_affirmative_reuses_the_same_evidence_id(self):
        _, rec = self.review()
        first = focus_mod.check_in(self.svc, rec["ref"], "做完了",
                                   task_ref=REF, store=self.store)
        count = len(self.svc.evidence.all())
        second = focus_mod.check_in(self.svc, rec["ref"], "做完了",
                                    task_ref=REF, store=self.store)
        self.assertEqual(first["evidence_id"], second["evidence_id"])
        self.assertEqual(len(self.svc.evidence.all()), count)
        self.assertTrue(second["evidence_id"])

    def test_unlinked_affirmative_never_picks_a_task(self):
        _, rec = self.review()
        res = focus_mod.check_in(self.svc, rec["ref"], "做完了",
                                 store=self.store)
        ev = self.svc.evidence.get(res["evidence_id"])
        self.assertEqual(ev["event"], "user_checkin")
        self.assertEqual(ev["related_task"], "")
        self.assertEqual(ev["data"]["task"], "")
        self.assertEqual(res["task_ref"], "")
        self.assertFalse(any(e.get("event") == "user_confirmed_done"
                             for e in self.svc.evidence.all()))

    def test_explicit_focus_session_link_is_used_without_title_matching(self):
        _, rec = self.review("f-linked", task_ref=REF)
        res = focus_mod.check_in(self.svc, rec["ref"], "做完了", store=self.store)
        self.assertEqual(res["task_ref"], REF)
        self.assertEqual(res["task_ref_source"], "focus_session")
        self.assertEqual(res["evidence_event"], "user_confirmed_done")
        ev = self.svc.evidence.get(res["evidence_id"])
        self.assertEqual(ev["related_task"], REF)

    def test_non_affirmative_messages_create_no_completion_evidence(self):
        cases = (
            ("f-neg", "还没做完", checkin.NOT_COMPLETED),
            ("f-part", "只做了一半", checkin.PARTIAL),
            ("f-block", "卡住了", checkin.BLOCKED),
            ("f-unknown", "不知道算不算完成", checkin.UNKNOWN),
        )
        for sid, note, want in cases:
            with self.subTest(note=note):
                _, rec = self.review(sid)
                res = focus_mod.check_in(self.svc, rec["ref"], note,
                                         task_ref=REF, store=self.store)
                self.assertEqual(res["classification"]["intent"], want)
                ev = self.svc.evidence.get(res["evidence_id"])
                self.assertEqual(ev["event"], "user_checkin")
                self.assertNotEqual(ev["event"], "user_confirmed_done")
                self.assertIsNone(res["completion_authority"])
        self.assertFalse(any(e.get("event") == "user_confirmed_done"
                             for e in self.svc.evidence.all()))

    def test_task_linked_confirmation_satisfies_evidence_and_user_policy(self):
        _, rec = self.review()
        confirmation = focus_mod.check_in(self.svc, rec["ref"], "做完了",
                                          task_ref=REF, store=self.store)
        tests = self.svc.evidence.add(Evidence(
            source="local", source_type="AGENT", subject="测试结果",
            event="tests_passed", data={"suite": "uos"},
            timestamp=NOW.isoformat(), confidence=HIGH, related_task=REF))
        contract = {
            "ref": REF, "status": "confirmed",
            "permitted_completion_policy": "evidence_and_user",
            "required_evidence": [{"kind": "tests_passed", "params": {"suite": "uos"}}],
        }
        evaluator = sup.TaskEvaluator(self.svc.evidence, self.svc.plan)
        out = sup.machine_verdict(REF, contract, evaluator)

        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])
        self.assertEqual(out["completion_authority"], sup.AUTHORITY_MACHINE_AND_USER)
        self.assertTrue(out["machine_checked"])
        self.assertIn(confirmation["evidence_id"], out["evidence_ids"])
        self.assertIn(tests["id"], out["evidence_ids"])
        self.assertEqual(out["claim"]["text"], "做完了")

    def test_adversarial_checkins_with_explicit_task_create_no_confirmation(self):
        """12 条对抗输入 + 显式任务引用：只能落 user_checkin，不能产生 user_confirmed_done。

        这是审计发现的可达误报的集成层回归：分类器判错 -> 证据层就会写出
        user_confirmed_done -> evidence_and_user 契约会把任务判成完成。
        """
        for i, (note, allowed, why) in enumerate(TestCheckInClassifier.ADVERSARIAL_CHECKINS):
            with self.subTest(note=note):
                _, rec = self.review(f"f-adv-{i}")
                res = focus_mod.check_in(self.svc, rec["ref"], note,
                                         task_ref=REF, store=self.store)
                intent = res["classification"]["intent"]
                self.assertFalse(res["classification"]["affirmative"],
                                 f"{note!r} 不能是肯定完成（{why}）：{intent}")
                self.assertIn(intent, allowed,
                              f"{note!r} 的语义类应为 {sorted(allowed)}（{why}），实际 {intent}")
                self.assertEqual(res["evidence_event"], "user_checkin",
                                 f"{note!r} 不能落成 user_confirmed_done")
                self.assertIsNone(res["completion_authority"],
                                  f"{note!r} 不能带完成权威")
                self.assertFalse(res["task_state_changed"],
                                 f"{note!r} 不能改任务状态")
                ev = self.svc.evidence.get(res["evidence_id"])
                self.assertEqual(ev["event"], "user_checkin",
                                 f"{note!r} 的证据事件应为 user_checkin")
                self.assertEqual(ev["data"]["note"], note)
                self.assertFalse(
                    any(e.get("event") == "user_confirmed_done"
                        for e in self.svc.evidence.all()),
                    f"{note!r} 之后库里不应出现任何 user_confirmed_done")


if __name__ == "__main__":
    unittest.main(verbosity=2)
