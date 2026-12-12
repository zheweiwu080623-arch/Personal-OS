"""证据驱动的任务完成判定（Goal: Evidence-Backed Task Completion Loop / Phase 6）。

钉住六件事：有提交+文件+测试通过就 DONE（不需要谁说"做完了"）；证据不全就 PARTIAL 并列出还差哪条；
完全没有证据是 UNKNOWN（正常结果）；证据挂在别的任务上不算（身份 > 标题相似）；判据被证据否定就 BLOCKED；
策略要求人确认时，证据齐了也只到 PARTIAL。另外钉住对外只有四档状态。
"""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, supervision as sup, task_contracts      # noqa: E402
from university_os.evidence.model import HIGH, Evidence                   # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 10, 16, 20, 0, tzinfo=TZ)
REF = "ext:cairn:task:11112222-3333-4444-5555-666677778888"
OTHER = "ext:cairn:task:99998888-7777-6666-5555-444433332222"


class CompletionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-ebc-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.contracts = task_contracts.TaskContractStore(self.dir)
        self.ev = self.svc.evidence
        self.evaluator = sup.TaskEvaluator(self.ev, getattr(self.svc, "plan", None))

    def evidence(self, event, *, task=REF, data=None, confidence=HIGH, subject="决策日志"):
        rec = self.ev.add(Evidence(source="local", source_type="FILESYSTEM", subject=subject,
                                   event=event, data=dict(data or {}), related_task=task,
                                   confidence=confidence, timestamp=NOW.isoformat()))
        return rec["id"]

    def user_evidence(self, text="做完了", *, task=REF, source_type="USER"):
        rec = self.ev.add(Evidence(
            source="user:test", source_type=source_type,
            subject=f"task:{task or 'unlinked'}", event="user_confirmed_done",
            data={"note": text, "task": task}, related_task=task,
            confidence="CONFIRMED", timestamp=NOW.isoformat(),
            provenance={"adapter": "test", "channel": "user"}))
        return rec["id"]

    def contract(self, *, policy="evidence_only", required=None):
        return {"ref": REF, "status": "confirmed", "permitted_completion_policy": policy,
                "objective": "建决策日志",
                "definition_of_done": [{"description": "做出可用的决策日志"}],
                "required_evidence": required if required is not None else [
                    {"kind": "commit_exists", "params": {"repo": "cairn"}},
                    {"kind": "file_exists", "params": {"path__endswith": "lib/decision-log.mjs"}},
                    {"kind": "tests_passed", "params": {"suite": "cairn-portable"}},
                ]}

    def judge(self, contract, task=None):
        return sup.verdict(task or {"id": "11112222-3333-4444-5555-666677778888"},
                           contract=contract, evidence=[], evaluator=self.evaluator, ref=REF)


