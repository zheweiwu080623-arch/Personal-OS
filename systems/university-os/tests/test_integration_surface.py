"""Phase 10A —— 显示层只读面（`run.py integration`）的测试。

这一层是给 Cairn 这类界面用的，所以这里盯的是**显示层的三条底线**：

1. **只读**：七个视图没有一个会写数据（跑一轮前后对比个人数据目录的文件大小/条数）；
2. **有上限**：每个视图都截断（摘要最多 3 条建议、证据最多 50 条…），不做"整库倾倒"；
3. **来源可见 + 不知道就说不知道**：每条都带 `source`；查不到的东西进 `unknowns`，
   且**不把"查不到"写成"没有"**。

全部离线：临时数据目录 + synthetic fixture；唯一会碰网络的是"外部任务"那一支，
这里用假 Cairn 顶掉。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes                                                  # noqa: E402
from tests.test_phase9_reliability import FakeCairn                      # noqa: E402
from university_os import config, integration, integration_snapshot      # noqa: E402
from university_os.context import ContextItem                            # noqa: E402
from university_os.evidence.model import Evidence                        # noqa: E402
from university_os.orchestrator import build_services                    # noqa: E402


def git_evidence(sha: str, subject: str = "docs: 改 README") -> Evidence:
    return Evidence(source="git:test", source_type="GIT", subject=subject,
                    event="commit_created", data={"sha": sha, "subject": subject},
                    timestamp="2026-10-12T02:00:00+00:00", confidence="HIGH",
                    provenance={"token": sha})


def email_evidence(message_id: str, subject: str) -> Evidence:
    return Evidence(source="email:test", source_type="EMAIL", subject=subject,
                    event="email_received", data={"message_id": message_id, "subject": subject},
                    timestamp="2026-10-12T02:00:00+00:00", confidence="MEDIUM",
                    provenance={"token": message_id})


class IntegrationBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-int-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.svc.ctx.add(ContextItem(type="GOAL", domain="research", key="int.goal",
                                     content="把研究线的第一个实验做出来"))
        self.svc.ctx.add(ContextItem(type="CONSTRAINT", domain="life", key="int.sleep",
                                     content="每天睡够 7 小时"))

    def fingerprint(self) -> dict:
        """个人数据目录的"指纹"：文件数 + 内容哈希（用来证明只读）。"""
        import hashlib
        out = {}
        for p in sorted(self.dir.rglob("*")):
            if p.is_file():
                out[str(p.relative_to(self.dir))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out


# ============================================================ ① 白名单与形状
class TestSurfaceBasics(IntegrationBase):
    def test_views_are_a_closed_whitelist(self):
        self.assertEqual(set(integration.VIEWS), {
            "today_summary", "status_snapshot", "projects_overview",
            "evidence_list", "evidence_detail", "sessions_summary",
            "health_snapshot", "attention_inputs", "schedule_loop",
        })
        with self.assertRaises(ValueError):
            integration.build(self.svc, "drop_everything")
        with self.assertRaises(ValueError):
            integration.build(self.svc, "")

    def test_every_view_returns_versioned_payload(self):
        for view in integration.VIEWS:
            if view == "evidence_detail":
                continue                      # 需要 id，单独测
            with self.subTest(view=view):
                payload = integration.build(self.svc, view)
                self.assertEqual(payload["schema"], f"uos.integration.{view}.v1")
                self.assertEqual(payload["source"], "University OS")
                self.assertTrue(payload["generated_at"])
                self.assertIsInstance(payload["data"], dict)
                self.assertIsInstance(payload["unknowns"], list)

    def test_view_names_match_handlers(self):
        self.assertEqual(set(integration.VIEWS), set(integration.HANDLERS))


# ============================================================ ② 只读 + 有上限
class TestReadOnlyAndBounded(IntegrationBase):
    def test_no_view_writes_anything(self):
        # 先热一次：`state.get()` 会在派生缓存缺失时重建它（store/current_state.json，
        # 是"状态视图"的缓存，不是用户的真相来源）。热过之后再跑，就应当**一个字节都不变**。
        self.svc.state.get()
        before = self.fingerprint()
        for view in integration.VIEWS:
            if view == "evidence_detail":
                continue
            integration.build(self.svc, view)
        self.assertEqual(before, self.fingerprint(), "只读面不能改动个人数据目录里的任何文件")

    def test_read_surface_only_may_create_the_derived_state_cache(self):
        """从零开始跑一遍：唯一允许新增的是**派生缓存** current_state.json。"""
        before = set(self.fingerprint())
        for view in integration.VIEWS:
            if view == "evidence_detail":
                continue
            integration.build(self.svc, view)
        added = set(self.fingerprint()) - before
        self.assertTrue(added <= {"store/current_state.json", "store\\current_state.json"},
                        f"只读面不该新建别的文件：{sorted(added)}")

    def test_focus_is_capped_at_three(self):
        self.svc.cairn = FakeCairn([{"title": f"任务 {i}", "status": "todo", "priority": 2,
                                     "due_at": f"2026-10-{10 + i:02d}", "countdown": "", "level": "soon",
                                     "note": None} for i in range(1, 8)])
        payload = integration.build(self.svc, "today_summary")
        self.assertLessEqual(len(payload["data"]["focus"]), 3)
        # 摘要不是待办清单：截止可以多列，但"最值得关注"就三条
        self.assertLessEqual(len(payload["data"]["deadlines"]), integration.DEADLINE_LIMIT)

    def test_evidence_list_is_capped(self):
        for i in range(60):
            self.svc.evidence.add(git_evidence(f"sha{i:04d}", f"commit {i}"))
        payload = integration.build(self.svc, "evidence_list", limit=200)
        self.assertLessEqual(payload["data"]["shown"], integration.EVIDENCE_LIMIT)
        self.assertEqual(payload["data"]["count"], 60)

    def test_evidence_detail_requires_a_valid_id(self):
        with self.assertRaises(ValueError):
            integration.build(self.svc, "evidence_detail", evidence_id="../../etc/passwd")
        with self.assertRaises(ValueError):
            integration.build(self.svc, "evidence_detail", evidence_id="")
        with self.assertRaises(KeyError):
            integration.build(self.svc, "evidence_detail", evidence_id="ev_ffffffffff")

    def test_evidence_detail_returns_trace(self):
        rec = self.svc.evidence.add(git_evidence("abc123"))
        payload = integration.build(self.svc, "evidence_detail", evidence_id=rec["id"])
        self.assertEqual(payload["data"]["evidence"]["id"], rec["id"])
        self.assertEqual(payload["data"]["evidence"]["source_type"], "GIT")
        self.assertIn("tool", payload["data"]["trace"])


# ============================================================ ③ 来源与"不知道"
class TestProvenanceAndHonesty(IntegrationBase):
    def test_external_tasks_keep_their_source(self):
        self.svc.cairn = FakeCairn()
        payload = integration.build(self.svc, "today_summary")
        focus = payload["data"]["focus"]
        self.assertTrue(focus, "假 Cairn 里有到期任务，应该出现在 focus 里")
        self.assertEqual(focus[0]["source"], "Cairn")
        self.assertTrue(focus[0]["external_id"])
        self.assertTrue(focus[0]["read_only"] is True)
        self.assertTrue(focus[0]["basis"])
        src = payload["data"]["task_sources"]["external"]
        self.assertEqual(src["label"], "Cairn 任务（只读）")
        self.assertTrue(src["queried_at"])

    def test_cairn_unavailable_is_unknown_not_empty(self):
        self.svc.cairn = FakeCairn(error="connection refused")
        payload = integration.build(self.svc, "today_summary")
        self.assertFalse(payload["data"]["task_sources"]["external"]["available"])
        self.assertIn("connection refused",
                      payload["data"]["task_sources"]["external"]["reason"])
        self.assertTrue(any("不等于" in u for u in payload["unknowns"]),
                        "查不到必须写成「情况未知」，不能写成「没有任务」")

    def test_no_adapter_is_unknown_too(self):
        payload = integration.build(self.svc, "today_summary")
        self.assertFalse(payload["data"]["task_sources"]["external"]["available"])
        self.assertTrue(any("不等于" in u for u in payload["unknowns"]))

    def test_health_separates_stale_from_unavailable(self):
        payload = integration.build(self.svc, "health_snapshot")
        fresh = payload["data"]["freshness"]
        self.assertIn("stale_sources", fresh)
        self.assertIn("unavailable_sources", fresh)
        self.assertTrue(any("两回事" in n or "两种不同的状态" in n or "两回事" in n
                            for n in payload["notes"]))

    def test_evidence_never_carries_raw_email_bodies(self):
        """证据行只带元数据 + 短说明；正文不经过这条路径。"""
        body = "亲爱的同学，这是邮件正文" + "很长的内容" * 200
        self.svc.evidence.add(email_evidence("m1", "成绩单已发布"))
        payload = integration.build(self.svc, "evidence_list")
        blob = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn(body, blob)
        for row in payload["data"]["items"]:
            self.assertLessEqual(len(row["detail"]), 200)

    def test_projects_do_not_duplicate_across_sources(self):
        self.svc.cairn = FakeCairn()
        proj = self.svc.plan.add_project("示例项目")["id"]
        task = self.svc.plan.add_task("本地任务", project_id=proj)["id"]
        payload = integration.build(self.svc, "projects_overview")
        row = next(p for p in payload["data"]["projects"] if p["id"] == proj)
        self.assertEqual(row["tasks"]["open"], 1)
        local = payload["data"]["task_sources"]["local"]
        ext = payload["data"]["task_sources"]["external"]
        self.assertNotEqual(local["label"], ext["label"], "本地与外部任务必须分开标来源")
        self.assertTrue(ext["available"])
        self.assertTrue(task)

    def test_evaluations_are_labeled_as_judgements(self):
        task = self.svc.plan.add_task("需要判据的任务")["id"]
        self.svc.criteria.set(task, [{"kind": "commit_exists"}])
        payload = integration.build(self.svc, "evidence_list")
        self.assertTrue(any("评估" in n for n in payload["notes"]))
        detail = integration.build(self.svc, "evidence_detail", task=task)
        self.assertIn("不改", " ".join(detail["notes"]))


# ============================================================ ④ 任务快照（研究线 ④ 的前置件）
class TestTaskSnapshot(IntegrationBase):
    """让"顺延"将来能算出来：每天一次快照，只读 Cairn、只写 UOS 自己。"""

    def setUp(self):
        super().setUp()
        self.tasks = [
            {"title": "写实验报告", "status": "todo", "priority": 1,
             "due_at": "2026-10-20", "countdown": "", "level": "soon", "note": None},
            {"title": "读论文", "status": "todo", "priority": 2,
             "due_at": "2026-10-25", "countdown": "", "level": "soon", "note": None},
        ]
        self.svc.cairn = FakeCairn(self.tasks)
        self.snap_dir = self.dir / "snap"

    def snap(self, when: str):
        import datetime as dt
        return integration_snapshot.snapshot_tasks(self.svc, data_dir=self.snap_dir,
                                                   when=dt.datetime.fromisoformat(when))

    def rows(self):
        log = integration_snapshot.JsonlLog(integration_snapshot.snapshot_path(self.snap_dir))
        return log.tail(10 ** 6)

    def test_first_run_writes_every_task(self):
        res = self.snap("2026-10-12T22:00:00+08:00")
        self.assertTrue(res["ok"])
        self.assertEqual((res["seen"], res["written"], res["day"]), (2, 2, "2026-10-12"))

    def test_same_day_is_idempotent(self):
        self.snap("2026-10-12T22:00:00+08:00")
        again = self.snap("2026-10-12T23:30:00+08:00")
        self.assertEqual((again["written"], again["unchanged"]), (0, 2))
        self.assertEqual(len(self.rows()), 2, "同一天重复跑不能产生重复行")

    def test_next_day_records_the_change(self):
        self.snap("2026-10-12T22:00:00+08:00")
        self.tasks[0]["due_at"] = "2026-10-23"          # 顺延 3 天
        res = self.snap("2026-10-13T22:00:00+08:00")
        self.assertEqual(res["written"], 2)
        changed = [r for r in self.rows() if r.get("changed")]
        self.assertEqual(len(changed), 1, "只有被改期的那条该标 changed")
        self.assertEqual(changed[0]["title"], "写实验报告")

    def test_postponement_count_comes_from_snapshots(self):
        self.snap("2026-10-12T22:00:00+08:00")
        self.tasks[0]["due_at"] = "2026-10-23"
        self.snap("2026-10-13T22:00:00+08:00")
        self.tasks[0]["due_at"] = "2026-10-30"
        self.snap("2026-10-14T22:00:00+08:00")
        rep = integration_snapshot.postponements(self.snap_dir)
        self.assertEqual(rep["tasks"], 2)
        top = rep["rows"][0]
        self.assertEqual((top["title"], top["due_changes"], top["observed_days"]),
                         ("写实验报告", 2, 3))
        self.assertEqual(top["due_timeline"], ["2026-10-20", "2026-10-23", "2026-10-30"])

    def test_cairn_unavailable_is_reported_not_faked(self):
        self.svc.cairn = FakeCairn(error="connection refused")
        res = self.snap("2026-10-12T22:00:00+08:00")
        self.assertFalse(res["ok"])
        self.assertIn("connection refused", res["reason"])
        self.assertTrue(res.get("unknown"))
        self.assertIn("没取到", integration_snapshot.render(res))

    def test_snapshot_reads_cairn_only(self):
        """只读：假 Cairn 上只有 tasks / calls / error，快照不可能写它。"""
        self.snap("2026-10-12T22:00:00+08:00")
        public = {m for m in dir(self.svc.cairn) if not m.startswith("_")}
        self.assertLessEqual(public, {"calls", "error", "tasks", "tasks_full",
                                      "focus_sessions", "set_focus"})
        row = self.rows()[0]
        self.assertEqual(row["source"], "Cairn")
        self.assertTrue(row["title"] and row["day"] and row["key"])

    def test_same_title_different_ids_are_kept_apart(self):
        """真实踩过的坑：Cairn 里有同名任务，标题哈希会把它们合并成一条。"""
        self.svc.cairn = FakeCairn([
            {"title": "[学业] 每周节奏", "status": "todo", "priority": 2,
             "due_at": "2026-10-18", "id": "aaa-111"},
            {"title": "[学业] 每周节奏", "status": "todo", "priority": 2,
             "due_at": "2026-11-08", "id": "bbb-222"},
        ])
        res = self.snap("2026-10-12T22:00:00+08:00")
        self.assertEqual(res["written"], 2, "同名的两条任务都要各记一行")
        keys = {r["key"] for r in self.rows()}
        self.assertEqual(keys, {"cairn:aaa-111", "cairn:bbb-222"}, "键必须用真 id")
        rep = integration_snapshot.postponements(self.snap_dir)
        self.assertEqual(rep["tasks"], 2, "它们是两条任务，不是一条")
        self.assertEqual(rep["with_changes"], 0, "同名不等于被顺延")


# ============================================================ ⑤ 给显示层的可用性
class TestDisplayShape(IntegrationBase):
    def test_status_snapshot_has_goals_and_counts(self):
        payload = integration.build(self.svc, "status_snapshot")
        self.assertTrue(payload["data"]["long_term_goals"], "上下文里的 GOAL 应该出现在长期目标里")
        self.assertIn("goals", payload["data"]["counts"])

    def test_sessions_summary_shape(self):
        from university_os.protocol import pipeline
        pipeline.run(self.svc, "看一眼今天该做什么", agent="int-test")
        payload = integration.build(self.svc, "sessions_summary")
        self.assertGreaterEqual(payload["data"]["count"], 1)
        item = payload["data"]["items"][0]
        for field in ("id", "agent", "request", "status", "started_at", "tools_used",
                      "context_used", "evidence_created", "unresolved", "trace"):
            self.assertIn(field, item)

    def test_health_lists_pending_permissions_without_actions(self):
        task = self.svc.plan.add_task("要改的任务")["id"]
        from university_os.protocol import tools
        tools.call(self.svc, "uos.task.update", {"task_id": task, "fields": {"priority": "high"}})
        payload = integration.build(self.svc, "health_snapshot")
        self.assertTrue(payload["data"]["pending_permissions"], "待批准应该被显示出来")
        blob = json.dumps(payload, ensure_ascii=False).lower()
        self.assertNotIn("approve", blob, "只读面不提供任何批准动作")

    def test_render_is_human_readable(self):
        text = integration.render(integration.build(self.svc, "today_summary"))
        self.assertIn("今天最值得关注", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
