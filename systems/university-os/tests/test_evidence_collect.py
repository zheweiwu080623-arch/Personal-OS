"""证据采集器的验证（Git 事实 + 白名单测试套件 → 显式挂到任务上）。

要点：命令只有白名单里的那几条；采不到就如实报错（不生成"大概是"的证据）；
解析不出结果时不编数字；Git 事实来自真实 `git log`（只读）。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, supervision as sup                       # noqa: E402
from university_os.evidence import collect as collector                    # noqa: E402
from university_os.orchestrator import build_services                      # noqa: E402

# 不写死本机路径（红队测试也管测试代码的口径）：仓库根 = 本文件的上上级的上一级
REAL_REPO = str(pathlib.Path(__file__).resolve().parents[3] / "apps" / "cairn")
REF = "ext:cairn:task:aaaabbbb-cccc-4ddd-8eee-ffff00001111"


class CollectBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-col-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)


class TestSuiteRunner(CollectBase):
    def test_unknown_suite_is_refused_by_the_whitelist(self):
        out = collector.run_suite("rm -rf /")
        self.assertFalse(out["ok"])
        self.assertIn("白名单", out["error"])

    def test_parses_real_shaped_output(self):
        def runner(spec):
            self.assertEqual(spec["argv"][0], "node")
            return {"ok": True, "suite": "cairn-portable", "label": spec["label"],
                    "passed": 131, "total": 131, "failed": 0, "exit_code": 0}
        out = collector.run_suite("cairn-portable", runner=runner)
        self.assertTrue(out["ok"])
        self.assertEqual((out["passed"], out["total"]), (131, 131))

    def test_unparseable_output_is_reported_not_invented(self):
        out = collector.run_suite("cairn-portable", runner=lambda spec: {
            "ok": False, "suite": "cairn-portable", "error": "从输出里没解析出结果（不猜）"})
        self.assertFalse(out["ok"])
        self.assertIn("不猜", out["error"])


class TestGitFacts(CollectBase):
    def test_missing_repo_is_unavailable_not_empty(self):
        out = collector.git_facts(str(pathlib.Path(tempfile.gettempdir()) / "no-such-repo"))
        self.assertFalse(out["ok"])
        self.assertIn("目录不存在", out["error"])

    def test_real_repo_reads_a_real_commit(self):
        out = collector.git_facts(REAL_REPO)
        if not out["ok"]:                       # 仓库不可用就如实跳过，不当成通过
            self.skipTest(f"Cairn 仓库读不到：{out.get('error')}")
        self.assertEqual(len(out["sha"]), 40)
        self.assertTrue(out["branch"])
        self.assertTrue(out["subject"])


class TestCollect(CollectBase):
    def test_requires_a_task(self):
        with self.assertRaises(ValueError):
            collector.collect(self.svc, "")

    def test_collects_both_and_links_to_the_task(self):
        def runner(spec):
            return {"ok": True, "suite": "cairn-portable", "label": spec["label"],
                    "passed": 131, "total": 131, "failed": 0, "exit_code": 0}
        out = collector.collect(self.svc, REF, repo=REAL_REPO, suite="cairn-portable", runner=runner)
        self.assertEqual(len(out["recorded"]), 2, out)
        for rec in out["recorded"]:
            got = self.svc.evidence.get(rec["id"])
            self.assertEqual(got["related_task"], REF, "证据必须显式挂在这个任务上")
            self.assertNotEqual(got["related_task"], "")
        events = {r["event"] for r in out["recorded"]}
        self.assertEqual(events, {"commit_created", "tests_passed"})

    def test_collected_evidence_satisfies_a_contract_end_to_end(self):
        """采到的证据 + 人写的判据 → DONE（这条把采集与判定接起来）。"""
        def runner(spec):
            return {"ok": True, "suite": "cairn-portable", "label": spec["label"],
                    "passed": 131, "total": 131, "failed": 0, "exit_code": 0}
        collector.collect(self.svc, REF, repo=REAL_REPO, suite="cairn-portable", runner=runner)
        contract = {"ref": REF, "status": "confirmed", "permitted_completion_policy": "evidence_only",
                    "definition_of_done": [{"description": "测试全绿且仓库有提交"}],
                    "required_evidence": [
                        {"kind": "tests_passed", "params": {"suite": "cairn-portable"}},
                        {"kind": "commit_exists", "params": {"repo__icontains": "cairn"}},
                    ]}
        evaluator = sup.TaskEvaluator(self.svc.evidence, getattr(self.svc, "plan", None))
        out = sup.verdict({"id": "aaaa"}, contract=contract, evidence=[],
                          evaluator=evaluator, ref=REF)
        self.assertEqual(out["verdict"], sup.COMPLETED, out["why"])
        self.assertEqual(sup.OUTWARD_STATE[out["verdict"]], "DONE")
        self.assertEqual(len(out["evidence_ids"]), 2)

    def test_nothing_requested_is_reported_as_an_error(self):
        out = collector.collect(self.svc, REF)
        self.assertFalse(out["ok"])
        self.assertTrue(out["errors"])

    def test_unavailable_source_does_not_produce_evidence(self):
        out = collector.collect(self.svc, REF, repo=r"D:\nope\nope")
        self.assertFalse(out["ok"])
        self.assertEqual(out["recorded"], [])
        self.assertIn("目录不存在", out["errors"][0])


class TestParser(CollectBase):
    """2026-10-17：直接测**生产解析函数**（以前只测注入 runner，等于没测解析）。"""

    def test_parses_real_cairn_output(self):
        out = collector.parse_suite_output(
            "cairn-portable", "平台 win32 · Node v24.20.0 · TZ UTC · 131/131 通过", exit_code=0)
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["passed"], out["total"], out["failed"]), (131, 131, 0))
        self.assertEqual(out["exit_code"], 0)

    def test_parses_real_uos_output(self):
        out = collector.parse_suite_output("uos", "共 555 项：失败 1 / 错误 0", exit_code=1)
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["passed"], out["total"], out["failed"]), (554, 555, 1))

    def test_malformed_output_is_an_error_and_has_no_numbers(self):
        out = collector.parse_suite_output("cairn-portable", "Segmentation fault (core dumped)",
                                           exit_code=139)
        self.assertFalse(out["ok"])
        self.assertIn("没解析出结果", out["error"])
        self.assertNotIn("passed", out, "解析失败时不能编出通过数")
        self.assertNotIn("total", out)
        self.assertEqual(out["exit_code"], 139)

    def test_partial_or_truncated_output_is_not_guessed(self):
        for text in ("131/", "通过 131", "131 通过", "0/0 通过"):
            out = collector.parse_suite_output("cairn-portable", text)
            if text == "0/0 通过":
                self.assertTrue(out["ok"])          # 0/0 是真实输出，照实记
                self.assertEqual(out["total"], 0)
            else:
                self.assertFalse(out["ok"], f"{text!r} 不该被当成有效结果：{out}")


class TestSubprocessIntegration(CollectBase):
    """真的起子进程（不是注入 runner）：证明 `subprocess.run` + 解析 + 来源记录这条路是通的。

    只在本测试存活期间往**内存里的** `SUITES` 加一条 fixture，退出时删掉 ——
    生产白名单没有扩大，也没有 shell / 网络。
    """

    def fixture(self, name: str, code: str) -> str:
        collector.SUITES[name] = {
            "label": f"fixture:{name}", "cwd": str(self.dir),
            # `-X utf8`：子进程的 stdout 必须是 UTF-8，生产解析器按 utf-8 解码
            # （否则 Windows 控制台代码页会把中文输出写坏 —— 这是真实踩到的）
            "argv": [sys.executable, "-X", "utf8", "-c", code],
            "pattern": r"(\d+)\s*/\s*(\d+)\s*通过",
        }
        self.addCleanup(collector.SUITES.pop, name, None)
        return name

    def test_real_subprocess_success_path(self):
        name = self.fixture("_fx_ok", "print('9/9 通过')")
        out = collector.run_suite(name)
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["passed"], out["total"]), (9, 9))
        self.assertEqual(out["exit_code"], 0)
        self.assertEqual(out["command"][0], sys.executable)
        self.assertEqual(out["cwd"], str(self.dir))

    def test_real_subprocess_garbage_output_is_an_error(self):
        name = self.fixture("_fx_bad", "print('boom: not a test result')")
        out = collector.run_suite(name)
        self.assertFalse(out["ok"])
        self.assertNotIn("passed", out, "垃圾输出不能变成通过数")
        self.assertEqual(out["exit_code"], 0)     # 退出码是真实的 0，但结果解析不出来 → 仍是错误

    def test_real_subprocess_failure_exit_is_recorded(self):
        name = self.fixture("_fx_fail", "import sys; print('3/5 通过'); sys.exit(2)")
        out = collector.run_suite(name)
        self.assertTrue(out["ok"])                # 输出可解析
        self.assertEqual((out["passed"], out["total"]), (3, 5))
        self.assertEqual(out["exit_code"], 2, "退出码必须如实记录")

    def test_provenance_records_the_real_invocation(self):
        name = self.fixture("_fx_prov", "print('9/9 通过')")
        res = collector.collect(self.svc, REF, suite=name)
        self.assertTrue(res["ok"], res)
        rec = self.svc.evidence.get(res["recorded"][0]["id"])
        prov = rec["provenance"]
        self.assertEqual(prov["adapter"], "collector:tests")
        self.assertEqual(prov["command"], [sys.executable, "-X", "utf8", "-c", "print('9/9 通过')"])
        self.assertEqual(prov["cwd"], str(self.dir))
        self.assertEqual(prov["exit_code"], 0)
        self.assertTrue(prov["observed_at"])
        self.assertNotIn("runner", prov, "真跑子进程时不该标成 injected")

    def test_git_provenance_records_command_and_exit_code(self):
        res = collector.collect(self.svc, REF, repo=REAL_REPO)
        if not res["ok"]:
            self.skipTest(f"Cairn 仓库读不到：{res['errors']}")
        rec = self.svc.evidence.get(res["recorded"][0]["id"])
        prov = rec["provenance"]
        self.assertEqual(prov["adapter"], "collector:git")
        self.assertEqual(prov["command"][:3], ["git", "-C", REAL_REPO])
        self.assertEqual(prov["cwd"], REAL_REPO)
        self.assertEqual(prov["exit_code"], 0)
        self.assertTrue(prov["observed_at"])
        self.assertIn("aux_command", prov, "分支查询也是真实执行过的一条命令")


if __name__ == "__main__":
    unittest.main(verbosity=2)
