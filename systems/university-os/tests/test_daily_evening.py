"""2.3 晨报（昨日实际 vs 今日调整）+ 2.4 晚报（通知 / 机会 / 回复草稿）。

盯的是这几条（都是蓝图里点出来的缺口）：
  * 跨日对比**算得出就算**，算不出（没快照）就写 UNKNOWN，不许编；
  * 调整建议**每条带理由**，而且从不当成"已经改了"（全是 yellow、executed=false）；
  * 机会分数是**规则**算的，放弃掉的机会不进晚报；
  * 草稿**没有「已发送」这个状态**，状态只有人能推。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, daily_review, drafts, evening, workflow_runner  # noqa: E402
from university_os.opportunities import OpportunityEngine                       # noqa: E402
from university_os.orchestrator import build_services                           # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 10, 13, 8, 0, tzinfo=TZ)


class FakeCairn:
    """只提供这两件事：任务列表与专注记录（其余一律不碰）。"""

    def __init__(self, tasks=None, focus=None):
        self._tasks = tasks or []
        self._focus = focus or []

    def _payload(self):
        # 形状要和真适配器一致：`{"ok": True, "data": {"tasks": [...]}}`
        return {"ok": True, "data": {"tasks": self._tasks, "count": len(self._tasks)}}

    def tasks_full(self, limit=300):
        return self._payload()

    def tasks(self, status="open", q="", limit=30):
        return self._payload()

    def focus_sessions(self, limit=100):
        return {"ok": True, "data": {"sessions": self._focus, "count": len(self._focus)}}

    def health(self):
        return {"ok": True}

    def today(self):
        return {"ok": True, "date": "2026-10-13", "events": [], "due_today": []}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-daily-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.svc.cairn = FakeCairn()

    def tasks(self, rows):
        self.svc.cairn = FakeCairn(tasks=rows)


class TestYesterday(Base):
    def test_splits_completed_and_missed(self):
        self.tasks([
            {"title": "做完了的", "status": "done", "due_at": "2026-10-12", "id": "a"},
            {"title": "没做的", "status": "todo", "due_at": "2026-10-12", "id": "b"},
            {"title": "明天的", "status": "todo", "due_at": "2026-10-14", "id": "c"},
        ])
        res = daily_review.yesterday(self.svc, now=NOW)
        self.assertEqual([r["title"] for r in res["completed"]], ["做完了的"])
        self.assertEqual([r["title"] for r in res["missed"]], ["没做的"])
        self.assertEqual(res["numbers"]["计划"], 2, "只算昨天到期的")

    def test_postponements_come_from_snapshots(self):
        """真·顺延次数只能从快照算 —— 没有快照就必须说不知道。"""
        path = self.dir / "store" / "task_snapshots.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"day": d, "key": "cairn:x", "title": "一拖再拖", "due_at": due}
                for d, due in (("2026-10-01", "2026-10-01"),
                               ("2026-10-05", "2026-10-07"),
                               ("2026-10-10", "2026-10-12"))]
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                        encoding="utf-8")
        res = daily_review.yesterday(self.svc, now=NOW)
        self.assertEqual(res["postponed"][0]["title"], "一拖再拖")
        self.assertEqual(res["postponed"][0]["times"], 2, "3 个不同 due = 顺延 2 次")

    def test_no_snapshot_says_unknown_instead_of_guessing(self):
        res = daily_review.yesterday(self.svc, now=NOW)
        self.assertEqual(res["postponed"], [])
        self.assertTrue(any("顺延次数算不出来" in u for u in res["unknowns"]))

    def test_missing_cairn_is_reported(self):
        class Broken:
            def tasks_full(self, limit=300):
                raise RuntimeError("Cairn 挂了")

            def tasks(self, *a, **kw):
                raise RuntimeError("Cairn 挂了")

            def focus_sessions(self, limit=100):
                raise RuntimeError("Cairn 挂了")

            def health(self):
                raise RuntimeError("Cairn 挂了")

        self.svc.cairn = Broken()
        res = daily_review.yesterday(self.svc, now=NOW)
        self.assertFalse(res["ok"])
        self.assertTrue(any("读不到" in u for u in res["unknowns"]))

    def test_tasks_without_due_are_not_counted_into_a_day(self):
        self.tasks([{"title": "无日期", "status": "todo", "due_at": "", "id": "z"}])
        res = daily_review.yesterday(self.svc, now=NOW)
        self.assertEqual(res["numbers"]["计划"], 0)
        self.assertTrue(any("没有截止日期" in u for u in res["unknowns"]))


class TestToday(Base):
    def test_overdue_and_due_today_are_separated(self):
        self.tasks([
            {"title": "逾期了", "status": "todo", "due_at": "2026-10-01", "id": "a"},
            {"title": "今天", "status": "todo", "due_at": "2026-10-13", "id": "b"},
            {"title": "已完成的不算", "status": "done", "due_at": "2026-10-01", "id": "c"},
        ])
        res = daily_review.today(self.svc, now=NOW)
        self.assertEqual([r["title"] for r in res["overdue"]], ["逾期了"])
        self.assertEqual([r["title"] for r in res["due_today"]], ["今天"])

    def test_suggestions_carry_reasons_and_never_claim_execution(self):
        self.tasks([{"title": "逾期了", "status": "todo", "due_at": "2026-09-26", "id": "a"}])
        res = daily_review.today(self.svc, now=NOW)
        kinds = {s["kind"]: s for s in res["suggestions"]}
        self.assertIn("处理逾期", kinds)
        self.assertTrue(kinds["处理逾期"]["why"], "每条建议都要有理由")
        self.assertEqual(kinds["处理逾期"]["approval"], "yellow")
        brief = daily_review.brief(self.svc, now=NOW)
        self.assertTrue(all(a["executed"] is False for a in brief["actions_proposed"]),
                        "建议永远是「没执行」")


class TestDrafts(Base):
    def test_create_edit_and_history(self):
        store = drafts.DraftStore(self.dir)
        rec = store.create(subject="标题", body="正文", by="agent")
        store.edit(rec["id"], append="再一句", by="user")
        row = store.get(rec["id"])
        self.assertIn("再一句", row["body"])
        self.assertEqual([h["by"] for h in row["history"]], ["agent", "user"])

    def test_empty_body_is_refused(self):
        with self.assertRaises(ValueError):
            drafts.DraftStore(self.dir).create(body="   ")

    def test_only_a_human_can_move_status_and_no_sent_state(self):
        store = drafts.DraftStore(self.dir)
        rec = store.create(body="正文")
        with self.assertRaises(PermissionError):
            store.set_status(rec["id"], "待确认", by="agent")
        with self.assertRaises(ValueError):
            store.set_status(rec["id"], "已发送", by="user")     # 这个状态**不存在**
        store.set_status(rec["id"], "已复制", by="user", note="手动发出")
        self.assertEqual(store.get(rec["id"])["status"], "已复制")

    def test_markdown_export_says_it_will_not_send(self):
        store = drafts.DraftStore(self.dir)
        rec = store.create(subject="问一下", body="老师您好", to="redacted-1@example.invalid")
        text = store.to_markdown(rec["id"])
        self.assertIn("系统不会替你发", text)
        self.assertIn("redacted-1@example.invalid", text)

    def test_template_fills_fields_and_marks_the_missing_ones(self):
        rec = drafts.draft_for_opportunity(self.svc, {"id": "opp_1", "title": "某计划"})
        self.assertIn("某计划", rec["body"])
        self.assertIn("【待补：截止日期】", rec["body"], "缺的字段要写【待补】，不许编")
        self.assertEqual(rec["status"], "草稿")


class TestEvening(Base):
    def _opp(self, title, *, deadline="", status="new", score=3):
        return OpportunityEngine(self.dir).add(title, deadline=deadline, status=status,
                                               relevance=score, expected_value=score,
                                               fit=score, effort=score, risk=score)

    def test_dropped_opportunities_stay_out(self):
        self._opp("放弃掉的", status="dropped")
        self._opp("还在考虑", deadline="2026-10-20")
        res = evening.brief(self.svc, now=NOW)
        titles = [r["title"] for r in res["data"]["opportunities"]["items"]]
        self.assertNotIn("放弃掉的", titles)

    def test_fresh_opportunity_produces_a_draft(self):
        self._opp("很近的机会", deadline="2026-10-15")
        res = evening.brief(self.svc, now=NOW)
        self.assertTrue(res["data"]["new_drafts"], "临近机会要起草")
        self.assertTrue(all(a["never_auto_sends"] for a in res["actions_proposed"]
                            if a["kind"] == "draft_ready"))

    def test_no_deadline_falls_back_to_one_draft_and_says_so(self):
        self._opp("没写截止的机会", score=5)
        res = evening.brief(self.svc, now=NOW)
        self.assertEqual(len(res["data"]["new_drafts"]), 1)
        self.assertIn("没写截止日期", res["markdown"])

    def test_report_never_claims_delivery(self):
        res = evening.brief(self.svc, now=NOW)
        self.assertIn("我不会替你发", res["markdown"])
        self.assertIn("通知通道没接", res["markdown"])

    def test_outbox_payload_is_never_delivered(self):
        out = evening.outbox_payload("morning", "标题", ["一行"])
        self.assertFalse(out["delivered"])
        payload = json.loads(pathlib.Path(out["path"]).read_text(encoding="utf-8"))
        self.assertFalse(payload["delivered"])
        self.assertEqual(payload["schema"], "uos.notification.v1")


class TestWorkflows(Base):
    def test_evening_opportunity_review_is_now_implemented(self):
        info = workflow_runner.list_workflows()
        self.assertIn("evening_opportunity_review", info["implemented"])
        self.assertEqual(info["not_yet"], {}, "七个契约都落地了")

    def test_morning_and_evening_runs_carry_the_new_sections(self):
        self.tasks([{"title": "今天", "status": "todo", "due_at": "2026-10-13", "id": "a"}])
        morning = workflow_runner.run(self.svc, "morning_review",
                                      scheduled_at="2026-10-13T07:00:00+08:00")
        self.assertEqual(morning["status"], "done")
        text = pathlib.Path(morning["report_path"]).read_text(encoding="utf-8")
        self.assertIn("昨日（", text, "晨报要含跨日对比")
        self.assertIn("调整建议", text)
        evening_run = workflow_runner.run(self.svc, "evening_review",
                                         scheduled_at="2026-10-13T21:00:00+08:00")
        self.assertEqual(evening_run["status"], "done")
        text2 = pathlib.Path(evening_run["report_path"]).read_text(encoding="utf-8")
        self.assertIn("可编辑回复草稿", text2)
        self.assertIn("科研机会", text2)


if __name__ == "__main__":
    unittest.main()
