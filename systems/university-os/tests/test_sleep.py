"""睡眠第一版（参考文档 Prompt 1）的测试。

覆盖它点名的那几类：数据不足 / 缺记录 / 异常值 / 时区 / 跨午夜 / 上课日与周末 / 用户不改日历。
另加两条纪律测试：**推断值不参与基线**、**建议永远不改日历**。
"""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, sleep as sleep_mod, workflow_runner      # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 10, 12, 22, 0, tzinfo=TZ)      # 周一晚上


class SleepBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-sleep-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.store = sleep_mod.SleepStore(self.dir)

    def add(self, start, wake, **kw):
        return self.store.add(sleep_start=start, wake_time=wake, **kw)

    def week(self, *, hours=7.5, wake="07:10"):
        """填最近 7 天（周一 10-12 往前），时长统一。"""
        for i in range(7):
            day = (NOW.date() - dt.timedelta(days=i + 1)).isoformat()
            h, m = (int(wake[:2]), int(wake[3:]))
            wake_dt = dt.datetime.fromisoformat(f"{day}T{wake}:00").replace(tzinfo=TZ)
            self.add((wake_dt - dt.timedelta(hours=hours)).isoformat(), wake_dt.isoformat())


# ============================================================ 记录与解析
class TestRecording(SleepBase):
    def test_cross_midnight_is_computed_correctly(self):
        rec = self.add("2026-10-11 23:40", "2026-10-12 07:10")
        self.assertAlmostEqual(rec["duration_hours"], 7.5, places=2)
        self.assertEqual(rec["wake_date"], "2026-10-12")

    def test_bad_time_is_rejected(self):
        with self.assertRaises(ValueError):
            self.add("昨天", "2026-10-12 07:10")
        with self.assertRaises(ValueError):
            self.add("2026-10-11 23:00", "2026-10-09 07:00")     # 逆序且超过 24h

    def test_timezone_input_lands_on_the_right_local_day(self):
        # UTC 22:30 = 北京时间次日 06:30
        rec = self.add("2026-10-11T15:00:00+00:00", "2026-10-11T22:30:00+00:00")
        self.assertEqual(rec["wake_date"], "2026-10-12")
        self.assertAlmostEqual(rec["duration_hours"], 7.5, places=2)

    def test_import_json_and_csv_report_bad_rows(self):
        (self.dir / "s.json").write_text(
            '{"observations": [{"sleep_start": "2026-10-10 23:30", "wake_time": "2026-10-11 07:00"},'
            ' {"sleep_start": "坏", "wake_time": "2026-10-11 07:00"}]}', encoding="utf-8")
        res = self.store.import_file(str(self.dir / "s.json"))
        self.assertEqual(res["imported"], 1)
        self.assertEqual(len(res["skipped"]), 1)
        self.assertIn("解析不了", res["skipped"][0]["why"])
        (self.dir / "s2.csv").write_text(
            "sleep_start,wake_time\n2026-10-11 23:50,2026-10-12 07:20\n", encoding="utf-8")
        res2 = self.store.import_file(str(self.dir / "s2.csv"))
        self.assertEqual(res2["imported"], 1)
        self.assertTrue(any(r["source"] == "file:csv" for r in self.store.all()),
                        "CSV 导入的记录要标来源 file:csv")