class TestEvidenceBackedCompletion(CompletionBase):
    def test_full_evidence_reaches_done_without_anyone_saying_done(self):
        self.evidence("commit_created", data={"repo": "cairn", "sha": "abc1234"})
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        self.evidence("tests_passed", data={"suite": "cairn-portable", "total": 131})
        out = self.judge(self.contract())
        self.assertEqual(out["verdict"], sup.COMPLETED)
        self.assertEqual(sup.OUTWARD_STATE[out["verdict"]], "DONE")
        self.assertTrue(out["machine_checked"])
        self.assertEqual(len(out["evidence_ids"]), 3, "三条判据各自的证据都要列出来")
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["confidence"], HIGH)
        self.assertEqual(out["completion_authority"], sup.AUTHORITY_MACHINE)
        self.assertEqual({c["judgement"] for c in out["criteria"]}, {"SATISFIED"})

    def test_manual_criteria_can_never_be_machine_satisfied(self):
        """`manual` 在契约文档里就是「机器判不了、只能等人」—— 不能被任何正面证据顶替。"""
        self.evidence("commit_created", data={"repo": "cairn"})
        out = self.judge(self.contract(required=[{"kind": "manual"}]))
        self.assertEqual(out["criteria"][0]["judgement"], "UNKNOWN")
        self.assertNotEqual(out["verdict"], sup.COMPLETED)
        self.assertIsNone(out["completion_authority"])

    def test_evidence_only_preserves_declaration_but_rejects_it_as_a_substitute(self):
        user_id = self.user_evidence("做完了")
        out = self.judge(self.contract(policy="evidence_only", required=[
            {"kind": "tests_passed", "params": {"suite": "cairn-portable"}}]))
        self.assertNotEqual(out["verdict"], sup.COMPLETED)
        self.assertIsNone(out["completion_authority"])
        self.assertEqual(out["claim"]["evidence_id"], user_id)
        self.assertEqual(out["claim"]["text"], "做完了")
        self.assertNotIn(user_id, out["evidence_ids"],
                         "未声明的用户确认不能混进完成依据")

    def test_user_confirmation_must_come_from_a_user_source(self):
        forged = self.user_evidence("做完了", source_type="AGENT")
        out = self.judge(self.contract(policy="evidence_only", required=[
            {"kind": "user_confirmation"}]))
        self.assertNotEqual(out["verdict"], sup.COMPLETED)
        self.assertNotIn(forged, out["evidence_ids"])
        self.assertIsNone(out["completion_authority"])

    def test_evidence_only_can_use_an_explicit_user_confirmation_criterion(self):
        user_id = self.user_evidence("做完了")
        out = self.judge(self.contract(policy="evidence_only", required=[
            {"kind": "user_confirmation"}]))
        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])
        self.assertEqual(out["completion_authority"], sup.AUTHORITY_MACHINE)
        self.assertEqual(out["evidence_ids"], [user_id])
        self.assertEqual(out["claim"]["evidence_id"], user_id)

    def test_machine_and_user_completion_requires_and_lists_both_sides(self):
        evidence_id = self.evidence("tests_passed", data={"suite": "cairn-portable"})
        user_id = self.user_evidence("做完了")
        out = self.judge(self.contract(policy="evidence_and_user", required=[
            {"kind": "tests_passed", "params": {"suite": "cairn-portable"}}]))
        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])
        self.assertEqual(out["completion_authority"], sup.AUTHORITY_MACHINE_AND_USER)
        self.assertTrue(out["machine_checked"])
        self.assertEqual(set(out["evidence_ids"]), {evidence_id, user_id})
        self.assertEqual(out["claim"]["evidence_id"], user_id)
        self.assertEqual({c["judgement"] for c in out["criteria"]}, {"SATISFIED"})

        self.evidence("commit_created", data={"repo": "cairn"})
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        self.evidence("tests_passed", data={"suite": "cairn-portable"})
        machine = self.judge(self.contract())
        self.assertEqual(machine["verdict"], sup.COMPLETED)
        self.assertEqual(machine["completion_authority"], sup.AUTHORITY_MACHINE)
        self.assertEqual(machine["confidence"], HIGH)
        self.assertTrue(machine["machine_checked"])
        self.assertEqual(len(machine["evidence_ids"]), 3)

    def test_partial_evidence_lists_what_is_missing(self):
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        out = self.judge(self.contract())
        self.assertEqual(out["verdict"], sup.PARTIALLY_COMPLETED)
        self.assertEqual(sup.OUTWARD_STATE[out["verdict"]], "PARTIAL")
        self.assertTrue(out["missing"], "要写清还差哪条判据")
        self.assertIn("还差", out["why"])

    def test_no_evidence_is_unknown_not_partial(self):
        out = self.judge(self.contract())
        self.assertEqual(out["verdict"], sup.UNKNOWN)
        self.assertEqual(sup.OUTWARD_STATE[out["verdict"]], "UNKNOWN")
        self.assertIn("还没有任何一条判据", out["why"])
        self.assertIsNone(out["completion_authority"])
        self.assertEqual(out["evidence_ids"], [])

    def test_evidence_linked_to_another_task_does_not_count(self):
        self.evidence("commit_created", data={"repo": "cairn"}, task=OTHER)
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"}, task=OTHER)
        self.evidence("tests_passed", data={"suite": "cairn-portable"}, task=OTHER)
        out = self.judge(self.contract())
        self.assertEqual(out["verdict"], sup.UNKNOWN, "挂在别人身上不算这个任务的证据")
        self.assertEqual(out["evidence_ids"], [])
        self.assertIsNone(out["completion_authority"])

    def test_params_do_not_match_a_different_artifact(self):
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/other.mjs"})
        out = self.judge(self.contract())
        self.assertNotEqual(out["verdict"], sup.COMPLETED)
        self.assertIn(out["criteria"][1]["judgement"], ("UNKNOWN", "UNSATISFIED"))

    def test_contradicting_evidence_blocks(self):
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        contract = self.contract(required=[
            {"kind": "file_absent", "params": {"path__endswith": "lib/decision-log.mjs"}}])
        out = self.judge(contract)
        self.assertEqual(out["verdict"], sup.BLOCKED)
        self.assertEqual(sup.OUTWARD_STATE[out["verdict"]], "BLOCKED")

    def test_policy_requiring_user_confirmation_is_not_done_on_evidence_alone(self):
        self.evidence("commit_created", data={"repo": "cairn"})
        self.evidence("file_exists", data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        self.evidence("tests_passed", data={"suite": "cairn-portable"})
        out = self.judge(self.contract(policy="evidence_and_user"))
        self.assertEqual(out["verdict"], sup.PARTIALLY_COMPLETED)
        self.assertIn("你本人确认", out["why"])
        self.assertIsNone(out["completion_authority"])
        self.assertTrue(out["machine_checked"])

    def test_evidence_and_user_missing_evidence_cannot_complete_from_confirmation(self):
        self.user_evidence("做完了")
        out = self.judge(self.contract(policy="evidence_and_user", required=[
            {"kind": "tests_passed", "params": {"suite": "cairn-portable"}}]))
        self.assertNotEqual(out["verdict"], sup.COMPLETED)
        self.assertIsNone(out["completion_authority"])
        self.assertTrue(out["missing"])
        self.assertEqual(out["claim"]["text"], "做完了")

    def test_retired_user_confirmation_only_policy_is_surfaced_as_unsupported(self):
        self.user_evidence("做完了")
        out = self.judge(self.contract(policy="user_confirmation_only", required=[
            {"kind": "user_confirmation"}]))
        self.assertEqual(out["verdict"], sup.UNKNOWN)
        self.assertIn("不受支持", out["why"])
        self.assertIsNone(out["completion_authority"])
        self.assertFalse(out["machine_checked"])

    def test_criteria_compilation_is_explicit_about_what_it_cannot_use(self):
        crits = sup.criteria_of({"required_evidence": [
            "tests_passed",
            {"kind": "file_exists", "params": {"path": "x"}},
            "随便写的一句话",
            {"kind": "不存在的种类"},
        ]})
        self.assertEqual([c["kind"] for c in crits], ["tests_passed", "file_exists"])
        self.assertIsNone(sup.machine_verdict(REF, {"required_evidence": ["一句话"]}, self.evaluator))

    def test_human_sentence_contract_still_takes_the_old_path(self):
        contract = {"ref": REF, "status": "confirmed",
                    "permitted_completion_policy": "evidence_and_user",
                    "definition_of_done": ["把决策日志做完"],
                    "required_evidence": ["（人看的一句话）"]}
        out = self.judge(contract)
        self.assertEqual(out["verdict"], sup.NO_VERIFIABLE_PROGRESS)
        self.assertFalse(out.get("machine_checked"))


class TestSourceUnavailable(CompletionBase):
    """来源不可用 → 如实说"不知道"，不能当成"没有任务/没有证据"。"""

    def test_cairn_down_is_reported_not_faked(self):
        class Boom:
            def tasks_full(self, limit=300):
                raise RuntimeError("连接被拒绝（测试用）")

        self.svc.cairn = Boom()
        out = sup.supervise(self.svc, limit=3, now=NOW, contracts=self.contracts)
        self.assertFalse(out["data"]["task_source"]["available"])
        self.assertEqual(out["data"]["rows"], [])
        self.assertTrue(any("Cairn" in u for u in out["unknowns"]), out["unknowns"])


class TestTaskIsolation(CompletionBase):
    """2026-10-17：**任务归属优先于 subject**。别的任务的证据永不参与本任务判定。

    这些用例都断言**任务级结论**（不是只断言某个 helper 返回的列表）。
    """

    def contract_with_subject(self, subject):
        return {"ref": REF, "status": "confirmed", "permitted_completion_policy": "evidence_only",
                "definition_of_done": [{"description": "有可核实的文件证据"}],
                "required_evidence": [{"kind": "file_exists", "subject": subject,
                                       "params": {"path__endswith": "lib/decision-log.mjs"}}]}

    def test_other_task_evidence_cannot_be_pulled_in_by_matching_subject(self):
        self.evidence("file_exists", task=OTHER, subject="S",
                      data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        out = self.judge(self.contract_with_subject("S"))
        self.assertEqual(out["verdict"], sup.UNKNOWN, out["why"])
        self.assertEqual(out["evidence_ids"], [])
        self.assertNotEqual(sup.OUTWARD_STATE[out["verdict"]], "DONE")

    def test_unassociated_evidence_with_subject_follows_the_documented_rule(self):
        """没有任务归属 ≠ 归属到别的任务：这类证据仍按"判据显式写了 subject"参与。"""
        self.evidence("file_exists", task="", subject="S",
                      data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        out = self.judge(self.contract_with_subject("S"))
        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])
        self.assertEqual(len(out["evidence_ids"]), 1)

    def test_evidence_linked_to_this_task_is_eligible_regardless_of_subject(self):
        self.evidence("file_exists", task=REF, subject="完全不同的名字",
                      data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        out = self.judge(self.contract_with_subject("S"))
        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])

    def test_other_task_with_a_different_subject_is_rejected(self):
        self.evidence("file_exists", task=OTHER, subject="别的主题",
                      data={"path": "D:/x/cairn/lib/decision-log.mjs"})
        out = self.judge(self.contract_with_subject("S"))
        self.assertEqual(out["verdict"], sup.UNKNOWN, out["why"])

    def test_other_task_evidence_alone_keeps_the_three_criteria_task_unknown(self):
        """用真实案例的那种三判据契约，把证据全挂到 B：A 必须仍是 UNKNOWN。"""
        for ev, data in (("commit_created", {"repo": "cairn"}),
                         ("file_exists", {"path": "D:/x/cairn/lib/decision-log.mjs"}),
                         ("tests_passed", {"suite": "cairn-portable"})):
            self.evidence(ev, task=OTHER, data=data)
        out = self.judge(self.contract())
        self.assertEqual(out["verdict"], sup.UNKNOWN, out["why"])
        self.assertEqual(out["evidence_ids"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
