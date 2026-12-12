"""插件 attachment-router 的测试：附件按名称自动归位。

全部在临时目录里跑，不碰真实课程资料；用的是**真实的 Pigeon 落盘格式**
（`inbox_files/<YYYYMMDD>/<uid>_<原名>`），因为那正是它要处理的东西。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                       # noqa: E402
from university_os.orchestrator import build_services                  # noqa: E402
from university_os.plugins import attachment_router as ar              # noqa: E402


class AttachBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-att-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.inbox = self.root / "inbox_files"
        self.dest = self.root / "FA26课程资料"
        self.router = ar.AttachmentRouter(self.root / "data")
        self.router.save_rules({
            "semester_tag": "FA26",
            "semester_start": "2026-09-14",
            "filename_template": "{semester}_{course}_Week{week}_{stem}{ext}",
            "sources": [{"path": str(self.inbox)}],
            "allowed_roots": [str(self.dest)],
            "rules": [{"id": "fa26-course", "enabled": True, "priority": 50,
                       "pattern": ar.COURSE_CODE_PATTERN,
                       "target": str(self.dest / "{course}"), "subdir_by_keyword": True}],
        })

    # ---- 造一个"Pigeon 收到附件"的场景 ----
    def drop(self, name: str, *, day: str = "20261008", uid: str = "1789374110",
             content: bytes = b"%PDF-1.4 fake", folder: str = "") -> pathlib.Path:
        base = self.inbox / day / folder if folder else self.inbox / day
        base.mkdir(parents=True, exist_ok=True)
        path = base / f"{uid}_{name}"
        path.write_bytes(content)
        return path

    def run_router(self, **kw):
        return self.router.run(**kw)


class TestNameParsing(AttachBase):
    def test_original_name_strips_pigeon_uid_prefix(self):
        self.assertEqual(ar.original_name("1789374110_quiz1第一题内容(1).pdf"),
                         "quiz1第一题内容(1).pdf")
        self.assertEqual(ar.original_name("MATH1860J_lec1.pdf"), "MATH1860J_lec1.pdf")

    def test_course_code_detection(self):
        for text, want in [("Math 1860J. Assignment 2..pdf", "MATH1860J"),
                           ("ENGR1010J PracticeProblems.pdf", "ENGR1010J"),
                           ("Syllabus_26FA_STAT1000J.pdf", "STAT1000J"),
                           ("cs101 hw1.pdf", "CS101"),
                           ("随便一个文件.pdf", "")]:
            with self.subTest(text=text):
                self.assertEqual(ar.course_code(text), want)

    def test_semester_week_from_pigeon_date_folder(self):
        start = dt.date(2026, 9, 14)
        self.assertEqual(ar.semester_week(dt.date(2026, 9, 14), start=start), 1)
        self.assertEqual(ar.semester_week(dt.date(2026, 9, 20), start=start), 1)
        self.assertEqual(ar.semester_week(dt.date(2026, 9, 21), start=start), 2)
        self.assertEqual(ar.semester_week(dt.date(2026, 10, 8), start=start), 4)

    def test_renaming_is_idempotent(self):
        """已经改过名的文件再来一次，不能滚成 FA26_MATH1860J_Week4_FA26_MATH1860J_Week4_…"""
        once = ar.clean_stem("FA26_MATH1860J_Week4_MATH1860J Assignment 2", "MATH1860J")
        twice = ar.clean_stem(once, "MATH1860J")
        self.assertEqual(once, twice)

    def test_build_filename_sanitises_illegal_chars(self):
        name = ar.build_filename("", semester="FA26", code="CS101", week=2,
                                 stem='a<b>c:d"e', ext=".pdf")
        self.assertNotIn("<", name)
        self.assertTrue(name.endswith(".pdf"))


class TestRouting(AttachBase):
    def test_plan_does_not_touch_disk(self):
        self.drop("MATH1860J Assignment 2.pdf")
        res = self.run_router(apply=False)
        self.assertFalse(res["applied"])
        self.assertEqual(res["totals"]["filed"], 0)
        self.assertFalse((self.dest).exists(), "预演不该创建任何目录")

    def test_apply_files_into_course_folder(self):
        src = self.drop("MATH1860J Assignment 2.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 1)
        dest = pathlib.Path(res["filed"][0]["dest"])
        self.assertTrue(dest.exists())
        self.assertEqual(dest.parent.name, "作业")            # 关键词子目录
        self.assertEqual(dest.parent.parent.name, "MATH1860J")  # 课程目录
        self.assertEqual(dest.name, "FA26_MATH1860J_Week4_Assignment 2.pdf")
        self.assertTrue(src.exists(), "默认是复制，原件要留着")

    def test_pigeon_layout_end_to_end(self):
        """用真实的 Pigeon 目录结构和真实文件名跑一遍。"""
        self.drop("quiz1第一题内容(1).pdf", day="20261008", uid="1789374110")
        self.drop("Syllabus_26FA_STAT1000J.pdf", day="20261008", uid="1789374111")
        res = self.run_router(apply=True)
        names = sorted(pathlib.Path(f["dest"]).name for f in res["filed"])
        # 带课程代码的那份归位；没有课程代码的那份**不动**、进待确认（不猜）
        self.assertEqual(len(names), 1, res)
        self.assertEqual(names[0], "FA26_STAT1000J_Week4_Syllabus.pdf")
        self.assertIn("大纲", str(pathlib.Path(res["filed"][0]["dest"]).parent))
        self.assertEqual(res["totals"]["pending"], 1)
        self.assertEqual(res["pending"][0]["source_name"], "quiz1第一题内容(1).pdf")

    def test_subdir_by_keyword(self):
        cases = {"MATH1860J Assignment 3.pdf": "作业",
                 "MATH1860J lec_5.pdf": "讲义",
                 "MATH1860J midterm.pdf": "考试"}
        for name, want in cases.items():
            with self.subTest(name=name):
                path = self.drop(name, uid=str(abs(hash(name)) % 10 ** 9 + 10 ** 9))
                decision = self.router.decide(path)
                self.assertEqual(decision["subdir"], want)
                path.unlink()

    def test_unmatched_is_not_moved(self):
        src = self.drop("随便一个文件.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 0)
        self.assertEqual(res["totals"]["pending"], 1)
        self.assertTrue(src.exists())
        self.assertIn("没有规则匹配", res["pending"][0]["reason"])

    def test_rule_match_without_course_code_is_pending(self):
        # 规则本身命中（按关键词），但文件名里没有课程代码 → 不能猜，进待确认
        self.router.save_rules({**self.router.load_rules(),
                                "rules": [{"id": "kw", "pattern": r"(?i)assignment",
                                           "target": str(self.dest / "{course}")}]})
        path = self.drop("assignment 2.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 0)
        self.assertEqual(res["totals"]["pending"], 1)
        self.assertTrue(path.exists())

    def test_target_outside_allowed_roots_is_refused(self):
        self.router.save_rules({**self.router.load_rules(),
                                "rules": [{"id": "bad", "pattern": r"(?i)MATH",
                                           "target": str(self.root / "别的地方" / "{course}")}]})
        src = self.drop("MATH1860J Assignment.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["refused"], 1)
        self.assertEqual(res["totals"]["filed"], 0)
        self.assertFalse((self.root / "别的地方").exists())
        self.assertTrue(src.exists())

    def test_extension_filter(self):
        self.router.save_rules({**self.router.load_rules(),
                                "rules": [{"id": "pdf-only", "pattern": r"(?i)MATH",
                                           "extensions": [".pdf"],
                                           "target": str(self.dest / "{course}")}]})
        self.drop("MATH1860J notes.txt")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["pending"], 1)
        self.assertEqual(res["totals"]["filed"], 0)


class TestSafety(AttachBase):
    def test_rerun_is_idempotent_same_content(self):
        self.drop("MATH1860J Assignment 2.pdf", content=b"same bytes")
        first = self.run_router(apply=True)
        self.assertEqual(first["totals"]["filed"], 1)
        second = self.run_router(apply=True)
        self.assertEqual(second["totals"]["filed"], 0)
        self.assertEqual(second["totals"]["duplicate"], 1)
        files = list(self.dest.rglob("*.pdf"))
        self.assertEqual(len(files), 1, "同样内容不该产生第二份")

    def test_same_name_different_content_gets_suffix(self):
        self.drop("MATH1860J Assignment 2.pdf", content=b"version one", uid="1000000001")
        self.drop("MATH1860J Assignment 2.pdf", content=b"version two", uid="1000000002")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 2)
        names = sorted(pathlib.Path(f["dest"]).name for f in res["filed"])
        self.assertEqual(names, ["FA26_MATH1860J_Week4_Assignment 2 (2).pdf",
                                 "FA26_MATH1860J_Week4_Assignment 2.pdf"])
        for f in res["filed"]:
            self.assertGreater(pathlib.Path(f["dest"]).stat().st_size, 0)

    def test_move_mode_removes_source(self):
        self.router.save_rules({**self.router.load_rules(),
                                "rules": [{"id": "m", "pattern": r"(?i)MATH", "mode": "move",
                                           "target": str(self.dest / "{course}")}]})
        src = self.drop("MATH1860J Homework 1.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 1)
        self.assertFalse(src.exists(), "move 模式下原件应被移走")
        self.assertTrue(pathlib.Path(res["filed"][0]["dest"]).exists())

    def test_ledger_records_every_decision(self):
        self.drop("MATH1860J Assignment 2.pdf")
        self.drop("没有课程号的文件.pdf", uid="1000000009")
        self.run_router(apply=True)
        tail = self.router.ledger_tail(10)
        self.assertTrue(any(r["action"] == "filed" for r in tail))
        self.assertTrue(self.router.pending(), "没匹配上的要能查出来")

    def test_resolve_files_by_hand(self):
        src = self.drop("没有课程号的文件.pdf")
        self.run_router(apply=True)
        pend = self.router.pending()[0]
        out = self.router.resolve(pend["id"], target_dir=str(self.dest / "其他"),
                                  name="手工放的.pdf")
        self.assertTrue(out["ok"])
        self.assertTrue(pathlib.Path(out["dest"]).exists())
        self.assertEqual(pathlib.Path(out["dest"]).name, "手工放的.pdf")
        self.assertTrue(src.exists(), "手工解决也是复制，不删原件")

    def test_resolve_refuses_target_outside_allowed(self):
        self.drop("没有课程号的文件.pdf")
        self.run_router(apply=True)
        pend = self.router.pending()[0]
        out = self.router.resolve(pend["id"], target_dir=str(self.root / "外面"))
        self.assertFalse(out["ok"])
        self.assertIn("允许的根", out["error"])

    def test_empty_allowed_roots_refuses_everything(self):
        self.router.save_rules({**self.router.load_rules(), "allowed_roots": []})
        self.drop("MATH1860J Assignment.pdf")
        res = self.run_router(apply=True)
        self.assertEqual(res["totals"]["filed"], 0)
        self.assertEqual(res["totals"]["refused"], 1)


class TestIntegration(AttachBase):
    def test_audit_and_evidence_are_written(self):
        svc = build_services(self.root / "uos", with_adapters=False)
        task = svc.plan.add_task("交 MATH1860J 作业 2")["id"]
        router = ar.AttachmentRouter(self.root / "uos", audit=svc.audit, evidence=svc.evidence)
        router.save_rules({
            "semester_tag": "FA26", "semester_start": "2026-09-14",
            "sources": [{"path": str(self.inbox)}], "allowed_roots": [str(self.dest)],
            "rules": [{"id": "fa26", "pattern": r"(?i)\b[A-Z]{2,5}[\s_-]?\d{3,4}[\s_-]?[A-Z]?\b",
                       "target": str(self.dest / "{course}")}],
        })
        self.drop("MATH1860J Assignment 2.pdf")
        res = router.run(apply=True, emit_evidence=True)
        self.assertEqual(res["totals"]["filed"], 1)
        audit = svc.audit.tail(5)
        self.assertTrue(any(r["agent"] == "plugin:attachment-router" and r["decision"] == "filed"
                            for r in audit))
        ev = svc.evidence.all()
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["event"], "file_exists")
        self.assertEqual(ev[0]["confidence"], "MEDIUM")
        self.assertEqual(ev[0]["source"], "attachment-router")
        # 现在这条证据可以被完成判据用上
        svc.criteria.set(task, [{"kind": "file_exists", "params": {"path__endswith": "Assignment 2.pdf"}}])
        self.assertIsNotNone(svc.state.get())

    def test_state_and_sync_still_fine(self):
        """插件不该影响主系统：原有的来源体检、状态自检都还能跑。"""
        svc = build_services(self.root / "uos2", with_adapters=False)
        self.assertTrue(svc.sync.status())
        self.assertTrue(svc.state.verify())


if __name__ == "__main__":
    unittest.main(verbosity=2)