# ============================================================ 数据不足 / 异常值 / 推断
class TestBaseline(SleepBase):
    def test_not_enough_data_means_no_adjustment(self):
        self.add("2026-10-11 23:30", "2026-10-12 07:00")
        base = sleep_mod.baseline(self.store, now=NOW)
        self.assertFalse(base["enough_data"])
        plan = sleep_mod.plan_adjustment(self.store, now=NOW)
        self.assertEqual(plan["confidence"], "LOW")
        self.assertFalse(plan["changes_calendar"])
        self.assertTrue(plan["unknowns"], "数据不足时必须明说不知道")
        self.assertIn("不建议", " ".join(plan["suggestions"]))

    def test_median_resists_a_single_outlier(self):
        self.week(hours=7.5)                                   # 7 天 7.5h
        self.add("2026-10-12 03:00", "2026-10-12 06:00")        # 一条 3h 的异常
        base = sleep_mod.baseline(self.store, now=NOW)
        self.assertTrue(base["enough_data"])
        self.assertAlmostEqual(base["duration_median"], 7.5, places=1,
                               msg="中位数不该被单条异常带走")
        self.assertAlmostEqual(base["duration_min"], 3.0, places=1)

    def test_estimated_rows_are_excluded_from_baseline(self):
        self.week(hours=7.5)
        self.add("2026-10-12 04:00", "2026-10-12 05:00", is_estimated=True,
                 confidence="LOW", note="电脑闲置推断，不是事实")
        base = sleep_mod.baseline(self.store, now=NOW)
        self.assertEqual(base["samples"], 7, "推断值不能进基线")
        self.assertEqual(base["estimated_rows_ignored"], 1)
        self.assertIn("推断", base["note"])

    def test_school_day_and_weekend_are_split(self):
        # 周一至周五睡 6.8h、周末睡 9h（用真实日历：10-05..10-11）
        for day, hours in (("2026-10-05", 6.8), ("2026-10-06", 6.8), ("2026-10-07", 6.9),
                           ("2026-10-08", 6.7), ("2026-10-09", 6.8),
                           ("2026-10-10", 9.0), ("2026-10-11", 9.0)):
            wake = dt.datetime.fromisoformat(f"{day}T07:00:00").replace(tzinfo=TZ)
            self.add((wake - dt.timedelta(hours=hours)).isoformat(), wake.isoformat())
        base = sleep_mod.baseline(self.store, now=NOW)
        self.assertEqual(base["school_days"]["samples"], 5)
        self.assertEqual(base["off_days"]["samples"], 2)
        self.assertLess(base["school_days"]["duration_median"], base["off_days"]["duration_median"])

    def test_low_night_triggers_a_gentle_suggestion(self):
        self.week(hours=7.5)
        self.add("2026-10-11 23:30", "2026-10-12 05:30")         # 昨晚 6h，低于 7h 底线
        plan = sleep_mod.plan_adjustment(self.store, now=NOW)
        self.assertIn(6.0, [plan["last_night"]["hours"]])
        joined = " ".join(plan["suggestions"])
        self.assertIn("非紧急", joined)
        self.assertFalse(plan["changes_calendar"], "第一版绝不改日历")
        self.assertIn("单日", " ".join(plan["reasons"]), "要说清这是单日信号")

    def test_wide_wake_spread_is_called_out(self):
        for i, wake in enumerate(("06:00", "07:30", "09:00", "06:40", "10:30", "07:10", "08:20")):
            day = (NOW.date() - dt.timedelta(days=i + 1)).isoformat()
            wake_dt = dt.datetime.fromisoformat(f"{day}T{wake}:00").replace(tzinfo=TZ)
            self.add((wake_dt - dt.timedelta(hours=7.5)).isoformat(), wake_dt.isoformat())
        plan = sleep_mod.plan_adjustment(self.store, now=NOW)
        self.assertTrue(any("起床时间" in s for s in plan["suggestions"]),
                        "离散度大时应该指出作息在漂")


# ============================================================ 与 Runner 集成
class TestSleepWorkflow(SleepBase):
    def test_workflow_runs_and_never_writes_a_calendar(self):
        self.week(hours=7.5)
        svc = build_services(self.dir, with_adapters=False)
        rec = workflow_runner.run(svc, "sleep_adaptive_planning",
                                  scheduled_at="2026-10-12T06:45:00+08:00")
        self.assertEqual(rec["status"], "done")
        self.assertTrue(rec["report_path"])
        self.assertTrue(rec["actions_proposed"], "该把'本来会改什么'登记出来")
        for act in rec["actions_proposed"]:
            self.assertEqual(act["approval"], "yellow")
            self.assertFalse(act["executed"], "第一版不执行任何日历改动")
        plan = rec["job_id"] and rec  # 记录里有；细节看报告
        text = pathlib.Path(rec["report_path"]).read_text(encoding="utf-8")
        self.assertIn("睡眠基线", text)
        self.assertIn("改动日历：**否**", text)

    def test_workflow_says_unknown_when_no_records(self):
        svc = build_services(self.dir, with_adapters=False)
        rec = workflow_runner.run(svc, "sleep_adaptive_planning",
                                  scheduled_at="2026-10-12T06:45:00+08:00")
        text = pathlib.Path(rec["report_path"]).read_text(encoding="utf-8")
        self.assertIn("数据不足", text)
        self.assertEqual(rec["actions_proposed"], [], "没有数据就不要提任何改动")


if __name__ == "__main__":
    unittest.main(verbosity=2)
